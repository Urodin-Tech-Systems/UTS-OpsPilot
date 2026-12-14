"""Executable PostgreSQL tests for the identity/session foundation.

These tests are intentionally opt-in because they start a disposable Docker
container. They provision the cluster roles, apply migrations 0001-0009 in
order (including the 0005 inventory tables, whose grants interact with the
same tenant GUC boundary), and
exercise the SQL boundary as the tenant runtime role, the auth runtime role,
and the administrative role.

Run with:

    $env:RUN_IDENTITY_DATABASE_INTEGRATION = "1"
    uv run pytest apps/api/tests tests

Requires Docker and the postgres:16-alpine image. SQL is executed through
psql inside the container, so the tests do not depend on host database drivers.
"""

from __future__ import annotations

import base64
import os
import queue
import re
import secrets
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = ROOT / "infra/db/migrations"
PROVISION_DIR = ROOT / "infra/db/provision"
RECONCILIATION_SCRIPT = ROOT / "infra/db/operations/reconcile_legacy_memberships.sql"
MIGRATION_FILES = (
    "0001_organisation_members.sql",
    "0002_runtime_role_privileges.sql",
    "0003_identity_session_foundation.sql",
    "0004_oidc_transaction_store.sql",
    "0005_inventory_core.sql",
    "0006_oidc_browser_binding.sql",
    "0007_oidc_transaction_retention.sql",
    "0008_revoke_tenant_runtime_delete.sql",
    "0009_oidc_transaction_prune_skip_locked.sql",
)
LEGACY_MIGRATION_FILES = (
    "0001_organisation_members.sql",
    "0002_runtime_role_privileges.sql",
)
RUN_INTEGRATION = os.getenv("RUN_IDENTITY_DATABASE_INTEGRATION") == "1"
pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason=(
        "set RUN_IDENTITY_DATABASE_INTEGRATION=1 to run disposable PostgreSQL "
        "identity/session tests"
    ),
)


@dataclass(frozen=True)
class DisposableDatabase:
    container: str


