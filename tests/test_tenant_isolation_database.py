"""SEC-001 adversarial integration tests (AT-01..12 + concurrency/pool).

Opt-in: RUN_TENANT_ISOLATION_INTEGRATION=1 and
TENANT_ISOLATION_ADMIN_URL = superuser URL to a *disposable* control-plane
database on a disposable cluster. Provisions real per-tenant databases via
opspilot_api.tenant_provisioning and drops them at teardown. Never point
this at demo/persistent environments.
"""

from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote_plus, urlsplit, urlunsplit

import pytest
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.tenant_provisioning import (
    migrate_tenant_data,
    names_for,
    provision_tenant,
    rotate_tenant_credential,
    set_tenant_status,
    verify_tenant,
)
from opspilot_api.tenant_routing import TenantDatabaseResolver, TenantUnavailableError
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

RUN = os.getenv("RUN_TENANT_ISOLATION_INTEGRATION") == "1"
ADMIN_URL = os.getenv("TENANT_ISOLATION_ADMIN_URL")
pytestmark = pytest.mark.skipif(
    not RUN, reason="set RUN_TENANT_ISOLATION_INTEGRATION=1 (disposable cluster only)"
)


def db_url(user, pw, dbname):
    p = urlsplit(ADMIN_URL)
    return urlunsplit(
        (
            p.scheme,
            f"{quote_plus(user)}:{quote_plus(pw)}@{p.hostname}:{p.port or 5432}",
            f"/{dbname}",
            "",
            "",
        )
    )


@pytest.fixture(scope="module")
def env_ctx():
    if not ADMIN_URL:
        pytest.fail("TENANT_ISOLATION_ADMIN_URL required")
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT", pool_pre_ping=True)
    # Roles + control ledger/0013 (minimal disposable control plane)
    with admin.connect() as c:
        for role, login, pw in [
            ("opspilot_migrator", "LOGIN", "migrator-password-123"),
            ("opspilot_control", "NOLOGIN", None),
            ("opspilot_control_login", "LOGIN", "control-password-123"),
        ]:
            if (
                c.execute(text("SELECT 1 FROM pg_roles WHERE rolname=:r"), {"r": role}).first()
                is None
            ):
                pw_sql = f" PASSWORD '{pw}'" if pw else ""
                c.execute(
                    text(
                        f"CREATE ROLE {role} {login} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS{pw_sql}"  # noqa: E501
                    )
                )
            elif pw:
                c.execute(text(f"ALTER ROLE {role} LOGIN PASSWORD '{pw}'"))
        c.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"  # noqa: E501
        )
        # disposable control DB is owned by bootstrap superuser; migrator needs CREATE
        c.exec_driver_sql("GRANT CREATE ON DATABASE opspilot TO opspilot_migrator")
        c.exec_driver_sql(
            "INSERT INTO schema_migrations(version) VALUES ('0012_oidc_logout_hint') ON CONFLICT DO NOTHING"  # noqa: E501
        )
        if c.execute(text("SELECT to_regclass('control.tenants')")).scalar() is None:
            sql = (
                Path(__file__).resolve().parents[1]
                / "infra/db/migrations/0013_control_plane_tenant_registry.sql"
            ).read_text()
            c.exec_driver_sql(sql.replace("%", "%%"))
    orgs = {"A": uuid.uuid4(), "B": uuid.uuid4()}
    accts = {"A": uuid.uuid4(), "B": uuid.uuid4()}
    passwords = {}
    tenant_admin = {}
    for k, org in orgs.items():
        pw = f"tenant-{k}-password-123456"
        passwords[k] = pw
        provision_tenant(admin_url=ADMIN_URL, organisation_id=org, password=pw, activate=True)
        names = names_for(org)
        tenant_admin[k] = db_url(
            urlsplit(ADMIN_URL).username, urlsplit(ADMIN_URL).password or "", names.db_name
        )
        # seed tenant data as admin (bypass RLS)
        eng = create_engine(tenant_admin[k])
        mid = uuid.uuid4()
        with eng.begin() as c:
            c.execute(
                text("INSERT INTO organisations(id,slug,name,status) VALUES(:id,:s,:n,'active')"),
                {"id": str(org), "s": f"tenant-{k.lower()}", "n": f"Tenant {k}"},
            )
            c.execute(
                text(
                    "INSERT INTO organisation_members(id,organisation_id,identity_subject,email,role,status,account_id) VALUES(:id,:o,:sub,:e,'owner','active',:a)"  # noqa: E501
                ),
                {
                    "id": str(mid),
                    "o": str(org),
                    "sub": f"sub-{k}",
                    "e": f"{k.lower()}@example.test",
                    "a": str(accts[k]),
                },
            )
            c.execute(
                text(
                    "INSERT INTO assets(id,organisation_id,name,asset_type,status) VALUES(:id,:o,:n,'server','active')"  # noqa: E501
                ),
                {"id": str(uuid.uuid4()), "o": str(org), "n": f"asset-{k}"},
            )
            c.execute(
                text(
                    "INSERT INTO audit_events(id,organisation_id,actor_member_id,action,entity_type) VALUES(:id,:o,:m,'asset.created','asset')"  # noqa: E501
                ),
                {"id": str(uuid.uuid4()), "o": str(org), "m": str(mid)},
            )
            c.execute(
                text(
                    "INSERT INTO organisation_onboarding "
                    "  (organisation_id,completed_at,completed_by_member_id) "
                    "VALUES(:o,now(),:m)"
                ),
                {"o": str(org), "m": str(mid)},
            )
        eng.dispose()
        # re-provision (idempotent) to sync membership_index from seeded tenant DB
        provision_tenant(admin_url=ADMIN_URL, organisation_id=org, password=pw, activate=True)
    environ = {names_for(orgs[k]).credential_env_var: passwords[k] for k in orgs}
    p = urlsplit(ADMIN_URL)
    control_factory = sessionmaker(bind=admin, expire_on_commit=False)
    resolver = TenantDatabaseResolver(
        control_factory,
        tenant_db_host=p.hostname or "localhost",
        tenant_db_port=p.port or 5432,
        environ=environ,
    )
    ctx = {
        "orgs": orgs,
        "accts": accts,
        "passwords": passwords,
        "environ": environ,
        "resolver": resolver,
        "admin": admin,
        "tenant_admin": tenant_admin,
    }
    yield ctx
    resolver.dispose_all()
    with admin.connect() as c:
        dbs = [
            r[0]
            for r in c.execute(
                text(
                    "SELECT datname FROM pg_database WHERE datname LIKE 'opspilot\\_tenant\\_%' ESCAPE '\\'"  # noqa: E501
                )
            ).all()
        ]
        for db in dbs:
            c.exec_driver_sql(
                f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='{db}'"
            )
            c.exec_driver_sql(f"DROP DATABASE IF EXISTS {db}")
        roles = [
            r[0]
            for r in c.execute(
                text(
                    "SELECT rolname FROM pg_roles WHERE rolname LIKE 'opspilot\\_t\\_%' ESCAPE '\\'"
                )
            ).all()
        ]
        for role in roles:
            c.exec_driver_sql(f"DROP ROLE IF EXISTS {role}")
        c.execute(text("DELETE FROM control.membership_index"))
        c.execute(text("DELETE FROM control.tenants"))
    admin.dispose()


