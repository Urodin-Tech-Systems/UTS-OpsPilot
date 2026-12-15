"""Project-level checks for tenant migration and local Compose contracts.

These checks intentionally inspect checked-in configuration only. They do not
claim that PostgreSQL enforces the policies at runtime; that needs integration
coverage against a disposable database.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "infra/db/migrations/0001_organisation_members.sql"
IDENTITY_MIGRATION = ROOT / "infra/db/migrations/0003_identity_session_foundation.sql"
OIDC_TRANSACTION_MIGRATION = ROOT / "infra/db/migrations/0004_oidc_transaction_store.sql"
OIDC_BROWSER_BINDING_MIGRATION = ROOT / "infra/db/migrations/0006_oidc_browser_binding.sql"
OIDC_RETENTION_MIGRATION = ROOT / "infra/db/migrations/0007_oidc_transaction_retention.sql"
TENANT_DELETE_REVOKE_MIGRATION = (
    ROOT / "infra/db/migrations/0008_revoke_tenant_runtime_delete.sql"
)
OIDC_PRUNE_SKIP_LOCKED_MIGRATION = (
    ROOT / "infra/db/migrations/0009_oidc_transaction_prune_skip_locked.sql"
)
PROVISION = ROOT / "infra/db/provision/10_provision_roles.sql"
COMPOSE = ROOT / "compose.yaml"
WEB_PROXY = ROOT / "apps/web/src/app/api/v1/[...path]/route.ts"
NGINX_TEMPLATE = ROOT / "infra/nginx/templates/opspilot.conf.template"
NGINX_CONFIG = ROOT / "infra/nginx/nginx.conf"
NGINX_DOCKERFILE = ROOT / "infra/nginx/Dockerfile"
MIGRATION_RUNNER = ROOT / "scripts/db/apply-migrations.sh"
RESTORE_DRILL = ROOT / "scripts/db/verify-backup-restore.sh"
E2E_RUNNER = ROOT / "scripts/e2e/run-e2e.ps1"
CI_WORKFLOW = ROOT / ".github/workflows/ci.yml"


def _table_block(sql: str, table: str) -> str:
    match = re.search(
        rf"CREATE TABLE\s+{re.escape(table)}\s*\((.*?)\n\);",
        sql,
        flags=re.IGNORECASE | re.DOTALL,
    )
    assert match, f"migration does not create {table}"
    return match.group(1)


def test_tenant_owned_tables_enable_and_force_row_level_security() -> None:
    sql = MIGRATION.read_text(encoding="utf-8")
    for table in ("organisations", "organisation_members", "audit_events"):
        assert re.search(rf"ALTER TABLE\s+{table}\s+ENABLE ROW LEVEL SECURITY", sql, re.I)
        assert re.search(rf"ALTER TABLE\s+{table}\s+FORCE ROW LEVEL SECURITY", sql, re.I)


def test_tenant_policies_restrict_reads_and_writes_to_transaction_context() -> None:
    sql = MIGRATION.read_text(encoding="utf-8")
    tenant_context = r"nullif\(current_setting\('app\.tenant_id',\s*true\),\s*''\)::uuid"
    expected = {
        "organisations": "id",
        "organisation_members": "organisation_id",
        "audit_events": "organisation_id",
    }
    for table, tenant_column in expected.items():
        match = re.search(
            rf"CREATE POLICY\s+\w+\s+ON\s+{table}\b(.*?);",
            sql,
            flags=re.IGNORECASE | re.DOTALL,
        )
        assert match, f"{table} must have a policy with USING and WITH CHECK"
        policy = match.group(1)
        assert re.search(r"\bUSING\s*\(", policy, re.I)
        assert re.search(r"\bWITH CHECK\s*\(", policy, re.I)
        assert len(re.findall(rf"\b{tenant_column}\s*=\s*{tenant_context}", policy, re.I)) == 2


def test_audit_actor_relationship_cannot_cross_organisation_boundary() -> None:
    members = _table_block(MIGRATION.read_text(encoding="utf-8"), "organisation_members")
    audit = _table_block(MIGRATION.read_text(encoding="utf-8"), "audit_events")
    assert re.search(r"UNIQUE\s*\(\s*organisation_id\s*,\s*id\s*\)", members, re.I)
    assert re.search(
        r"FOREIGN KEY\s*\(\s*organisation_id\s*,\s*actor_member_id\s*\)\s*"
        r"REFERENCES\s+organisation_members\s*\(\s*organisation_id\s*,\s*id\s*\)",
        audit,
        re.I,
    )


def test_compose_database_is_loopback_bound_and_migration_mount_is_read_only() -> None:
    compose = COMPOSE.read_text(encoding="utf-8")
    assert re.search(r'"127\.0\.0\.1:\$\{POSTGRES_PORT:-5432\}:5432"', compose)
    assert re.search(r"\./infra/db/migrations:/migrations:ro", compose)
    assert re.search(r"\./infra/db/provision:/provision:ro", compose)
    assert re.search(r"\./infra/db/init:/docker-entrypoint-initdb\.d:ro", compose)


def test_fresh_volume_wrapper_delegates_to_idempotent_provisioning() -> None:
    wrapper = (ROOT / "infra/db/init/10_create_runtime_role.sql").read_text(encoding="utf-8")
    assert "\\i /provision/10_provision_roles.sql" in wrapper


def test_identity_migration_refuses_unapproved_or_partial_state() -> None:
    sql = IDENTITY_MIGRATION.read_text(encoding="utf-8")
    assert "0003_identity_control_plane" in sql
    assert "0001 and 0002 must be applied before 0003" in sql
    assert "Schema auth already exists" in sql


def test_identity_migration_does_not_create_cluster_roles() -> None:
    sql = IDENTITY_MIGRATION.read_text(encoding="utf-8")
    assert not re.search(r"\bCREATE\s+ROLE\b", sql, re.I)
    assert not re.search(r"\bALTER\s+ROLE\b", sql, re.I)
    assert "infra/db/provision/10_provision_roles.sql" in sql


def test_provisioning_script_creates_separated_nologin_owners() -> None:
    sql = PROVISION.read_text(encoding="utf-8")
    for role in (
        "opspilot_app",
        "opspilot_auth",
        "opspilot_auth_login",
        "opspilot_identity_resolver_owner",
        "opspilot_session_fn_owner",
        "opspilot_audit_fn_owner",
        "opspilot_migrator",
    ):
        assert role in sql
    assert re.search(r"opspilot_auth_login[^;]*INHERIT", sql, re.I)
    assert re.search(r"opspilot_identity_resolver_owner[^;]*NOLOGIN[^;]*NOINHERIT", sql, re.I)
    assert re.search(r"GRANT opspilot_auth TO opspilot_auth_login", sql, re.I)


def test_identity_resolver_avoids_limit_one() -> None:
    sql = IDENTITY_MIGRATION.read_text(encoding="utf-8")
    match = re.search(
        r"CREATE FUNCTION auth\.resolve_verified_identity.*?\$resolve\$;",
        sql,
        flags=re.IGNORECASE | re.DOTALL,
    )
    assert match, "identity resolver function is missing"
    resolver = match.group(0)
    assert not re.search(r"\bLIMIT\s+1\b", resolver, re.I)
    assert re.search(r"HAVING\s+count\(\*\)\s*=\s*1", resolver, re.I)
    assert re.search(r"a\.status\s*=\s*'active'", resolver, re.I)


def test_identity_sessions_store_digests_and_derive_expiry_in_database() -> None:
    sql = IDENTITY_MIGRATION.read_text(encoding="utf-8")
    assert re.search(r"session_digest\s+bytea\s+NOT NULL", sql, re.I)
    assert re.search(r"octet_length\(session_digest\)\s*=\s*32", sql, re.I)
    assert re.search(r"v_idle_expires_at\s*:=\s*now\(\)\s*\+\s*interval\s*'30 minutes'", sql, re.I)
    assert re.search(
        r"v_absolute_expires_at\s*:=\s*now\(\)\s*\+\s*interval\s*'12 hours'",
        sql,
        re.I,
    )
    assert not re.search(r"\b(session_token|raw_token|token_hash)\b", sql, re.I)


def test_identity_tables_enable_and_force_row_level_security() -> None:
    sql = IDENTITY_MIGRATION.read_text(encoding="utf-8")
    for table in (
        "auth.accounts",
        "auth.external_identities",
        "auth.web_sessions",
        "auth.global_audit_events",
    ):
        assert re.search(
            rf"ALTER TABLE\s+{re.escape(table)}\s+ENABLE ROW LEVEL SECURITY",
            sql,
            re.I,
        )
        assert re.search(
            rf"ALTER TABLE\s+{re.escape(table)}\s+FORCE ROW LEVEL SECURITY",
            sql,
            re.I,
        )


def test_tenant_runtime_cannot_link_accounts_and_self_read_is_not_write() -> None:
    sql = IDENTITY_MIGRATION.read_text(encoding="utf-8")
    assert re.search(r"REVOKE INSERT, UPDATE ON organisation_members FROM opspilot_app", sql, re.I)
    assert re.search(
        r"GRANT INSERT\s*\([^)]*\)\s*ON organisation_members TO opspilot_app",
        sql,
        re.I,
    )
    assert not re.search(
        r"GRANT INSERT\s*\([^)]*account_id[^)]*\)\s*ON organisation_members",
        sql,
        re.I,
    )
    assert re.search(
        r"account_id\s*=\s*nullif\(current_setting\('app\.user_id',\s*true\),\s*''\)::uuid",
        sql,
        re.I,
    )
    for command in ("select", "insert", "update", "delete"):
        assert re.search(
            rf"CREATE POLICY organisation_members_{command} ON organisation_members"
            rf"\s+FOR {command.upper()}",
            sql,
            re.I,
        )


def test_compose_database_has_readiness_healthcheck() -> None:
    compose = COMPOSE.read_text(encoding="utf-8")
    assert re.search(r"healthcheck:\s*\n\s+test:\s*\[\s*\"CMD-SHELL\"", compose)
    assert "pg_isready" in compose
    assert re.search(r"\bretries:\s*[1-9]\d*", compose)


def test_oidc_transaction_migration_is_single_use_and_least_privilege() -> None:
    sql = OIDC_TRANSACTION_MIGRATION.read_text(encoding="utf-8")
    assert re.search(r"CREATE TABLE\s+auth\.oidc_transactions", sql, re.I)
    assert re.search(r"state_digest\s+bytea\s+NOT NULL", sql, re.I)
    assert re.search(r"code_verifier_ciphertext\s+bytea\s+NOT NULL", sql, re.I)
    assert re.search(r"octet_length\(state_digest\)\s*=\s*32", sql, re.I)
    assert re.search(r"consumed_at\s+timestamptz", sql, re.I)
    assert re.search(r"t\.consumed_at\s+IS\s+NULL", sql, re.I)
    assert re.search(r"t\.expires_at\s*>\s*now\(\)", sql, re.I)
    assert re.search(
        r"ALTER TABLE\s+auth\.oidc_transactions\s+ENABLE ROW LEVEL SECURITY",
        sql,
        re.I,
    )
    assert re.search(
        r"ALTER TABLE\s+auth\.oidc_transactions\s+FORCE ROW LEVEL SECURITY",
        sql,
        re.I,
    )
    assert not re.search(r"\bCREATE\s+ROLE\b", sql, re.I)
    assert not re.search(r"\bALTER\s+ROLE\b", sql, re.I)
    assert re.search(
        r"GRANT EXECUTE ON FUNCTION auth\.create_oidc_transaction\([^)]*\)\s+TO opspilot_auth",
        sql,
        re.I,
    )
    assert re.search(
        r"GRANT EXECUTE ON FUNCTION auth\.consume_oidc_transaction\([^)]*\)\s+TO opspilot_auth",
        sql,
        re.I,
    )
    assert not re.search(r"GRANT[^;]*ON\s+auth\.oidc_transactions\s+TO\s+opspilot_app", sql, re.I)


def test_oidc_browser_binding_migration_binds_consumption_to_a_digest() -> None:
    sql = OIDC_BROWSER_BINDING_MIGRATION.read_text(encoding="utf-8")
    assert re.search(r"ADD COLUMN\s+binding_digest\s+bytea", sql, re.I)
    assert re.search(r"binding_digest\s+SET NOT NULL", sql, re.I)
    assert re.search(r"octet_length\(binding_digest\)\s*=\s*32", sql, re.I)
    assert re.search(r"t\.binding_digest\s*=\s*p_binding_digest", sql, re.I)
    assert re.search(
        r"GRANT EXECUTE ON FUNCTION auth\.create_oidc_transaction\([^)]*\)\s+TO opspilot_auth",
        sql,
        re.I,
    )
    assert re.search(
        r"GRANT EXECUTE ON FUNCTION auth\.consume_oidc_transaction\([^)]*\)\s+TO opspilot_auth",
        sql,
        re.I,
    )
    assert not re.search(r"GRANT[^;]*ON\s+auth\.oidc_transactions\s+TO\s+opspilot_app", sql, re.I)
    assert not re.search(r"\bCREATE\s+ROLE\b", sql, re.I)


def test_web_proxy_allows_profile_and_trusted_oidc_redirects() -> None:
    proxy = WEB_PROXY.read_text(encoding="utf-8")
    for route in (
        "auth/oidc/start",
        "auth/oidc/callback",
        "auth/session",
        "auth/logout",
        "me",
        "me/organisations",
    ):
        assert f'"{route}"' in proxy
    assert 'route !== "auth/oidc/start"' in proxy
    assert "OPSPILOT_OIDC_ISSUER" in proxy
    # SEC-OC-04: when no issuer origin is configured the start redirect
    # must fail closed (null -> 502), never accept any HTTPS target.
    assert "configuredIssuerOrigin === null" in proxy
    assert 'redirect.protocol === "https:"' not in proxy


def test_oidc_transaction_retention_is_bounded_and_least_privilege() -> None:
    sql = OIDC_RETENTION_MIGRATION.read_text(encoding="utf-8")
    assert re.search(r"CREATE INDEX\s+oidc_transactions_expires_at", sql, re.I)
    assert re.search(r"ORDER BY\s+candidate\.expires_at\s+LIMIT 100", sql, re.I)
    assert re.search(
        r"CREATE POLICY\s+oidc_transactions_session_owner_delete[^;]*"
        r"FOR DELETE TO opspilot_session_fn_owner USING \(expires_at < now\(\)\)",
        sql,
        re.I | re.S,
    )
    assert re.search(
        r"GRANT DELETE ON auth\.oidc_transactions TO opspilot_session_fn_owner", sql, re.I
    )
    assert not re.search(r"GRANT[^;]*ON\s+auth\.oidc_transactions\s+TO\s+opspilot_app", sql, re.I)
    assert not re.search(r"\bCREATE\s+ROLE\b", sql, re.I)
    assert not re.search(r"\bALTER\s+ROLE\b", sql, re.I)


def test_tenant_runtime_delete_is_revoked_and_provisioning_denies_public_connect() -> None:
    # DB-CL-04: 0008 revokes the 0002 DELETE grant on both tenant tables.
    sql = TENANT_DELETE_REVOKE_MIGRATION.read_text(encoding="utf-8")
    assert re.search(
        r"REVOKE DELETE ON organisations, organisation_members FROM opspilot_app",
        sql,
        re.I,
    )
    assert "0007_oidc_transaction_retention must be applied before 0008" in sql
    assert "0008_revoke_tenant_runtime_delete is already recorded" in sql
    assert not re.search(r"\bCREATE\s+ROLE\b", sql, re.I)
    assert not re.search(r"\bDROP\s+POLICY\b", sql, re.I)

    # DB-CL-09: provisioning removes the default PUBLIC CONNECT grant before
    # issuing the explicit runtime-role CONNECT grants.
    provision = (ROOT / "infra/db/provision/10_provision_roles.sql").read_text(
        encoding="utf-8"
    )
    revoke_at = provision.index("REVOKE CONNECT ON DATABASE")
    grant_at = provision.index("GRANT CONNECT ON DATABASE")
    assert "FROM PUBLIC" in provision[revoke_at:grant_at]
    assert revoke_at < grant_at


def test_oidc_retention_prune_skips_locked_rows() -> None:
    # DB-CL-08: 0009 elects prune candidates FOR UPDATE SKIP LOCKED so a
    # concurrent login creation never blocks on another transaction's locks.
    sql = OIDC_PRUNE_SKIP_LOCKED_MIGRATION.read_text(encoding="utf-8")
    assert re.search(
        r"LIMIT\s+100\s+FOR\s+UPDATE\s+SKIP\s+LOCKED",
        sql,
        re.I | re.S,
    )
    assert "0008_revoke_tenant_runtime_delete must be applied before 0009" in sql
    assert "0009_oidc_transaction_prune_skip_locked is already recorded" in sql
    assert "SET search_path = pg_catalog, auth" in sql
    assert not re.search(r"\bCREATE\s+ROLE\b", sql, re.I)
    assert not re.search(
        r"\bGRANT\s+(DELETE|UPDATE|INSERT|SELECT)\b[^;]*ON\s+auth\.oidc_transactions",
        sql,
        re.I,
    )


def test_migrations_are_contiguous_and_the_runner_discovers_them() -> None:
    versions = sorted(path.stem for path in (ROOT / "infra/db/migrations").glob("*.sql"))
    numbers = [version.split("_", 1)[0] for version in versions]
    assert numbers == [f"{number:04d}" for number in range(1, len(versions) + 1)]

    runner = MIGRATION_RUNNER.read_text(encoding="utf-8")
    assert "MIGRATIONS_DIR" in runner
    assert "--check" in runner
    assert "schema_migrations" in runner
    assert "no matching migration file exists" in runner
    # DB-CL-12: the version interpolated into SQL is shape-validated first.
    assert "[0-9][0-9][0-9][0-9]_[a-z0-9_]*" in runner
    assert "does not match the expected version pattern" in runner

    workflow = CI_WORKFLOW.read_text(encoding="utf-8")
    assert "scripts/db/apply-migrations.sh" in workflow
    assert "for migration in" not in workflow
    # DB-CL-10: a retry-masked (flaky) browser result must fail the job.
    assert "Assert browser E2E was not flaky" in workflow
    assert "stats.flaky" in workflow
    # Run 48845344839: the Nginx job disables the runner's unrelated
    # Microsoft apt source (HTTP 403 broke apt-get update) before the
    # mandatory Playwright install; the install itself stays mandatory.
    assert "packages.microsoft.com" in workflow
    assert "playwright install failed after 3 attempts" in workflow

    e2e_runner = E2E_RUNNER.read_text(encoding="utf-8")
    assert "/scripts/db/apply-migrations.sh" in e2e_runner
    assert "for migration in" not in e2e_runner
    assert "0001_organisation_members.sql" not in e2e_runner


def test_backup_restore_drill_is_scoped_and_verifies_the_restore() -> None:
    script = RESTORE_DRILL.read_text(encoding="utf-8")
    assert "opspilot_restore_drill" in script
    assert "refusing unsafe scratch database name" in script
    assert "--exit-on-error" in script
    assert "schema_migrations" in script
    assert "relforcerowsecurity" in script
    assert "PGDATABASE" in script
    # A newer client major writes settings the pinned server rejects, so the
    # drill must refuse a mismatched dump/restore client instead of failing
    # with an opaque restore error.
    assert "server_version_num" in script
    assert "must both match server major" in script

    workflow = CI_WORKFLOW.read_text(encoding="utf-8")
    assert "scripts/db/verify-backup-restore.sh" in workflow
    assert "postgres:16-alpine" in workflow
    assert "postgresql-client" not in workflow
    assert workflow.count("for attempt in 1 2 3; do") == 2
    # Provisioning reads APP_DB_PASSWORD/AUTH_DB_PASSWORD/POSTGRES_DB via
    # psql \getenv, so both containerized provisioning steps must pass them
    # into the client container; forwarding only PG* makes provisioning
    # raise (psql exit code 3) inside the container.
    assert workflow.count("--env APP_DB_PASSWORD") == 2
    assert workflow.count("--env AUTH_DB_PASSWORD") == 2
    assert workflow.count("--env POSTGRES_DB") == 2


def test_nginx_limits_oidc_start_separately_and_marks_request_ids() -> None:
    template = NGINX_TEMPLATE.read_text(encoding="utf-8")
    assert re.search(
        r"limit_req_zone\s+\$binary_remote_addr\s+zone=opspilot_oidc_start:[^;]+"
        r"rate=\$\{OIDC_START_RATE\}",
        template,
    )
    assert re.search(
        r"location = /api/v1/auth/oidc/start\s*\{[^}]*"
        r"limit_req zone=opspilot_oidc_start burst=\$\{OIDC_START_BURST\} nodelay"
        r"[^}]*limit_req_status 429",
        template,
        re.S,
    )
    assert "proxy_set_header X-Request-ID      $request_id;" in template

    dockerfile = NGINX_DOCKERFILE.read_text(encoding="utf-8")
    assert "OIDC_START_RATE=2r/m" in dockerfile
    assert "OIDC_START_BURST=20" in dockerfile


def test_nginx_access_log_excludes_query_strings_and_correlates_requests() -> None:
    config = NGINX_CONFIG.read_text(encoding="utf-8")
    assert '"$request"' not in config
    assert '"$request_method $uri $server_protocol"' in config
    assert "request_id=$request_id" in config
    assert "$http_referer" not in config

    script = (ROOT / "scripts/ci/run-nginx-e2e.sh").read_text(encoding="utf-8")
    assert "opspilot-log-probe-sentinel" in script
    assert "log-probe.headers" in script
    assert "log_request_id" in script
    assert '"path": "/api/v1/auth/session"' in script


def test_ci_runs_dependency_audit_and_release_branch_pushes() -> None:
    workflow = CI_WORKFLOW.read_text(encoding="utf-8")
    assert 'release/**' in workflow
    assert "npm audit --audit-level=low" in workflow
    assert "npm audit --omit=dev --audit-level=low" in workflow
    assert "pip-audit==2.10.1" in workflow
    assert "--no-emit-project" in workflow
    assert "rhysd/actionlint:1.7.12" in workflow
    assert "git diff --check" in workflow
    assert "fetch-depth: 0" in workflow