def _wait_until_ready(container: str) -> None:
    """Wait past the entrypoint's temporary init server.

    The official image starts a temporary server during initialization, stops
    it, and then starts the final server. Requiring two consecutive successful
    connections avoids racing the restart.
    """
    deadline = time.monotonic() + 90
    last_output = ""
    consecutive = 0
    while time.monotonic() < deadline:
        result = subprocess.run(
            [
                "docker",
                "exec",
                container,
                "psql",
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-c",
                "SELECT 1;",
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            consecutive += 1
            if consecutive >= 2:
                return
        else:
            consecutive = 0
            last_output = (result.stderr or result.stdout).strip()
        time.sleep(1)
    raise AssertionError(f"PostgreSQL did not become ready: {last_output}")


def _provision_roles(container: str, env: dict[str, str]) -> None:
    sql = (PROVISION_DIR / "10_provision_roles.sql").read_text(encoding="utf-8")
    last_error = ""
    for _ in range(30):
        result = _run_sql(container, sql, env=env, check=False)
        if result.returncode == 0:
            return
        last_error = result.stderr.strip()
        transient = (
            "No such file or directory" in last_error
            or "starting up" in last_error
            or "shutting down" in last_error
        )
        if not transient:
            raise AssertionError(f"role provisioning failed: {last_error}")
        time.sleep(1)
    raise AssertionError(f"role provisioning did not complete: {last_error}")


def _run_sql(
    container: str,
    sql: str,
    *,
    env: dict[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    args = ["docker", "exec", "-i"]
    for key, value in (env or {}).items():
        args.extend(["-e", f"{key}={value}"])
    args.extend(
        [
            container,
            "psql",
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-f",
            "-",
        ]
    )
    result = subprocess.run(args, input=sql, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise AssertionError(f"psql failed with {result.returncode}: {result.stderr.strip()}")
    return result


def _psql(
    container: str,
    user: str,
    sql: str,
    *,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    script = "\\set VERBOSITY verbose\n" + sql
    result = subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            container,
            "psql",
            "-U",
            user,
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-q",
            "-A",
            "-t",
            "-F",
            "|",
            "-f",
            "-",
        ],
        input=script,
        capture_output=True,
        text=True,
    )
    if check and result.returncode != 0:
        raise AssertionError(
            f"psql ({user}) failed with {result.returncode}: {result.stderr.strip()}"
        )
    return result


def _rows(container: str, user: str, sql: str) -> list[list[str]]:
    result = _psql(container, user, sql)
    return [line.split("|") for line in result.stdout.splitlines() if line.strip()]


def _scalar(container: str, user: str, sql: str) -> str | None:
    rows = _rows(container, user, sql)
    assert len(rows) <= 1, f"expected at most one row, got {rows}"
    return rows[0][0] if rows else None


def _q(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _uuid_literal(value: uuid.UUID | str) -> str:
    return f"'{value}'::uuid"


def _bytea_literal(value: bytes) -> str:
    return f"decode('{value.hex()}', 'hex')"


def _with_context(
    container: str,
    user: str,
    settings: dict[str, str],
    sql: str,
) -> list[list[str]]:
    script = "BEGIN;\n"
    for key, value in settings.items():
        script += f"SET LOCAL {key} = {_q(value)};\n"
    script += sql
    if not script.rstrip().endswith(";"):
        script += ";"
    script += "\nCOMMIT;\n"
    return _rows(container, user, script)


def _with_context_count(
    container: str,
    user: str,
    settings: dict[str, str],
    sql: str,
) -> int:
    statement = sql.strip().rstrip(";")
    wrapped = f"WITH changed AS ({statement} RETURNING 1) SELECT count(*) FROM changed;"
    rows = _with_context(container, user, settings, wrapped)
    return int(rows[0][0])


def _expect_sqlstate(
    container: str,
    user: str,
    sql: str,
    sqlstate: str,
) -> None:
    result = _psql(container, user, sql, check=False)
    assert result.returncode != 0, (
        f"expected SQLSTATE {sqlstate}, but the statement succeeded: {result.stdout}"
    )
    assert re.search(rf"ERROR:\s+{sqlstate}:", result.stderr), result.stderr


def _expect_context_sqlstate(
    container: str,
    user: str,
    settings: dict[str, str],
    sql: str,
    sqlstate: str,
) -> None:
    script = "BEGIN;\n"
    for key, value in settings.items():
        script += f"SET LOCAL {key} = {_q(value)};\n"
    script += sql
    if not script.rstrip().endswith(";"):
        script += ";"
    script += "\nCOMMIT;\n"
    _expect_sqlstate(container, user, script, sqlstate)


def _create_account(container: str, status: str = "active") -> uuid.UUID:
    account_id = uuid.uuid4()
    disabled_at = "now()" if status == "disabled" else "NULL"
    _psql(
        container,
        "postgres",
        "INSERT INTO auth.accounts (id, status, disabled_at) "
        f"VALUES ({_uuid_literal(account_id)}, {_q(status)}, {disabled_at});",
    )
    return account_id


def _link_identity(container: str, account_id: uuid.UUID) -> tuple[str, str]:
    issuer = f"https://issuer-{uuid.uuid4().hex}.example.invalid"
    subject = uuid.uuid4().hex
    _psql(
        container,
        "postgres",
        "INSERT INTO auth.external_identities (account_id, issuer, subject) "
        f"VALUES ({_uuid_literal(account_id)}, {_q(issuer)}, {_q(subject)});",
    )
    return issuer, subject


def _create_session(container: str, issuer: str, subject: str):
    digest = secrets.token_bytes(32)
    request_id = uuid.uuid4()
    rows = _rows(
        container,
        "opspilot_auth_login",
        "SELECT session_id, account_id, idle_expires_at, absolute_expires_at "
        "FROM auth.create_session("
        f"{_q(issuer)}, {_q(subject)}, {_bytea_literal(digest)}, "
        f"{_uuid_literal(request_id)});",
    )
    assert rows, "session creation unexpectedly returned no rows"
    return digest, request_id, rows[0]


def _seed_tenant(
    container: str,
    account_id: uuid.UUID | None = None,
) -> tuple[uuid.UUID, uuid.UUID]:
    organisation_id = uuid.uuid4()
    member_id = uuid.uuid4()
    account_literal = _uuid_literal(account_id) if account_id else "NULL"
    _psql(
        container,
        "postgres",
        "INSERT INTO organisations (id, slug, name, status) VALUES ("
        f"{_uuid_literal(organisation_id)}, {_q(f'qa-{uuid.uuid4().hex[:20]}')}, "
        "'QA identity', 'active');\n"
        "INSERT INTO organisation_members "
        "(id, organisation_id, identity_subject, email, role, status, account_id) "
        "VALUES ("
        f"{_uuid_literal(member_id)}, {_uuid_literal(organisation_id)}, "
        f"{_q(f'qa-subject-{uuid.uuid4().hex}')}, "
        f"{_q(f'qa-{uuid.uuid4().hex}@example.invalid')}, "
        f"'member', 'active', {account_literal});",
    )
    return organisation_id, member_id


def _seed_legacy_tenant(
    container: str,
) -> tuple[uuid.UUID, uuid.UUID, str]:
    organisation_id, member_id = _seed_tenant(container)
    subject = _scalar(
        container,
        "postgres",
        f"SELECT identity_subject FROM organisation_members WHERE id = {_uuid_literal(member_id)};",
    )
    assert subject is not None
    return organisation_id, member_id, subject


def _add_legacy_member(
    container: str,
    organisation_id: uuid.UUID,
    *,
    subject: str | None = None,
    role: str = "member",
    status: str = "active",
) -> tuple[uuid.UUID, str]:
    member_id = uuid.uuid4()
    member_subject = subject or f"qa-subject-{uuid.uuid4().hex}"
    _psql(
        container,
        "postgres",
        "INSERT INTO organisation_members "
        "(id, organisation_id, identity_subject, email, role, status) "
        "VALUES ("
        f"{_uuid_literal(member_id)}, {_uuid_literal(organisation_id)}, "
        f"{_q(member_subject)}, "
        f"{_q(f'qa-{uuid.uuid4().hex}@example.invalid')}, "
        f"{_q(role)}, {_q(status)});",
    )
    return member_id, member_subject


def _start_disposable_database() -> str:
    version = subprocess.run(
        ["docker", "version", "--format", "{{.Server.Version}}"],
        capture_output=True,
        text=True,
    )
    if version.returncode != 0:
        pytest.skip("Docker is not available")

    container = f"opspilot-identity-{secrets.token_hex(6)}"
    admin_password = secrets.token_hex(24)
    app_password = secrets.token_hex(24)
    auth_password = secrets.token_hex(24)

    created = subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            container,
            "-e",
            f"POSTGRES_PASSWORD={admin_password}",
            "-e",
            "POSTGRES_USER=postgres",
            "-e",
            "POSTGRES_DB=postgres",
            "-e",
            f"APP_DB_PASSWORD={app_password}",
            "-e",
            f"AUTH_DB_PASSWORD={auth_password}",
            "-e",
            f"CONTROL_DB_PASSWORD={secrets.token_hex(24)}",
            "postgres:16-alpine",
        ],
        capture_output=True,
        text=True,
    )
    if created.returncode != 0:
        pytest.fail(f"could not start disposable PostgreSQL: {created.stderr.strip()}")

    try:
        _wait_until_ready(container)
        _provision_roles(
            container,
            {
                "APP_DB_PASSWORD": app_password,
                "AUTH_DB_PASSWORD": auth_password,
                "CONTROL_DB_PASSWORD": secrets.token_hex(24),
                "POSTGRES_DB": "postgres",
            },
        )
    except Exception:
        subprocess.run(
            ["docker", "rm", "-f", container],
            capture_output=True,
            text=True,
        )
        raise
    return container


def _remove_disposable_database(container: str) -> None:
    subprocess.run(
        ["docker", "rm", "-f", container],
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="session")
def database() -> DisposableDatabase:
    container = _start_disposable_database()
    try:
        for filename in MIGRATION_FILES:
            _run_sql(
                container,
                (MIGRATIONS_DIR / filename).read_text(encoding="utf-8"),
            )
        yield DisposableDatabase(container=container)
    finally:
        _remove_disposable_database(container)


@pytest.fixture(scope="session")
def legacy_database() -> DisposableDatabase:
    container = _start_disposable_database()
    try:
        for filename in LEGACY_MIGRATION_FILES:
            _run_sql(
                container,
                (MIGRATIONS_DIR / filename).read_text(encoding="utf-8"),
            )
        yield DisposableDatabase(container=container)
    finally:
        _remove_disposable_database(container)


def _run_reconciliation(
    container: str,
    mappings: list[tuple[uuid.UUID, str, uuid.UUID, str]],
    *,
    apply: bool,
    batch: str,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    script = (
        "CREATE TEMP TABLE legacy_account_map (\n"
        "    organisation_id uuid NOT NULL,\n"
        "    identity_subject text NOT NULL,\n"
        "    account_id uuid NOT NULL,\n"
        "    evidence_reference text NOT NULL\n"
        ");\n"
    )
    for organisation_id, subject, account_id, evidence in mappings:
        script += (
            "INSERT INTO legacy_account_map "
            "(organisation_id, identity_subject, account_id, evidence_reference) "
            f"VALUES ({_uuid_literal(organisation_id)}, {_q(subject)}, "
            f"{_uuid_literal(account_id)}, {_q(evidence)});\n"
        )
    script += f"\\set reconcile_apply {'true' if apply else 'false'}\n"
    script += f"\\set reconcile_batch {batch}\n"
    script += RECONCILIATION_SCRIPT.read_text(encoding="utf-8")
    return _psql(container, "postgres", script, check=check)


def _reconciliation_report_rows(
    result: subprocess.CompletedProcess[str],
) -> list[list[str]]:
    return [line.split("|") for line in result.stdout.splitlines() if line.strip()]


def test_provisioned_roles_have_expected_attributes(
    database: DisposableDatabase,
) -> None:
    rows = _rows(
        database.container,
        "postgres",
        "SELECT rolname, rolcanlogin, rolsuper, rolbypassrls, rolcreatedb, "
        "rolcreaterole, rolinherit FROM pg_roles "
        "WHERE rolname LIKE 'opspilot%' ORDER BY rolname;",
    )
    roles = {row[0]: row[1:] for row in rows}
    assert set(roles) == {
        "opspilot_app",
        "opspilot_auth",
        "opspilot_auth_login",
        "opspilot_identity_resolver_owner",
        "opspilot_session_fn_owner",
        "opspilot_audit_fn_owner",
        "opspilot_migrator",
        # SEC-001 control plane (migration 0013 / ADR-010)
        "opspilot_control",
        "opspilot_control_login",
    }

    for name in roles:
        _, superuser, bypassrls, createdb, createrole, _ = roles[name]
        assert superuser == "f"
        assert bypassrls == "f"
        assert createdb == "f"
        assert createrole == "f"

    assert roles["opspilot_app"][0] == "t"
    assert roles["opspilot_app"][5] == "f"
    assert roles["opspilot_auth"][0] == "f"
    assert roles["opspilot_auth_login"][0] == "t"
    assert roles["opspilot_auth_login"][5] == "t"
    for name in (
        "opspilot_identity_resolver_owner",
        "opspilot_session_fn_owner",
        "opspilot_audit_fn_owner",
        "opspilot_migrator",
    ):
        assert roles[name][0] == "f"
        assert roles[name][5] == "f"

    memberships = _rows(
        database.container,
        "postgres",
        "SELECT member.rolname, granted.rolname "
        "FROM pg_auth_members AS m "
        "JOIN pg_roles AS member ON member.oid = m.member "
        "JOIN pg_roles AS granted ON granted.oid = m.roleid "
        "WHERE member.rolname LIKE 'opspilot%' OR granted.rolname LIKE 'opspilot%';",
    )
    assert {tuple(row) for row in memberships} == {
        ("opspilot_auth_login", "opspilot_auth"),
        ("opspilot_control_login", "opspilot_control"),
    }


def test_provisioning_is_idempotent_and_rotates_passwords(
    database: DisposableDatabase,
) -> None:
    _provision_roles(
        database.container,
        {
            "APP_DB_PASSWORD": secrets.token_hex(24),
            "AUTH_DB_PASSWORD": secrets.token_hex(24),
            "CONTROL_DB_PASSWORD": secrets.token_hex(24),
            "POSTGRES_DB": "postgres",
        },
    )
    memberships = _rows(
        database.container,
        "postgres",
        "SELECT member.rolname, granted.rolname "
        "FROM pg_auth_members AS m "
        "JOIN pg_roles AS member ON member.oid = m.member "
        "JOIN pg_roles AS granted ON granted.oid = m.roleid "
        "WHERE member.rolname LIKE 'opspilot%' OR granted.rolname LIKE 'opspilot%';",
    )
    # SEC-001 adds the control-plane login inheriting only opspilot_control.
    assert {tuple(row) for row in memberships} == {
        ("opspilot_auth_login", "opspilot_auth"),
        ("opspilot_control_login", "opspilot_control"),
    }


def test_provisioning_rerun_emits_no_role_membership_warnings(
    database: DisposableDatabase,
) -> None:
    sql = (PROVISION_DIR / "10_provision_roles.sql").read_text(encoding="utf-8")
    env = {
        "APP_DB_PASSWORD": secrets.token_hex(24),
        "AUTH_DB_PASSWORD": secrets.token_hex(24),
        "CONTROL_DB_PASSWORD": secrets.token_hex(24),
        "POSTGRES_DB": "postgres",
    }
    for attempt in range(2):
        result = _run_sql(database.container, sql, env=env, check=False)
        assert result.returncode == 0, result.stderr
        stderr = result.stderr.upper()
        assert "WARNING" not in stderr, (
            f"provisioning attempt {attempt + 1} emitted a warning: {result.stderr}"
        )
        assert "NOTICE" not in stderr, (
            f"provisioning attempt {attempt + 1} emitted a notice: {result.stderr}"
        )


def test_runtime_roles_cannot_assume_owner_or_migrator_roles(
    database: DisposableDatabase,
) -> None:
    owner_and_migrator_roles = (
        "opspilot_identity_resolver_owner",
        "opspilot_session_fn_owner",
        "opspilot_audit_fn_owner",
        "opspilot_migrator",
    )
    for user in ("opspilot_app", "opspilot_auth_login"):
        for role in owner_and_migrator_roles:
            _expect_sqlstate(
                database.container,
                user,
                f"SET ROLE {role};",
                "42501",
            )

    # The tenant pool is not a member of the auth execution group. The auth
    # login is an intentional INHERIT member and may assume the group.
    _expect_sqlstate(
        database.container,
        "opspilot_app",
        "SET ROLE opspilot_auth;",
        "42501",
    )
    assert (
        _psql(
            database.container,
            "opspilot_auth_login",
            "SET ROLE opspilot_auth;",
        ).returncode
        == 0
    )


def test_runtime_roles_have_no_direct_auth_table_access(
    database: DisposableDatabase,
) -> None:
    tables = (
        "auth.accounts",
        "auth.external_identities",
        "auth.web_sessions",
        "auth.global_audit_events",
        "auth.oidc_transactions",
    )
    for user in ("opspilot_app", "opspilot_auth_login"):
        for table in tables:
            _expect_sqlstate(
                database.container,
                user,
                f"SELECT * FROM {table} LIMIT 1;",
                "42501",
            )


def test_tenant_runtime_cannot_execute_auth_functions(
    database: DisposableDatabase,
) -> None:
    _expect_sqlstate(
        database.container,
        "opspilot_app",
        "SELECT * FROM auth.resolve_verified_identity('issuer', 'subject');",
        "42501",
    )
    _expect_sqlstate(
        database.container,
        "opspilot_app",
        f"SELECT auth.record_login_failure({_uuid_literal(uuid.uuid4())}, 'bad_credentials');",
        "42501",
    )


def test_auth_runtime_executes_public_boundary_only(
    database: DisposableDatabase,
) -> None:
    assert (
        _rows(
            database.container,
            "opspilot_auth_login",
            "SELECT * FROM auth.resolve_verified_identity('unknown-issuer', 'unknown-subject');",
        )
        == []
    )
    _expect_sqlstate(
        database.container,
        "opspilot_auth_login",
        "SELECT auth.append_global_event("
        f"'login_failed', {_uuid_literal(uuid.uuid4())}, 'failure', NULL, NULL);",
        "42501",
    )


def test_resolver_returns_only_active_identity(
    database: DisposableDatabase,
) -> None:
    account_id = _create_account(database.container)
    issuer, subject = _link_identity(database.container, account_id)
    rows = _rows(
        database.container,
        "opspilot_auth_login",
        "SELECT account_id, account_status FROM auth.resolve_verified_identity("
        f"{_q(issuer)}, {_q(subject)});",
    )
    assert rows == [[str(account_id), "active"]]

    disabled_id = _create_account(database.container, status="disabled")
    disabled_issuer, disabled_subject = _link_identity(database.container, disabled_id)
    assert (
        _rows(
            database.container,
            "opspilot_auth_login",
            "SELECT * FROM auth.resolve_verified_identity("
            f"{_q(disabled_issuer)}, {_q(disabled_subject)});",
        )
        == []
    )


def test_tenant_authorization_reads_are_rls_scoped_before_tenant_context(
    database: DisposableDatabase,
) -> None:
    """Prove the membership join used by ``authorize_organisation`` works.

    ``authorize_organisation`` sets ``app.user_id`` first and resolves the
    membership before it sets ``app.tenant_id``. Under forced RLS that only
    works because migration 0003 grants a self-membership SELECT path. This test
    exercises the exact policy composition as the runtime role and proves a
    foreign tenant is never visible from the selector or the account context.
    """
    account_a = _create_account(database.container)
    _link_identity(database.container, account_a)
    account_b = _create_account(database.container)
    _link_identity(database.container, account_b)
    organisation_a, _ = _seed_tenant(database.container, account_a)
    organisation_b, _ = _seed_tenant(database.container, account_b)

    own_membership = _with_context(
        database.container,
        "opspilot_app",
        {"app.user_id": str(account_a)},
        "SELECT m.role, m.organisation_id, o.status "
        "FROM organisation_members AS m "
        "JOIN organisations AS o ON o.id = m.organisation_id "
        f"WHERE m.organisation_id = {_uuid_literal(organisation_a)} "
        f"AND m.account_id = {_uuid_literal(account_a)};",
    )
    assert own_membership == [["member", str(organisation_a), "active"]]

    foreign_membership = _with_context(
        database.container,
        "opspilot_app",
        {"app.user_id": str(account_a)},
        "SELECT m.id FROM organisation_members AS m "
        f"WHERE m.organisation_id = {_uuid_literal(organisation_b)};",
    )
    assert foreign_membership == []

    foreign_organisation = _with_context(
        database.container,
        "opspilot_app",
        {"app.user_id": str(account_a)},
        f"SELECT id FROM organisations WHERE id = {_uuid_literal(organisation_b)};",
    )
    assert foreign_organisation == []

    own_tenant_rows = _with_context(
        database.container,
        "opspilot_app",
        {
            "app.user_id": str(account_a),
            "app.tenant_id": str(organisation_a),
        },
        "SELECT id FROM organisations ORDER BY id;",
    )
    assert own_tenant_rows == [[str(organisation_a)]]

    foreign_tenant_rows = _with_context(
        database.container,
        "opspilot_app",
        {
            "app.user_id": str(account_a),
            "app.tenant_id": str(organisation_a),
        },
        f"SELECT id FROM organisations WHERE id = {_uuid_literal(organisation_b)};",
    )
    assert foreign_tenant_rows == []


def test_create_session_derives_expiry_and_records_success(
    database: DisposableDatabase,
) -> None:
    account_id = _create_account(database.container)
    issuer, subject = _link_identity(database.container, account_id)
    digest = secrets.token_bytes(32)
    request_id = uuid.uuid4()

    rows = _rows(
        database.container,
        "opspilot_auth_login",
        "SELECT account_id, "
        "extract(epoch FROM (idle_expires_at - now())), "
        "extract(epoch FROM (absolute_expires_at - now())) "
        "FROM auth.create_session("
        f"{_q(issuer)}, {_q(subject)}, {_bytea_literal(digest)}, "
        f"{_uuid_literal(request_id)});",
    )
    assert len(rows) == 1
    assert rows[0][0] == str(account_id)
    assert 25 * 60 <= float(rows[0][1]) <= 31 * 60
    assert 11 * 3600 <= float(rows[0][2]) <= 13 * 3600

    audit = _rows(
        database.container,
        "postgres",
        "SELECT event_type, outcome, actor_account_id "
        "FROM auth.global_audit_events "
        f"WHERE request_id = {_uuid_literal(request_id)};",
    )
    assert audit == [["login_succeeded", "success", str(account_id)]]


def test_create_session_rejects_invalid_digest(
    database: DisposableDatabase,
) -> None:
    _expect_sqlstate(
        database.container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_session("
        f"'issuer', 'subject', {_bytea_literal(b'x' * 31)}, "
        f"{_uuid_literal(uuid.uuid4())});",
        "22023",
    )


def test_validate_session_extends_live_sessions_and_rejects_expired(
    database: DisposableDatabase,
) -> None:
    account_id = _create_account(database.container)
    issuer, subject = _link_identity(database.container, account_id)
    digest, _, _ = _create_session(database.container, issuer, subject)

    live = _rows(
        database.container,
        "opspilot_auth_login",
        f"SELECT session_id, account_id FROM auth.validate_session({_bytea_literal(digest)});",
    )
    assert len(live) == 1
    assert live[0][1] == str(account_id)

    _psql(
        database.container,
        "postgres",
        "UPDATE auth.web_sessions SET idle_expires_at = now() - interval '1 second' "
        f"WHERE session_digest = {_bytea_literal(digest)};",
    )
    assert (
        _rows(
            database.container,
            "opspilot_auth_login",
            f"SELECT * FROM auth.validate_session({_bytea_literal(digest)});",
        )
        == []
    )

    revoked_digest, _, _ = _create_session(database.container, issuer, subject)
    _psql(
        database.container,
        "postgres",
        "UPDATE auth.web_sessions SET revoked_at = now() "
        f"WHERE session_digest = {_bytea_literal(revoked_digest)};",
    )
    assert (
        _rows(
            database.container,
            "opspilot_auth_login",
            f"SELECT * FROM auth.validate_session({_bytea_literal(revoked_digest)});",
        )
        == []
    )


def test_rotate_session_links_old_digest_and_rejects_reuse(
    database: DisposableDatabase,
) -> None:
    account_id = _create_account(database.container)
    issuer, subject = _link_identity(database.container, account_id)
    old_digest, _, _ = _create_session(database.container, issuer, subject)
    new_digest = secrets.token_bytes(32)
    request_id = uuid.uuid4()

    rows = _rows(
        database.container,
        "opspilot_auth_login",
        "SELECT session_id, account_id FROM auth.rotate_session("
        f"{_bytea_literal(old_digest)}, {_bytea_literal(new_digest)}, "
        f"{_uuid_literal(request_id)});",
    )
    assert len(rows) == 1
    assert rows[0][1] == str(account_id)

    old_rows = _rows(
        database.container,
        "postgres",
        "SELECT revoked_at IS NOT NULL, encode(rotated_to, 'hex') "
        "FROM auth.web_sessions "
        f"WHERE session_digest = {_bytea_literal(old_digest)};",
    )
    assert old_rows[0][0] == "t"
    assert old_rows[0][1] == new_digest.hex()

    assert (
        _rows(
            database.container,
            "opspilot_auth_login",
            f"SELECT * FROM auth.validate_session({_bytea_literal(old_digest)});",
        )
        == []
    )
    assert (
        len(
            _rows(
                database.container,
                "opspilot_auth_login",
                f"SELECT * FROM auth.validate_session({_bytea_literal(new_digest)});",
            )
        )
        == 1
    )

    preserved_absolute_expiry = _scalar(
        database.container,
        "postgres",
        "SELECT count(DISTINCT absolute_expires_at) FROM auth.web_sessions "
        f"WHERE session_digest IN ({_bytea_literal(old_digest)}, "
        f"{_bytea_literal(new_digest)});",
    )
    assert preserved_absolute_expiry == "1"

    assert (
        _rows(
            database.container,
            "opspilot_auth_login",
            "SELECT * FROM auth.rotate_session("
            f"{_bytea_literal(old_digest)}, {_bytea_literal(secrets.token_bytes(32))}, "
            f"{_uuid_literal(uuid.uuid4())});",
        )
        == []
    )

    audit = _rows(
        database.container,
        "postgres",
        "SELECT event_type, actor_account_id FROM auth.global_audit_events "
        f"WHERE request_id = {_uuid_literal(request_id)};",
    )
    assert audit == [["session_rotated", str(account_id)]]


def test_concurrent_rotate_session_allows_exactly_one_winner(
    database: DisposableDatabase,
) -> None:
    account_id = _create_account(database.container)
    issuer, subject = _link_identity(database.container, account_id)
    old_digest, _, _ = _create_session(database.container, issuer, subject)
    attempts = [
        (secrets.token_bytes(32), uuid.uuid4()),
        (secrets.token_bytes(32), uuid.uuid4()),
    ]

    def rotate(new_digest: bytes, request_id: uuid.UUID) -> str:
        result = _psql(
            database.container,
            "opspilot_auth_login",
            "SELECT session_id FROM auth.rotate_session("
            f"{_bytea_literal(old_digest)}, {_bytea_literal(new_digest)}, "
            f"{_uuid_literal(request_id)});",
        )
        return result.stdout.strip()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda attempt: rotate(*attempt), attempts))

    assert len([result for result in results if result]) == 1, results
    assert (
        _rows(
            database.container,
            "opspilot_auth_login",
            f"SELECT * FROM auth.validate_session({_bytea_literal(old_digest)});",
        )
        == []
    )
    active_new_sessions = [
        new_digest
        for new_digest, _ in attempts
        if _rows(
            database.container,
            "opspilot_auth_login",
            f"SELECT * FROM auth.validate_session({_bytea_literal(new_digest)});",
        )
    ]
    assert len(active_new_sessions) == 1
    audit_count = _scalar(
        database.container,
        "postgres",
        "SELECT count(*) FROM auth.global_audit_events "
        f"WHERE request_id IN ({_uuid_literal(attempts[0][1])}, "
        f"{_uuid_literal(attempts[1][1])});",
    )
    assert audit_count == "1"


def test_revoke_session_is_idempotent(
    database: DisposableDatabase,
) -> None:
    account_id = _create_account(database.container)
    issuer, subject = _link_identity(database.container, account_id)
    digest, _, _ = _create_session(database.container, issuer, subject)
    request_id = uuid.uuid4()

    first = _scalar(
        database.container,
        "opspilot_auth_login",
        "SELECT auth.revoke_session("
        f"{_bytea_literal(digest)}, {_uuid_literal(request_id)}, 'user_logout');",
    )
    second = _scalar(
        database.container,
        "opspilot_auth_login",
        "SELECT auth.revoke_session("
        f"{_bytea_literal(digest)}, {_uuid_literal(request_id)}, 'user_logout');",
    )
    assert first == "t"
    assert second == "f"

    count = _scalar(
        database.container,
        "postgres",
        "SELECT count(*) FROM auth.global_audit_events "
        "WHERE event_type = 'session_revoked' "
        f"AND request_id = {_uuid_literal(request_id)};",
    )
    assert count == "1"


def test_record_login_failure_writes_global_audit(
    database: DisposableDatabase,
) -> None:
    request_id = uuid.uuid4()
    _psql(
        database.container,
        "opspilot_auth_login",
        f"SELECT auth.record_login_failure({_uuid_literal(request_id)}, 'bad_credentials');",
    )
    rows = _rows(
        database.container,
        "postgres",
        "SELECT event_type, outcome, reason_code, "
        "coalesce(actor_account_id::text, '') "
        "FROM auth.global_audit_events "
        f"WHERE request_id = {_uuid_literal(request_id)};",
    )
    assert rows == [["login_failed", "failure", "bad_credentials", ""]]


def test_self_membership_read_is_discovery_only(
    database: DisposableDatabase,
) -> None:
    account_id = _create_account(database.container)
    organisation_id, member_id = _seed_tenant(database.container, account_id)

    member_rows = _with_context(
        database.container,
        "opspilot_app",
        {"app.user_id": str(account_id)},
        "SELECT id, organisation_id FROM organisation_members;",
    )
    assert member_rows == [[str(member_id), str(organisation_id)]]

    organisation_rows = _with_context(
        database.container,
        "opspilot_app",
        {"app.user_id": str(account_id)},
        "SELECT id FROM organisations;",
    )
    assert organisation_rows == [[str(organisation_id)]]

    other_tenant = uuid.uuid4()
    tenant_rows = _with_context(
        database.container,
        "opspilot_app",
        {"app.tenant_id": str(other_tenant)},
        "SELECT id FROM organisation_members;",
    )
    assert str(member_id) not in {row[0] for row in tenant_rows}

    assert (
        _with_context_count(
            database.container,
            "opspilot_app",
            {"app.user_id": str(account_id)},
            "UPDATE organisation_members SET display_name = 'self-service' "
            f"WHERE id = {_uuid_literal(member_id)};",
        )
        == 0
    )
    # Migration 0008 revoked DELETE from the tenant runtime role: the
    # denial is now at the privilege layer (42501), stronger than the
    # previous RLS row-hiding that returned a zero row count (DB-CL-04).
    _expect_context_sqlstate(
        database.container,
        "opspilot_app",
        {"app.user_id": str(account_id)},
        f"DELETE FROM organisation_members WHERE id = {_uuid_literal(member_id)};",
        "42501",
    )


def test_app_cannot_link_or_relink_account_id(
    database: DisposableDatabase,
) -> None:
    account_id = _create_account(database.container)
    organisation_id = uuid.uuid4()
    _psql(
        database.container,
        "postgres",
        "INSERT INTO organisations (id, slug, name) VALUES ("
        f"{_uuid_literal(organisation_id)}, {_q(f'qa-{uuid.uuid4().hex[:20]}')}, "
        "'QA account link');",
    )

    member_id = uuid.uuid4()
    _psql(
        database.container,
        "opspilot_app",
        "BEGIN;\n"
        f"SET LOCAL app.tenant_id = {_q(str(organisation_id))};\n"
        "INSERT INTO organisation_members "
        "(id, organisation_id, identity_subject, email) VALUES ("
        f"{_uuid_literal(member_id)}, {_uuid_literal(organisation_id)}, "
        f"{_q(f'qa-subject-{uuid.uuid4().hex}')}, "
        f"{_q(f'qa-{uuid.uuid4().hex}@example.invalid')});\n"
        "COMMIT;",
    )

    _expect_context_sqlstate(
        database.container,
        "opspilot_app",
        {"app.tenant_id": str(organisation_id)},
        "UPDATE organisation_members SET account_id = "
        f"{_uuid_literal(account_id)} WHERE id = {_uuid_literal(member_id)};",
        "42501",
    )
    _expect_context_sqlstate(
        database.container,
        "opspilot_app",
        {"app.tenant_id": str(organisation_id)},
        "INSERT INTO organisation_members "
        "(organisation_id, identity_subject, email, account_id) VALUES ("
        f"{_uuid_literal(organisation_id)}, "
        f"{_q(f'qa-subject-{uuid.uuid4().hex}')}, "
        f"{_q(f'qa-{uuid.uuid4().hex}@example.invalid')}, "
        f"{_uuid_literal(account_id)});",
        "42501",
    )


def test_cross_tenant_writes_are_denied(
    database: DisposableDatabase,
) -> None:
    tenant_a, _ = _seed_tenant(database.container)
    tenant_b, _ = _seed_tenant(database.container)

    assert (
        _with_context_count(
            database.container,
            "opspilot_app",
            {"app.tenant_id": str(tenant_a)},
            f"UPDATE organisations SET name = 'cross-tenant' WHERE id = {_uuid_literal(tenant_b)};",
        )
        == 0
    )
    # Migration 0008 revoked DELETE from the tenant runtime role for every
    # tenant, so cross-tenant deletes are denied at the privilege layer
    # (42501) rather than merely hidden by RLS (DB-CL-04).
    _expect_context_sqlstate(
        database.container,
        "opspilot_app",
        {"app.tenant_id": str(tenant_a)},
        f"DELETE FROM organisations WHERE id = {_uuid_literal(tenant_b)};",
        "42501",
    )
    _expect_context_sqlstate(
        database.container,
        "opspilot_app",
        {"app.tenant_id": str(tenant_a)},
        "INSERT INTO organisation_members "
        "(organisation_id, identity_subject, email) VALUES ("
        f"{_uuid_literal(tenant_b)}, "
        f"{_q(f'qa-cross-{uuid.uuid4().hex}')}, "
        f"{_q(f'qa-cross-{uuid.uuid4().hex}@example.invalid')});",
        "42501",
    )


def test_identity_migration_is_one_shot(database: DisposableDatabase) -> None:
    sql = (MIGRATIONS_DIR / "0003_identity_session_foundation.sql").read_text(encoding="utf-8")
    result = _run_sql(database.container, sql, check=False)
    assert result.returncode != 0
    assert "0003_identity_session_foundation is already recorded" in result.stderr


def test_populated_release_0_1_database_upgrades_safely(
    legacy_database: DisposableDatabase,
) -> None:
    container = legacy_database.container
    organisation_ids = [uuid.uuid4() for _ in range(3)]
    member_specs = [
        (
            uuid.uuid4(),
            organisation_ids[0],
            f"legacy-subject-{uuid.uuid4().hex}",
            f"legacy-{uuid.uuid4().hex}@example.invalid",
            "owner",
            "active",
        ),
        (
            uuid.uuid4(),
            organisation_ids[0],
            f"legacy-subject-{uuid.uuid4().hex}",
            f"legacy-{uuid.uuid4().hex}@example.invalid",
            "member",
            "invited",
        ),
        (
            uuid.uuid4(),
            organisation_ids[1],
            f"legacy-subject-{uuid.uuid4().hex}",
            f"legacy-{uuid.uuid4().hex}@example.invalid",
            "admin",
            "active",
        ),
        (
            uuid.uuid4(),
            organisation_ids[2],
            f"legacy-subject-{uuid.uuid4().hex}",
            f"legacy-{uuid.uuid4().hex}@example.invalid",
            "viewer",
            "suspended",
        ),
    ]
    audit_specs = [
        (
            uuid.uuid4(),
            organisation_ids[0],
            member_specs[0][0],
            "organisation.created",
            "organisation",
            organisation_ids[0],
        ),
        (
            uuid.uuid4(),
            organisation_ids[0],
            member_specs[1][0],
            "membership.invited",
            "organisation_member",
            member_specs[1][0],
        ),
        (
            uuid.uuid4(),
            organisation_ids[1],
            member_specs[2][0],
            "membership.role_changed",
            "organisation_member",
            member_specs[2][0],
        ),
        (
            uuid.uuid4(),
            organisation_ids[2],
            member_specs[3][0],
            "membership.suspended",
            "organisation_member",
            member_specs[3][0],
        ),
    ]

    seed = ""
    for index, organisation_id in enumerate(organisation_ids):
        seed += (
            "INSERT INTO organisations (id, slug, name, status) VALUES ("
            f"{_uuid_literal(organisation_id)}, "
            f"{_q(f'legacy-org-{index}-{uuid.uuid4().hex[:8]}')}, "
            f"{_q(f'Legacy Organisation {index}')}, 'active');\n"
        )
    for member_id, organisation_id, subject, email, role, status in member_specs:
        seed += (
            "INSERT INTO organisation_members "
            "(id, organisation_id, identity_subject, email, display_name, "
            "role, status) VALUES ("
            f"{_uuid_literal(member_id)}, {_uuid_literal(organisation_id)}, "
            f"{_q(subject)}, {_q(email)}, "
            f"{_q(f'Legacy Member {member_id.hex[:8]}')}, "
            f"{_q(role)}, {_q(status)});\n"
        )
    for (
        audit_id,
        organisation_id,
        actor_member_id,
        action,
        entity_type,
        entity_id,
    ) in audit_specs:
        seed += (
            "INSERT INTO audit_events "
            "(id, organisation_id, actor_member_id, action, entity_type, "
            "entity_id, request_id, details) VALUES ("
            f"{_uuid_literal(audit_id)}, {_uuid_literal(organisation_id)}, "
            f"{_uuid_literal(actor_member_id)}, {_q(action)}, "
            f"{_q(entity_type)}, {_uuid_literal(entity_id)}, "
            f"{_q(f'legacy-request-{uuid.uuid4().hex}')}, "
            '\'{"source":"release-0.1"}\'::jsonb);\n'
        )
    _psql(container, "postgres", seed)

    assert _rows(
        container,
        "postgres",
        "SELECT version FROM schema_migrations ORDER BY version;",
    ) == [
        ["0001_organisation_members"],
        ["0002_runtime_role_privileges"],
    ]

    organisation_snapshot = _rows(
        container,
        "postgres",
        "SELECT id, slug, name, status FROM organisations ORDER BY id;",
    )
    member_snapshot = _rows(
        container,
        "postgres",
        "SELECT id, organisation_id, identity_subject, email, display_name, "
        "role, status, created_at::text, updated_at::text "
        "FROM organisation_members ORDER BY id;",
    )
    audit_snapshot = _rows(
        container,
        "postgres",
        "SELECT id, organisation_id, actor_member_id, action, entity_type, "
        "entity_id, request_id, details::text, occurred_at::text "
        "FROM audit_events ORDER BY id;",
    )
    assert len(organisation_snapshot) == len(organisation_ids)
    assert len(member_snapshot) == len(member_specs)
    assert len(audit_snapshot) == len(audit_specs)

    migration_sql = (MIGRATIONS_DIR / "0003_identity_session_foundation.sql").read_text(
        encoding="utf-8"
    )
    _run_sql(container, migration_sql)

    assert (
        _rows(
            container,
            "postgres",
            "SELECT id, slug, name, status FROM organisations ORDER BY id;",
        )
        == organisation_snapshot
    )
    assert (
        _rows(
            container,
            "postgres",
            "SELECT id, organisation_id, identity_subject, email, display_name, "
            "role, status, created_at::text, updated_at::text "
            "FROM organisation_members ORDER BY id;",
        )
        == member_snapshot
    )
    assert (
        _rows(
            container,
            "postgres",
            "SELECT id, organisation_id, actor_member_id, action, entity_type, "
            "entity_id, request_id, details::text, occurred_at::text "
            "FROM audit_events ORDER BY id;",
        )
        == audit_snapshot
    )
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT count(*) FROM organisation_members WHERE account_id IS NOT NULL;",
        )
        == "0"
    )
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'public' "
            "AND table_name = 'organisation_members' "
            "AND column_name = 'account_id';",
        )
        == "YES"
    )

    member_policies = {
        row[0]: row[1]
        for row in _rows(
            container,
            "postgres",
            "SELECT policyname, cmd FROM pg_policies "
            "WHERE schemaname = 'public' "
            "AND tablename = 'organisation_members';",
        )
    }
    assert member_policies == {
        "organisation_members_select": "SELECT",
        "organisation_members_insert": "INSERT",
        "organisation_members_update": "UPDATE",
        "organisation_members_delete": "DELETE",
    }
    organisation_policies = {
        row[0]: row[1]
        for row in _rows(
            container,
            "postgres",
            "SELECT policyname, cmd FROM pg_policies "
            "WHERE schemaname = 'public' AND tablename = 'organisations';",
        )
    }
    assert organisation_policies == {
        "organisations_select": "SELECT",
        "organisations_insert": "INSERT",
        "organisations_update": "UPDATE",
        "organisations_delete": "DELETE",
    }
    auth_rls = _rows(
        container,
        "postgres",
        "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
        "FROM pg_class AS c "
        "JOIN pg_namespace AS n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'auth' "
        "AND c.relname IN ('accounts', 'external_identities', "
        "'web_sessions', 'global_audit_events') "
        "ORDER BY c.relname;",
    )
    assert len(auth_rls) == 4
    assert all(row[1] == "t" and row[2] == "t" for row in auth_rls)

    constraint_names = {
        row[0]
        for row in _rows(
            container,
            "postgres",
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid IN ('organisation_members'::regclass, "
            "'auth.web_sessions'::regclass);",
        )
    }
    assert "organisation_members_account_id_fkey" in constraint_names
    assert "web_sessions_digest_length" in constraint_names
    assert "web_sessions_digest_unique" in constraint_names

    index_names = {
        row[0]
        for row in _rows(
            container,
            "postgres",
            "SELECT indexname FROM pg_indexes "
            "WHERE schemaname IN ('public', 'auth') "
            "AND indexname IN ('organisation_members_org_account_unique', "
            "'organisation_members_account_lookup');",
        )
    }
    assert index_names == {
        "organisation_members_org_account_unique",
        "organisation_members_account_lookup",
    }

    first_organisation = str(organisation_ids[0])
    assert _with_context(
        container,
        "opspilot_app",
        {"app.tenant_id": first_organisation},
        "SELECT id FROM organisations ORDER BY id;",
    ) == [[first_organisation]]
    expected_members = sorted(
        str(spec[0]) for spec in member_specs if spec[1] == organisation_ids[0]
    )
    assert [
        row[0]
        for row in _with_context(
            container,
            "opspilot_app",
            {"app.tenant_id": first_organisation},
            "SELECT id FROM organisation_members ORDER BY id;",
        )
    ] == expected_members
    expected_audits = sorted(str(spec[0]) for spec in audit_specs if spec[1] == organisation_ids[0])
    assert [
        row[0]
        for row in _with_context(
            container,
            "opspilot_app",
            {"app.tenant_id": first_organisation},
            "SELECT id FROM audit_events ORDER BY id;",
        )
    ] == expected_audits

    assert (
        _rows(
            container,
            "opspilot_auth_login",
            "SELECT * FROM auth.resolve_verified_identity('none', 'none');",
        )
        == []
    )
    probe_request = uuid.uuid4()
    _psql(
        container,
        "opspilot_auth_login",
        f"SELECT auth.record_login_failure({_uuid_literal(probe_request)}, 'upgrade_probe');",
    )
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT count(*) FROM auth.global_audit_events "
            f"WHERE request_id = {_uuid_literal(probe_request)};",
        )
        == "1"
    )

    second_apply = _run_sql(container, migration_sql, check=False)
    assert second_apply.returncode != 0
    assert "0003_identity_session_foundation is already recorded" in second_apply.stderr
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT count(*) FROM schema_migrations "
            "WHERE version = '0003_identity_session_foundation';",
        )
        == "1"
    )
    assert (
        _rows(
            container,
            "postgres",
            "SELECT id, slug, name, status FROM organisations ORDER BY id;",
        )
        == organisation_snapshot
    )
    assert (
        _rows(
            container,
            "postgres",
            "SELECT id, organisation_id, identity_subject, email, display_name, "
            "role, status, created_at::text, updated_at::text "
            "FROM organisation_members ORDER BY id;",
        )
        == member_snapshot
    )