def _tenant_engine(ctx, k, pw=None, dbkey=None):
    n = names_for(ctx["orgs"][dbkey or k])
    return create_engine(
        db_url(n.db_role, pw or ctx["passwords"][k], n.db_name), pool_pre_ping=True
    )


def test_at06_cross_database_connection_denied(env_ctx):
    eng = _tenant_engine(env_ctx, "A", dbkey="B")
    with pytest.raises(SQLAlchemyError):
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
    eng.dispose()


def test_at04_guc_rewrite_inert(env_ctx):
    eng = _tenant_engine(env_ctx, "A")
    with eng.connect() as c:
        c.execute(
            text("SELECT set_config('app.tenant_id',:t,false)"), {"t": str(env_ctx["orgs"]["B"])}
        )
        c.execute(
            text("SELECT set_config('app.user_id',:u,false)"), {"u": str(env_ctx["accts"]["B"])}
        )
        rows = c.execute(text("SELECT name FROM assets")).scalars().all()
    eng.dispose()
    assert rows == []  # forged GUC=B addresses no rows in A's DB (inert)


def test_at05_set_role_denied(env_ctx):
    eng = _tenant_engine(env_ctx, "A")
    with pytest.raises(SQLAlchemyError):
        with eng.begin() as c:
            c.execute(text(f"SET ROLE {names_for(env_ctx['orgs']['B']).db_role}"))
    eng.dispose()


def test_at03_arbitrary_sql_scoped_and_at12_audit(env_ctx):
    for k in ("A", "B"):
        eng = _tenant_engine(env_ctx, k)
        with eng.connect() as c:
            c.execute(
                text(
                    "SELECT set_config('app.tenant_id',:t,false), set_config('app.user_id',:u,false)"  # noqa: E501
                ),
                {"t": str(env_ctx["orgs"][k]), "u": str(env_ctx["accts"][k])},
            )
            names = c.execute(text("SELECT name FROM assets")).scalars().all()
            audits = c.execute(text("SELECT count(*) FROM audit_events")).scalar()
        eng.dispose()
        assert names == [f"asset-{k}"] and audits == 1