def _audit_rows_containing(container: str, table: str, value: str) -> int:
    return int(
        _scalar(
            container,
            "postgres",
            f"SELECT count(*) FROM {table} AS event "
            f"WHERE strpos(to_jsonb(event)::text, {_q(value)}) > 0;",
        )
    )


def test_session_secrets_are_absent_from_persisted_audit_records(
    database: DisposableDatabase,
) -> None:
    container = database.container
    account_id = _create_account(container)
    issuer, subject = _link_identity(container, account_id)
    digest = secrets.token_bytes(32)
    rotated_digest = secrets.token_bytes(32)
    raw_token = "synthetic-raw-session-" + secrets.token_hex(16)
    create_request = uuid.uuid4()
    rotate_request = uuid.uuid4()
    revoke_request = uuid.uuid4()
    failure_request = uuid.uuid4()
    unprovisioned_request = uuid.uuid4()

    _rows(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_session("
        f"{_q(issuer)}, {_q(subject)}, {_bytea_literal(digest)}, "
        f"{_uuid_literal(create_request)});",
    )
    _rows(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.rotate_session("
        f"{_bytea_literal(digest)}, {_bytea_literal(rotated_digest)}, "
        f"{_uuid_literal(rotate_request)});",
    )
    assert (
        _scalar(
            container,
            "opspilot_auth_login",
            "SELECT auth.revoke_session("
            f"{_bytea_literal(rotated_digest)}, "
            f"{_uuid_literal(revoke_request)}, 'user_logout');",
        )
        == "t"
    )
    _psql(
        container,
        "opspilot_auth_login",
        f"SELECT auth.record_login_failure({_uuid_literal(failure_request)}, 'bad_credentials');",
    )
    _rows(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_session("
        f"'unknown-issuer', 'unknown-subject', "
        f"{_bytea_literal(secrets.token_bytes(32))}, "
        f"{_uuid_literal(unprovisioned_request)});",
    )

    assert (
        _scalar(
            container,
            "postgres",
            "SELECT count(*) FROM auth.web_sessions "
            f"WHERE session_digest = {_bytea_literal(digest)};",
        )
        == "1"
    )
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT count(*) FROM auth.web_sessions "
            f"WHERE session_digest = {_bytea_literal(rotated_digest)};",
        )
        == "1"
    )
    event_count = _scalar(
        container,
        "postgres",
        "SELECT count(*) FROM auth.global_audit_events "
        "WHERE request_id IN ("
        f"{_uuid_literal(create_request)}, {_uuid_literal(rotate_request)}, "
        f"{_uuid_literal(revoke_request)}, {_uuid_literal(failure_request)}, "
        f"{_uuid_literal(unprovisioned_request)});",
    )
    assert event_count == "5"

    synthetic_secrets = (
        raw_token,
        digest.hex(),
        rotated_digest.hex(),
        base64.b64encode(digest).decode("ascii"),
        base64.b64encode(rotated_digest).decode("ascii"),
    )
    for secret in synthetic_secrets:
        assert _audit_rows_containing(container, "auth.global_audit_events", secret) == 0
        assert _audit_rows_containing(container, "audit_events", secret) == 0


def test_create_session_rejects_null_empty_and_wrong_length_digests(
    database: DisposableDatabase,
) -> None:
    container = database.container
    account_id = _create_account(container)
    issuer, subject = _link_identity(container, account_id)
    invalid_digests = {
        "null": "NULL",
        "empty": "''::bytea",
        "one_byte": _bytea_literal(b"\x00"),
        "sixteen_bytes": _bytea_literal(b"\x01" * 16),
        "thirty_one_bytes": _bytea_literal(b"\x02" * 31),
        "thirty_three_bytes": _bytea_literal(b"\x03" * 33),
    }
    for label, literal in invalid_digests.items():
        request_id = uuid.uuid4()
        _expect_sqlstate(
            container,
            "opspilot_auth_login",
            "SELECT * FROM auth.create_session("
            f"{_q(issuer)}, {_q(subject)}, {literal}, "
            f"{_uuid_literal(request_id)});",
            "22023",
        )
        assert (
            _scalar(
                container,
                "postgres",
                "SELECT count(*) FROM auth.global_audit_events "
                f"WHERE request_id = {_uuid_literal(request_id)};",
            )
            == "0"
        ), f"{label} digest unexpectedly wrote an audit event"

    valid_digest = secrets.token_bytes(32)
    valid_request = uuid.uuid4()
    rows = _rows(
        container,
        "opspilot_auth_login",
        "SELECT session_id, account_id FROM auth.create_session("
        f"{_q(issuer)}, {_q(subject)}, {_bytea_literal(valid_digest)}, "
        f"{_uuid_literal(valid_request)});",
    )
    assert len(rows) == 1
    assert rows[0][1] == str(account_id)
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT count(*) FROM auth.web_sessions "
            f"WHERE session_digest = {_bytea_literal(valid_digest)};",
        )
        == "1"
    )
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT count(*) FROM auth.global_audit_events "
            "WHERE event_type = 'login_succeeded' "
            f"AND request_id = {_uuid_literal(valid_request)};",
        )
        == "1"
    )


def test_web_session_digest_length_is_enforced_by_database(
    database: DisposableDatabase,
) -> None:
    container = database.container
    account_id = _create_account(container)
    _expect_sqlstate(
        container,
        "postgres",
        "INSERT INTO auth.web_sessions "
        "(account_id, session_digest, idle_expires_at, absolute_expires_at) "
        "VALUES ("
        f"{_uuid_literal(account_id)}, {_bytea_literal(b'x' * 31)}, "
        "now() + interval '30 minutes', now() + interval '12 hours');",
        "23514",
    )
    _expect_sqlstate(
        container,
        "postgres",
        "INSERT INTO auth.web_sessions "
        "(account_id, session_digest, idle_expires_at, absolute_expires_at) "
        "VALUES ("
        f"{_uuid_literal(account_id)}, NULL, "
        "now() + interval '30 minutes', now() + interval '12 hours');",
        "23502",
    )
    valid_digest = secrets.token_bytes(32)
    _psql(
        container,
        "postgres",
        "INSERT INTO auth.web_sessions "
        "(account_id, session_digest, idle_expires_at, absolute_expires_at) "
        "VALUES ("
        f"{_uuid_literal(account_id)}, {_bytea_literal(valid_digest)}, "
        "now() + interval '30 minutes', now() + interval '12 hours');",
    )
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT count(*) FROM auth.web_sessions "
            f"WHERE session_digest = {_bytea_literal(valid_digest)};",
        )
        == "1"
    )