def test_at07_resolver_substitution_and_reuse(env_ctx):
    r = env_ctx["resolver"]
    with pytest.raises(TenantAuthorizationError):
        r.session_factory_for(env_ctx["accts"]["A"], env_ctx["orgs"]["B"])
    for k in ("A", "B", "A"):
        f = r.session_factory_for(env_ctx["accts"][k], env_ctx["orgs"][k])
        with f() as s:
            s.execute(
                text(
                    "SELECT set_config('app.tenant_id',:t,false), set_config('app.user_id',:u,false)"  # noqa: E501
                ),
                {"t": str(env_ctx["orgs"][k]), "u": str(env_ctx["accts"][k])},
            )
            rows = s.execute(text("SELECT name FROM assets")).scalars().all()
        assert rows == [f"asset-{k}"]


def test_at09_revoked_membership_denied(env_ctx):
    org, acct = env_ctx["orgs"]["B"], env_ctx["accts"]["B"]
    eng = create_engine(env_ctx["tenant_admin"]["B"])
    try:
        with eng.begin() as c:
            c.execute(
                text("UPDATE organisation_members SET status='removed' WHERE account_id=:a"),
                {"a": str(acct)},
            )
        env_ctx["resolver"].sync_membership(
            account_id=acct, organisation_id=org, membership_id=None, role="owner", status="removed"
        )
        with pytest.raises(TenantAuthorizationError):
            env_ctx["resolver"].session_factory_for(acct, org)
    finally:
        with eng.begin() as c:
            c.execute(
                text("UPDATE organisation_members SET status='active' WHERE account_id=:a"),
                {"a": str(acct)},
            )
            mid = c.execute(
                text("SELECT id FROM organisation_members WHERE account_id=:a"), {"a": str(acct)}
            ).scalar()
        env_ctx["resolver"].sync_membership(
            account_id=acct, organisation_id=org, membership_id=mid, role="owner", status="active"
        )
        eng.dispose()


def test_at08_suspended_tenant_denied(env_ctx):
    org = env_ctx["orgs"]["A"]
    try:
        set_tenant_status(admin_url=ADMIN_URL, organisation_id=org, status="suspended")
        eng = _tenant_engine(env_ctx, "A")
        with pytest.raises(SQLAlchemyError):
            with eng.connect() as c:
                c.execute(text("SELECT 1"))
        eng.dispose()
        with pytest.raises(TenantUnavailableError):
            env_ctx["resolver"].session_factory_for(env_ctx["accts"]["A"], org)
    finally:
        set_tenant_status(admin_url=ADMIN_URL, organisation_id=org, status="active")


def test_at08_partial_provision_not_routable(env_ctx):
    org = uuid.uuid4()
    n = names_for(org)
    eng = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as c:
            c.execute(
                text(
                    "INSERT INTO control.tenants(organisation_id,db_name,db_role,credential_env_var,status) VALUES(:o,:d,:r,:e,'provisioning')"  # noqa: E501
                ),
                {"o": str(org), "d": n.db_name, "r": n.db_role, "e": n.credential_env_var},
            )
            c.execute(
                text(
                    "INSERT INTO control.membership_index(account_id,organisation_id,role,status) VALUES(:a,:o,'member','active')"  # noqa: E501
                ),
                {"a": str(env_ctx["accts"]["A"]), "o": str(org)},
            )
        with pytest.raises(TenantUnavailableError):
            env_ctx["resolver"].session_factory_for(env_ctx["accts"]["A"], org)
    finally:
        with eng.connect() as c:
            c.execute(
                text("DELETE FROM control.membership_index WHERE organisation_id=:o"),
                {"o": str(org)},
            )
            c.execute(text("DELETE FROM control.tenants WHERE organisation_id=:o"), {"o": str(org)})
        eng.dispose()


def test_at09_provision_retry_idempotent(env_ctx):
    org = env_ctx["orgs"]["A"]
    r1 = provision_tenant(
        admin_url=ADMIN_URL, organisation_id=org, password=env_ctx["passwords"]["A"], activate=True
    )
    r2 = provision_tenant(
        admin_url=ADMIN_URL, organisation_id=org, password=env_ctx["passwords"]["A"], activate=True
    )
    assert r1["db_name"] == r2["db_name"] and r1["db_role"] == r2["db_role"]