def test_reconciliation_dry_run_apply_and_idempotence(
    database: DisposableDatabase,
) -> None:
    container = database.container
    organisation_id, member_id, subject = _seed_legacy_tenant(container)
    account_id = _create_account(container)
    mapping = [(organisation_id, subject, account_id, "CHG-SYNTHETIC-RECON-001")]
    before_member = _rows(
        container,
        "postgres",
        "SELECT identity_subject, email, display_name, role, status, "
        "created_at::text, updated_at::text, account_id "
        "FROM organisation_members "
        f"WHERE id = {_uuid_literal(member_id)};",
    )
    before_audit_count = int(_scalar(container, "postgres", "SELECT count(*) FROM audit_events;"))
    batch = f"RECON-{uuid.uuid4().hex}"

    dry_run = _run_reconciliation(container, mapping, apply=False, batch=batch)
    dry_rows = _reconciliation_report_rows(dry_run)
    assert len(dry_rows) == 1
    assert dry_rows[0][5] == "would_link"
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT account_id IS NULL FROM organisation_members "
            f"WHERE id = {_uuid_literal(member_id)};",
        )
        == "t"
    )
    assert (
        int(_scalar(container, "postgres", "SELECT count(*) FROM audit_events;"))
        == before_audit_count
    )

    applied = _run_reconciliation(container, mapping, apply=True, batch=batch)
    applied_rows = _reconciliation_report_rows(applied)
    assert len(applied_rows) == 1
    assert applied_rows[0][5] == "linked"
    assert _scalar(
        container,
        "postgres",
        f"SELECT account_id FROM organisation_members WHERE id = {_uuid_literal(member_id)};",
    ) == str(account_id)
    after_member = _rows(
        container,
        "postgres",
        "SELECT identity_subject, email, display_name, role, status, "
        "created_at::text, updated_at::text, account_id "
        "FROM organisation_members "
        f"WHERE id = {_uuid_literal(member_id)};",
    )
    assert after_member[0][:6] == before_member[0][:6]

    audit_rows = _rows(
        container,
        "postgres",
        "SELECT action, entity_type, entity_id, request_id, details::text "
        "FROM audit_events "
        "WHERE action = 'identity.legacy_account_linked' "
        f"AND request_id = {_q(batch)};",
    )
    assert len(audit_rows) == 1
    assert audit_rows[0][0] == "identity.legacy_account_linked"
    assert audit_rows[0][1] == "organisation_member"
    assert audit_rows[0][2] == str(member_id)
    assert str(account_id) in audit_rows[0][4]
    assert subject in audit_rows[0][4]
    assert (
        int(_scalar(container, "postgres", "SELECT count(*) FROM audit_events;"))
        == before_audit_count + 1
    )

    repeated = _run_reconciliation(container, mapping, apply=True, batch=f"{batch}-repeat")
    repeated_rows = _reconciliation_report_rows(repeated)
    assert len(repeated_rows) == 1
    assert repeated_rows[0][5] == "unchanged"
    assert _scalar(
        container,
        "postgres",
        f"SELECT account_id FROM organisation_members WHERE id = {_uuid_literal(member_id)};",
    ) == str(account_id)
    assert (
        int(_scalar(container, "postgres", "SELECT count(*) FROM audit_events;"))
        == before_audit_count + 1
    )


def test_reconciliation_rejects_invalid_mappings_without_changes(
    database: DisposableDatabase,
) -> None:
    container = database.container
    organisation_id, member_id, subject = _seed_legacy_tenant(container)
    account_a = _create_account(container)
    account_b = _create_account(container)
    other_member_id, other_subject = _add_legacy_member(container, organisation_id)
    before_member = _rows(
        container,
        "postgres",
        "SELECT identity_subject, email, display_name, role, status, "
        "created_at::text, updated_at::text, account_id "
        "FROM organisation_members "
        f"WHERE id = {_uuid_literal(member_id)};",
    )
    before_other = _rows(
        container,
        "postgres",
        f"SELECT account_id FROM organisation_members WHERE id = {_uuid_literal(other_member_id)};",
    )
    before_audit_count = int(_scalar(container, "postgres", "SELECT count(*) FROM audit_events;"))

    invalid_batches = {
        "ambiguous_batch": [
            (organisation_id, subject, account_a, "CHG-SYNTHETIC-AMBIGUOUS"),
            (organisation_id, subject, account_b, "CHG-SYNTHETIC-AMBIGUOUS"),
        ],
        "missing_account": [(organisation_id, subject, uuid.uuid4(), "CHG-SYNTHETIC-MISSING")],
        "missing_membership": [
            (
                organisation_id,
                f"missing-subject-{uuid.uuid4().hex}",
                account_a,
                "CHG-SYNTHETIC-MISSING-MEMBER",
            )
        ],
        "duplicate_assignment": [
            (organisation_id, subject, account_a, "CHG-SYNTHETIC-DUPLICATE"),
            (
                organisation_id,
                other_subject,
                account_a,
                "CHG-SYNTHETIC-DUPLICATE",
            ),
        ],
    }
    for label, mapping in invalid_batches.items():
        result = _run_reconciliation(
            container,
            mapping,
            apply=True,
            batch=f"RECON-{uuid.uuid4().hex}",
            check=False,
        )
        assert result.returncode != 0, label
        assert "legacy account reconciliation rejected" in result.stderr, label
        assert (
            _rows(
                container,
                "postgres",
                "SELECT identity_subject, email, display_name, role, status, "
                "created_at::text, updated_at::text, account_id "
                "FROM organisation_members "
                f"WHERE id = {_uuid_literal(member_id)};",
            )
            == before_member
        ), label
        assert (
            _rows(
                container,
                "postgres",
                "SELECT account_id FROM organisation_members "
                f"WHERE id = {_uuid_literal(other_member_id)};",
            )
            == before_other
        ), label
        assert (
            int(
                _scalar(
                    container,
                    "postgres",
                    "SELECT count(*) FROM audit_events;",
                )
            )
            == before_audit_count
        ), label