def test_at10_db_failure_no_fallback(env_ctx):
    p = urlsplit(ADMIN_URL)
    # Wrong credential for A: connection fails fast and must NOT fall back
    # to any other tenant/shared DB. (A wrong *port* can hang indefinitely
    # on hosts that drop SYN; connect_timeout is set via engine kwargs below
    # by using a bad password against the reachable server instead.)
    bad_env = dict(env_ctx["environ"])
    bad_env[names_for(env_ctx["orgs"]["A"]).credential_env_var] = "wrong-password-does-not-work"
    bad = TenantDatabaseResolver(
        sessionmaker(bind=env_ctx["admin"]),
        tenant_db_host=p.hostname or "localhost",
        tenant_db_port=p.port or 5432,
        environ=bad_env,
    )
    with pytest.raises(TenantUnavailableError):
        bad.session_factory_for(env_ctx["accts"]["A"], env_ctx["orgs"]["A"])
    bad.dispose_all()


def test_at11_rotation(env_ctx):
    org = env_ctx["orgs"]["A"]
    old = env_ctx["passwords"]["A"]
    try:
        r = rotate_tenant_credential(admin_url=ADMIN_URL, organisation_id=org)
        env_ctx["environ"][r["credential_env_var"]] = r["password"]
        env_ctx["passwords"]["A"] = r["password"]
        env_ctx["resolver"].invalidate_tenant(org)
        assert verify_tenant(admin_url=ADMIN_URL, organisation_id=org, password=r["password"])
        eng = _tenant_engine(env_ctx, "A", pw=old)
        with pytest.raises(SQLAlchemyError):
            with eng.connect() as c:
                c.execute(text("SELECT 1"))
        eng.dispose()
        # other tenant unaffected
        f = env_ctx["resolver"].session_factory_for(env_ctx["accts"]["B"], env_ctx["orgs"]["B"])
        with f() as s:
            s.execute(
                text("SELECT set_config('app.tenant_id',:t,false)"),
                {"t": str(env_ctx["orgs"]["B"])},
            )
            assert s.execute(text("SELECT count(*) FROM assets")).scalar() == 1
    finally:
        pass  # rotated password retained in ctx for teardown/other tests ordering-safe enough (A first alphabetically not guaranteed)  # noqa: E501


def test_migration_copy_and_reconcile(env_ctx):
    # Synthetic: copy org A data from tenant A DB into a fresh tenant C DB.
    org_c = uuid.uuid4()
    provision_tenant(
        admin_url=ADMIN_URL,
        organisation_id=org_c,
        password="tenant-c-password-123456",
        activate=False,
    )
    n = names_for(org_c)
    tenant_c_admin = db_url(
        urlsplit(ADMIN_URL).username, urlsplit(ADMIN_URL).password or "", n.db_name
    )
    admin = env_ctx["admin"]
    try:
        report = migrate_tenant_data(
            source_url=env_ctx["tenant_admin"]["A"],
            tenant_admin_url=tenant_c_admin,
            organisation_id=env_ctx["orgs"]["A"],
        )
        assert report["status"] == "reconciled" and report["tables"]["assets"] == {
            "source": 1,
            "tenant": 1,
        }
        assert report["tables"]["organisation_onboarding"] == {
            "source": 1,
            "tenant": 1,
        }
        # retry-safe
        report2 = migrate_tenant_data(
            source_url=env_ctx["tenant_admin"]["A"],
            tenant_admin_url=tenant_c_admin,
            organisation_id=env_ctx["orgs"]["A"],
        )
        assert report2["tables"]["audit_events"]["tenant"] == 1
    finally:
        with admin.connect() as c:
            c.exec_driver_sql(
                f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='{n.db_name}'"  # noqa: E501
            )
            c.exec_driver_sql(f"DELETE FROM control.tenants WHERE organisation_id='{org_c}'")
            c.exec_driver_sql(f"DROP DATABASE IF EXISTS {n.db_name}")
            c.exec_driver_sql(f"DROP ROLE IF EXISTS {n.db_role}")


def test_concurrent_tenants_and_pool_exhaustion(env_ctx):
    r = env_ctx["resolver"]

    def work(k):
        f = r.session_factory_for(env_ctx["accts"][k], env_ctx["orgs"][k])
        with f() as s:
            s.execute(
                text("SELECT set_config('app.tenant_id',:t,false)"), {"t": str(env_ctx["orgs"][k])}
            )
            return s.execute(text("SELECT name FROM assets")).scalars().all()

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(work, ["A", "B"] * 8))
    assert all(res == [f"asset-{'A' if i % 2 == 0 else 'B'}"] for i, res in enumerate(results))
    # pool exhaustion: tiny pool, hold the one connection
    from sqlalchemy.pool import QueuePool

    eng = create_engine(
        db_url(
            names_for(env_ctx["orgs"]["A"]).db_role,
            env_ctx["passwords"]["A"],
            names_for(env_ctx["orgs"]["A"]).db_name,
        ),
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
        pool_timeout=1,
    )
    with eng.connect():
        with pytest.raises(SQLAlchemyError):
            with eng.connect() as c2:
                c2.execute(text("SELECT 1"))
    eng.dispose()