def test_reconciliation_rejects_existing_link_conflicts(
    database: DisposableDatabase,
) -> None:
    container = database.container
    organisation_id, member_id, subject = _seed_legacy_tenant(container)
    account_a = _create_account(container)
    account_b = _create_account(container)
    batch = f"RECON-{uuid.uuid4().hex}"
    _run_reconciliation(
        container,
        [(organisation_id, subject, account_a, "CHG-SYNTHETIC-LINK")],
        apply=True,
        batch=batch,
    )
    audit_count = int(_scalar(container, "postgres", "SELECT count(*) FROM audit_events;"))

    different_account = _run_reconciliation(
        container,
        [(organisation_id, subject, account_b, "CHG-SYNTHETIC-LINK")],
        apply=True,
        batch=f"{batch}-conflict",
        check=False,
    )
    assert different_account.returncode != 0
    assert "legacy account reconciliation rejected" in different_account.stderr
    assert _scalar(
        container,
        "postgres",
        f"SELECT account_id FROM organisation_members WHERE id = {_uuid_literal(member_id)};",
    ) == str(account_a)
    assert int(_scalar(container, "postgres", "SELECT count(*) FROM audit_events;")) == audit_count

    other_member_id, other_subject = _add_legacy_member(container, organisation_id)
    duplicate_account = _run_reconciliation(
        container,
        [
            (
                organisation_id,
                other_subject,
                account_a,
                "CHG-SYNTHETIC-DUPLICATE-ACCOUNT",
            )
        ],
        apply=True,
        batch=f"{batch}-duplicate",
        check=False,
    )
    assert duplicate_account.returncode != 0
    assert "legacy account reconciliation rejected" in duplicate_account.stderr
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT account_id IS NULL FROM organisation_members "
            f"WHERE id = {_uuid_literal(other_member_id)};",
        )
        == "t"
    )
    assert int(_scalar(container, "postgres", "SELECT count(*) FROM audit_events;")) == audit_count


def test_oidc_transaction_is_single_use_and_database_expired(
    database: DisposableDatabase,
) -> None:
    container = database.container
    state_digest = secrets.token_bytes(32)
    binding_digest = secrets.token_bytes(32)
    nonce = f"nonce-{secrets.token_hex(8)}"
    ciphertext = secrets.token_bytes(64)
    return_path = "/organisations?tab=members"
    request_id = uuid.uuid4()

    rows = _rows(
        container,
        "opspilot_auth_login",
        "SELECT transaction_id, "
        "extract(epoch FROM (expires_at - now())) "
        "FROM auth.create_oidc_transaction("
        f"{_bytea_literal(state_digest)}, {_bytea_literal(binding_digest)}, "
        f"{_q(nonce)}, {_bytea_literal(ciphertext)}, {_q(return_path)}, "
        f"{_uuid_literal(request_id)});",
    )
    assert len(rows) == 1
    assert 8 * 60 <= float(rows[0][1]) <= 11 * 60

    consumed = _rows(
        container,
        "opspilot_auth_login",
        "SELECT nonce, encode(code_verifier_ciphertext, 'hex'), "
        "return_path, request_id "
        "FROM auth.consume_oidc_transaction("
        f"{_bytea_literal(state_digest)}, {_bytea_literal(binding_digest)});",
    )
    assert consumed == [[nonce, ciphertext.hex(), return_path, str(request_id)]]

    assert (
        _rows(
            container,
            "opspilot_auth_login",
            "SELECT * FROM auth.consume_oidc_transaction("
            f"{_bytea_literal(state_digest)}, {_bytea_literal(binding_digest)});",
        )
        == []
    )

    expired_digest = secrets.token_bytes(32)
    expired_binding = secrets.token_bytes(32)
    _rows(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_oidc_transaction("
        f"{_bytea_literal(expired_digest)}, {_bytea_literal(expired_binding)}, "
        f"{_q(f'nonce-{secrets.token_hex(8)}')}, "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', "
        f"{_uuid_literal(uuid.uuid4())});",
    )
    _psql(
        container,
        "postgres",
        "UPDATE auth.oidc_transactions "
        "SET created_at = now() - interval '20 minutes', "
        "    expires_at = now() - interval '10 minutes' "
        f"WHERE state_digest = {_bytea_literal(expired_digest)};",
    )
    assert (
        _rows(
            container,
            "opspilot_auth_login",
            "SELECT * FROM auth.consume_oidc_transaction("
            f"{_bytea_literal(expired_digest)}, {_bytea_literal(expired_binding)});",
        )
        == []
    )


def test_oidc_transaction_requires_the_matching_browser_binding(
    database: DisposableDatabase,
) -> None:
    container = database.container
    state_digest = secrets.token_bytes(32)
    binding_digest = secrets.token_bytes(32)
    nonce = f"nonce-{secrets.token_hex(8)}"
    ciphertext = secrets.token_bytes(64)
    request_id = uuid.uuid4()

    _rows(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_oidc_transaction("
        f"{_bytea_literal(state_digest)}, {_bytea_literal(binding_digest)}, "
        f"{_q(nonce)}, {_bytea_literal(ciphertext)}, '/', "
        f"{_uuid_literal(request_id)});",
    )

    # A mismatched binding must not consume or reveal the transaction.
    assert (
        _rows(
            container,
            "opspilot_auth_login",
            "SELECT * FROM auth.consume_oidc_transaction("
            f"{_bytea_literal(state_digest)}, {_bytea_literal(secrets.token_bytes(32))});",
        )
        == []
    )
    assert (
        _scalar(
            container,
            "postgres",
            "SELECT count(*) FROM auth.oidc_transactions "
            f"WHERE state_digest = {_bytea_literal(state_digest)} "
            "AND consumed_at IS NULL;",
        )
        == "1"
    )

    consumed = _rows(
        container,
        "opspilot_auth_login",
        "SELECT nonce, encode(code_verifier_ciphertext, 'hex'), return_path, request_id "
        "FROM auth.consume_oidc_transaction("
        f"{_bytea_literal(state_digest)}, {_bytea_literal(binding_digest)});",
    )
    assert consumed == [[nonce, ciphertext.hex(), "/", str(request_id)]]


def test_oidc_transaction_creation_prunes_consumed_and_expired_rows(
    database: DisposableDatabase,
) -> None:
    container = database.container

    _rows(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_oidc_transaction("
        f"{_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-one-live', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', "
        f"{_uuid_literal(uuid.uuid4())});",
    )
    _psql(
        container,
        "postgres",
        "INSERT INTO auth.oidc_transactions ("
        "state_digest, binding_digest, nonce, code_verifier_ciphertext, "
        "return_path, request_id, created_at, expires_at, consumed_at) VALUES "
        f"({_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-one-expired', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', {_uuid_literal(uuid.uuid4())}, "
        "now() - interval '30 minutes', now() - interval '20 minutes', NULL), "
        f"({_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-one-consumed', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', {_uuid_literal(uuid.uuid4())}, "
        "now() - interval '30 minutes', now() - interval '20 minutes', "
        "now() - interval '19 minutes'), "
        f"({_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-one-consumed-live', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', {_uuid_literal(uuid.uuid4())}, "
        "now(), now() + interval '10 minutes', now());",
    )

    _rows(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_oidc_transaction("
        f"{_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-one-new', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', "
        f"{_uuid_literal(uuid.uuid4())});",
    )

    remaining = {
        row[0]
        for row in _rows(
            container,
            "postgres",
            "SELECT nonce FROM auth.oidc_transactions "
            "WHERE nonce LIKE 'prune-one-%';",
        )
    }
    assert remaining == {"prune-one-live", "prune-one-new", "prune-one-consumed-live"}


def test_oidc_transaction_pruning_is_bounded_per_creation(
    database: DisposableDatabase,
) -> None:
    container = database.container

    _psql(
        container,
        "postgres",
        "INSERT INTO auth.oidc_transactions ("
        "state_digest, binding_digest, nonce, code_verifier_ciphertext, "
        "return_path, request_id, created_at, expires_at, consumed_at) "
        "SELECT sha256(convert_to('prune-batch-state-' || g, 'UTF8')), "
        "       sha256(convert_to('prune-batch-binding-' || g, 'UTF8')), "
        "       'prune-batch-' || g, decode(repeat('00', 64), 'hex'), '/', "
        "       gen_random_uuid(), now() - interval '30 minutes', "
        "       now() - interval '20 minutes' + (g || ' seconds')::interval, "
        "       CASE WHEN g % 2 = 0 THEN now() - interval '19 minutes' END "
        "FROM generate_series(1, 105) AS g;",
    )

    _rows(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_oidc_transaction("
        f"{_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-batch-new', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', "
        f"{_uuid_literal(uuid.uuid4())});",
    )

    remaining = {
        row[0]
        for row in _rows(
            container,
            "postgres",
            "SELECT nonce FROM auth.oidc_transactions "
            "WHERE nonce LIKE 'prune-batch-%';",
        )
    }
    assert remaining == {
        "prune-batch-101",
        "prune-batch-102",
        "prune-batch-103",
        "prune-batch-104",
        "prune-batch-105",
        "prune-batch-new",
    }


def test_create_oidc_transaction_prune_skips_locked_expired_rows(
    database: DisposableDatabase,
) -> None:
    """DB-CL-08/0009: a locked expired row is skipped, never blocking creation.

    A holder transaction locks the oldest expired row FOR UPDATE and stays
    open. Creating a transaction must complete promptly (bounded here by a
    10s statement timeout, which the pre-0009 prune would hit), prune the
    unlocked expired rows, and leave the locked and live rows untouched.
    """
    container = database.container
    _psql(
        container,
        "postgres",
        "INSERT INTO auth.oidc_transactions ("
        "state_digest, binding_digest, nonce, code_verifier_ciphertext, "
        "return_path, request_id, created_at, expires_at, consumed_at) VALUES "
        f"({_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-lock-held', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', {_uuid_literal(uuid.uuid4())}, "
        "now() - interval '30 minutes', now() - interval '20 minutes', NULL), "
        f"({_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-lock-free1', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', {_uuid_literal(uuid.uuid4())}, "
        "now() - interval '30 minutes', now() - interval '19 minutes', NULL), "
        f"({_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-lock-free2', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', {_uuid_literal(uuid.uuid4())}, "
        "now() - interval '30 minutes', now() - interval '18 minutes', NULL), "
        f"({_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-lock-live', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', {_uuid_literal(uuid.uuid4())}, "
        "now(), now() + interval '10 minutes', NULL);",
    )

    holder = subprocess.Popen(
        [
            "docker",
            "exec",
            "-i",
            container,
            "psql",
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-q",
            "-A",
            "-t",
            "-F",
            "|",
            "-f",
            "-",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    lines: queue.Queue[str] = queue.Queue()

    def pump() -> None:
        assert holder.stdout is not None
        for line in holder.stdout:
            lines.put(line)

    threading.Thread(target=pump, daemon=True).start()
    try:
        assert holder.stdin is not None
        holder.stdin.write(
            "BEGIN;\n"
            "SELECT id FROM auth.oidc_transactions "
            "WHERE nonce = 'prune-lock-held' FOR UPDATE;\n"
            "SELECT 'LOCK_ACQUIRED';\n"
        )
        holder.stdin.flush()
        deadline = time.monotonic() + 30
        seen: list[str] = []
        while "LOCK_ACQUIRED" not in seen:
            remaining = deadline - time.monotonic()
            assert remaining > 0, f"lock holder never acquired the row lock: {seen}"
            seen.append(lines.get(timeout=remaining).strip())

        created = _rows(
            container,
            "opspilot_auth_login",
            "SET statement_timeout = '10s'; "
            "SELECT * FROM auth.create_oidc_transaction("
            f"{_bytea_literal(secrets.token_bytes(32))}, "
            f"{_bytea_literal(secrets.token_bytes(32))}, 'prune-lock-new', "
            f"{_bytea_literal(secrets.token_bytes(64))}, '/', "
            f"{_uuid_literal(uuid.uuid4())});",
        )
        assert len(created) == 1
    finally:
        try:
            if holder.stdin is not None:
                holder.stdin.write("ROLLBACK;\n")
                holder.stdin.flush()
                holder.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        try:
            holder.wait(timeout=15)
        except subprocess.TimeoutExpired:
            holder.kill()
            holder.wait(timeout=15)

    remaining = {
        row[0]
        for row in _rows(
            container,
            "postgres",
            "SELECT nonce FROM auth.oidc_transactions "
            "WHERE nonce LIKE 'prune-lock-%';",
        )
    }
    assert remaining == {"prune-lock-held", "prune-lock-live", "prune-lock-new"}


def test_auth_runtime_cannot_delete_oidc_transactions_directly(
    database: DisposableDatabase,
) -> None:
    _expect_sqlstate(
        database.container,
        "opspilot_auth_login",
        "DELETE FROM auth.oidc_transactions;",
        "42501",
    )


def test_retention_delete_policy_only_admits_expired_rows(
    database: DisposableDatabase,
) -> None:
    """The function owner's DELETE policy must not become a general delete grant."""

    container = database.container
    _psql(
        container,
        "postgres",
        "INSERT INTO auth.oidc_transactions ("
        "state_digest, binding_digest, nonce, code_verifier_ciphertext, "
        "return_path, request_id, created_at, expires_at) VALUES "
        f"({_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'owner-delete-live', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', {_uuid_literal(uuid.uuid4())}, "
        "now(), now() + interval '10 minutes'), "
        f"({_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'owner-delete-expired', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', {_uuid_literal(uuid.uuid4())}, "
        "now() - interval '20 minutes', now() - interval '10 minutes');",
    )

    deleted = _rows(
        container,
        "postgres",
        "BEGIN;"
        "SET LOCAL ROLE opspilot_session_fn_owner;"
        "WITH removed AS ("
        "  DELETE FROM auth.oidc_transactions"
        "   WHERE nonce IN ('owner-delete-live', 'owner-delete-expired')"
        "  RETURNING nonce"
        ") SELECT nonce FROM removed ORDER BY nonce;"
        "COMMIT;",
    )
    assert deleted == [["owner-delete-expired"]]

    remaining = _rows(
        container,
        "postgres",
        "SELECT nonce FROM auth.oidc_transactions WHERE nonce = 'owner-delete-live';",
    )
    assert remaining == [["owner-delete-live"]]


def test_oidc_transaction_functions_validate_inputs(
    database: DisposableDatabase,
) -> None:
    container = database.container
    _expect_sqlstate(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_oidc_transaction("
        f"{_bytea_literal(b'x' * 31)}, {_bytea_literal(secrets.token_bytes(32))}, "
        f"'nonce', {_bytea_literal(secrets.token_bytes(64))}, '/', "
        f"{_uuid_literal(uuid.uuid4())});",
        "22023",
    )
    _expect_sqlstate(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_oidc_transaction("
        f"{_bytea_literal(secrets.token_bytes(32))}, {_bytea_literal(b'x' * 31)}, "
        f"'nonce', {_bytea_literal(secrets.token_bytes(64))}, '/', "
        f"{_uuid_literal(uuid.uuid4())});",
        "22023",
    )
    _expect_sqlstate(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_oidc_transaction("
        f"{_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, '', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', "
        f"{_uuid_literal(uuid.uuid4())});",
        "22023",
    )
    _expect_sqlstate(
        container,
        "opspilot_auth_login",
        "SELECT * FROM auth.create_oidc_transaction("
        f"{_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'nonce', "
        f"{_bytea_literal(b'')}, '/', "
        f"{_uuid_literal(uuid.uuid4())});",
        "22023",
    )
    assert (
        _rows(
            container,
            "opspilot_auth_login",
            "SELECT * FROM auth.consume_oidc_transaction("
            f"{_bytea_literal(b'x' * 31)}, {_bytea_literal(secrets.token_bytes(32))});",
        )
        == []
    )
    assert (
        _rows(
            container,
            "opspilot_auth_login",
            "SELECT * FROM auth.consume_oidc_transaction("
            f"{_bytea_literal(secrets.token_bytes(32))}, {_bytea_literal(b'x' * 31)});",
        )
        == []
    )


def test_oidc_transaction_store_does_not_keep_raw_state(
    database: DisposableDatabase,
) -> None:
    container = database.container
    columns = {
        row[0]
        for row in _rows(
            container,
            "postgres",
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'auth' "
            "AND table_name = 'oidc_transactions';",
        )
    }
    assert columns == {
        "id",
        "state_digest",
        "binding_digest",
        "nonce",
        "code_verifier_ciphertext",
        "return_path",
        "request_id",
        "created_at",
        "expires_at",
        "consumed_at",
    }
    assert "state" not in columns
    assert "binding" not in columns
    assert "code_verifier" not in columns

    rls = _rows(
        container,
        "postgres",
        "SELECT c.relrowsecurity, c.relforcerowsecurity "
        "FROM pg_class AS c "
        "JOIN pg_namespace AS n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'auth' AND c.relname = 'oidc_transactions';",
    )
    assert rls == [["t", "t"]]


def test_tenant_runtime_cannot_execute_oidc_transaction_functions(
    database: DisposableDatabase,
) -> None:
    container = database.container
    _expect_sqlstate(
        container,
        "opspilot_app",
        "SELECT * FROM auth.create_oidc_transaction("
        f"{_bytea_literal(secrets.token_bytes(32))}, "
        f"{_bytea_literal(secrets.token_bytes(32))}, 'nonce', "
        f"{_bytea_literal(secrets.token_bytes(64))}, '/', "
        f"{_uuid_literal(uuid.uuid4())});",
        "42501",
    )
    _expect_sqlstate(
        container,
        "opspilot_app",
        "SELECT * FROM auth.consume_oidc_transaction("
        f"{_bytea_literal(secrets.token_bytes(32))}, {_bytea_literal(secrets.token_bytes(32))});",
        "42501",
    )


def test_oidc_transaction_migration_is_one_shot(
    database: DisposableDatabase,
) -> None:
    sql = (MIGRATIONS_DIR / "0004_oidc_transaction_store.sql").read_text(encoding="utf-8")
    result = _run_sql(database.container, sql, check=False)
    assert result.returncode != 0
    assert "0004_oidc_transaction_store is already recorded" in result.stderr


def test_oidc_browser_binding_migration_is_one_shot(
    database: DisposableDatabase,
) -> None:
    sql = (MIGRATIONS_DIR / "0006_oidc_browser_binding.sql").read_text(encoding="utf-8")
    result = _run_sql(database.container, sql, check=False)
    assert result.returncode != 0
    assert "0006_oidc_browser_binding is already recorded" in result.stderr


def test_tenant_runtime_has_no_delete_privilege(
    database: DisposableDatabase,
) -> None:
    """Migration 0008: opspilot_app cannot DELETE even its own tenant rows."""
    tenant, member_id = _seed_tenant(database.container)
    _expect_context_sqlstate(
        database.container,
        "opspilot_app",
        {"app.tenant_id": str(tenant)},
        f"DELETE FROM organisations WHERE id = {_uuid_literal(tenant)};",
        "42501",
    )
    _expect_context_sqlstate(
        database.container,
        "opspilot_app",
        {"app.tenant_id": str(tenant)},
        f"DELETE FROM organisation_members WHERE id = {_uuid_literal(member_id)};",
        "42501",
    )


def test_inventory_migration_is_one_shot(database: DisposableDatabase) -> None:
    sql = (MIGRATIONS_DIR / "0005_inventory_core.sql").read_text(encoding="utf-8")
    result = _run_sql(database.container, sql, check=False)
    assert result.returncode != 0
    assert "0005_inventory_core is already recorded" in result.stderr


def test_oidc_transaction_retention_migration_is_one_shot(
    database: DisposableDatabase,
) -> None:
    sql = (MIGRATIONS_DIR / "0007_oidc_transaction_retention.sql").read_text(encoding="utf-8")
    result = _run_sql(database.container, sql, check=False)
    assert result.returncode != 0
    assert "0007_oidc_transaction_retention is already recorded" in result.stderr


def test_revoke_tenant_delete_migration_is_one_shot(
    database: DisposableDatabase,
) -> None:
    sql = (MIGRATIONS_DIR / "0008_revoke_tenant_runtime_delete.sql").read_text(encoding="utf-8")
    result = _run_sql(database.container, sql, check=False)
    assert result.returncode != 0
    assert "0008_revoke_tenant_runtime_delete is already recorded" in result.stderr


def test_oidc_prune_skip_locked_migration_is_one_shot(
    database: DisposableDatabase,
) -> None:
    sql = (MIGRATIONS_DIR / "0009_oidc_transaction_prune_skip_locked.sql").read_text(
        encoding="utf-8"
    )
    result = _run_sql(database.container, sql, check=False)
    assert result.returncode != 0
    assert "0009_oidc_transaction_prune_skip_locked is already recorded" in result.stderr
