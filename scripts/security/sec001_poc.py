"""SEC-001 adversarial proof of concept (isolated, synthetic data only).

Demonstrates, against a *disposable* PostgreSQL instance (never the demo
database):

1. BASELINE (current design): an `opspilot_app`-equivalent login can forge
   the transaction-local `app.tenant_id` GUC and read another tenant's rows.
2. TARGET (recommended design, ADR-008): per-tenant databases + per-tenant
   login roles. Tenant identity is derived from the authenticated database
   connection itself, not from any caller-settable value:
   - cross-database connection is denied at connect time;
   - SET ROLE to another tenant's role is denied;
   - setting `app.tenant_id` to another tenant changes nothing;
   - connection reuse cannot switch database (a new connection to another
     tenant database is required, and that is denied);
   - suspending a tenant (NOLOGIN / CONNECT revoked) denies new connections.

Run against a throwaway container, e.g.:
  docker run --rm -d --name opspilot-sec001-poc \
    -e POSTGRES_USER=poc_admin -e POSTGRES_PASSWORD=poc-synthetic-only \
    -p 127.0.0.1:55471:5432 postgres:16-alpine
  python scripts/security/sec001_poc.py
  docker rm -f opspilot-sec001-poc
"""

import uuid

import psycopg
from psycopg import sql

HOST = "127.0.0.1"
PORT = 55471
ADMIN = "poc_admin"
ADMIN_PW = "poc-synthetic-only"

TENANT_A = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
TENANT_B = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002")

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str) -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}  ::  {detail}")


def conn(user: str, password: str, dbname: str) -> psycopg.Connection:
    return psycopg.connect(
        host=HOST, port=PORT, user=user, password=password,
        dbname=dbname, connect_timeout=5,
    )


def admin_conn(dbname: str = "postgres") -> psycopg.Connection:
    return conn(ADMIN, ADMIN_PW, dbname)


def setup() -> None:
    with admin_conn() as c, c.cursor() as cur:
        c.autocommit = True
        for role, pw in [
            ("poc_app", "poc-app-synthetic"),
            ("poc_tenant_a", "poc-a-synthetic"),
            ("poc_tenant_b", "poc-b-synthetic"),
        ]:
            cur.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(role), sql.Literal(pw))
            )
        for db in ("poc_shared", "poc_a", "poc_b"):
            cur.execute(f"CREATE DATABASE {db} OWNER {ADMIN}")
            cur.execute(f"REVOKE CONNECT ON DATABASE {db} FROM PUBLIC")
        cur.execute("GRANT CONNECT ON DATABASE poc_shared TO poc_app")
        cur.execute("GRANT CONNECT ON DATABASE poc_a TO poc_tenant_a")
        cur.execute("GRANT CONNECT ON DATABASE poc_b TO poc_tenant_b")

    # Baseline shared-schema table with the current GUC-keyed RLS pattern.
    with admin_conn("poc_shared") as c, c.cursor() as cur:
        c.autocommit = True
        cur.execute(
            "CREATE TABLE poc_assets (tenant_id uuid NOT NULL, name text NOT NULL)"
        )
        cur.execute("ALTER TABLE poc_assets ENABLE ROW LEVEL SECURITY")
        cur.execute("ALTER TABLE poc_assets FORCE ROW LEVEL SECURITY")
        cur.execute(
            "CREATE POLICY tenant_isolation ON poc_assets "
            "USING (tenant_id = nullif(current_setting('app.tenant_id', true), "
            "'')::uuid) WITH CHECK "
            "(tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)"
        )
        cur.execute("GRANT SELECT, INSERT ON poc_assets TO poc_app")
        cur.execute(
            "INSERT INTO poc_assets VALUES (%s, 'A-asset'), (%s, 'B-asset')",
            (str(TENANT_A), str(TENANT_B)),
        )

    # Target per-tenant databases: no tenant column needed for isolation;
    # the database boundary itself is the isolation. No RLS reliance.
    for db, role, asset in (
        ("poc_a", "poc_tenant_a", "A-asset"),
        ("poc_b", "poc_tenant_b", "B-asset"),
    ):
        with admin_conn(db) as c, c.cursor() as cur:
            c.autocommit = True
            cur.execute("CREATE TABLE poc_assets (name text NOT NULL)")
            cur.execute("INSERT INTO poc_assets VALUES (%s)", (asset,))
            cur.execute(f"GRANT SELECT, INSERT ON poc_assets TO {role}")
            cur.execute("REVOKE ALL ON poc_assets FROM PUBLIC")


def rows(cur: psycopg.Cursor, sql: str, params=()) -> list:
    cur.execute(sql, params)
    return [r[0] for r in cur.fetchall()]


def baseline() -> None:
    print("== BASELINE: shared schema, GUC-keyed RLS (current design) ==")
    with conn("poc_app", "poc-app-synthetic", "poc_shared") as c, c.cursor() as cur:
        cur.execute("SELECT set_config('app.tenant_id', %s, false)", (str(TENANT_A),))
        seen_a = rows(cur, "SELECT name FROM poc_assets ORDER BY name")
        check("baseline: tenant A context sees only A", seen_a == ["A-asset"], str(seen_a))
        # No authentication involved: the same login simply rewrites the GUC.
        cur.execute("SELECT set_config('app.tenant_id', %s, false)", (str(TENANT_B),))
        seen_b = rows(cur, "SELECT name FROM poc_assets ORDER BY name")
        check(
            "baseline VULNERABILITY: caller-set GUC switches tenant",
            seen_b == ["B-asset"],
            f"same poc_app login now reads tenant B rows: {seen_b}",
        )


def target() -> None:
    print("== TARGET: per-tenant databases + per-tenant login roles ==")
    with conn("poc_tenant_a", "poc-a-synthetic", "poc_a") as c, c.cursor() as cur:
        seen = rows(cur, "SELECT name FROM poc_assets ORDER BY name")
        check("target: tenant A connection sees only A data", seen == ["A-asset"], str(seen))
        cur.execute("SELECT current_database(), session_user, current_user")
        db, suser, cuser = cur.fetchone()
        check(
            "target: tenant identity derives from connection (db + login role)",
            (db, suser, cuser) == ("poc_a", "poc_tenant_a", "poc_tenant_a"),
            f"database={db} session_user={suser} current_user={cuser}",
        )
        # GUC forgery is now inert: there is no cross-tenant data reachable.
        cur.execute("SELECT set_config('app.tenant_id', %s, false)", (str(TENANT_B),))
        seen2 = rows(cur, "SELECT name FROM poc_assets ORDER BY name")
        check(
            "target: setting app.tenant_id to tenant B changes nothing",
            seen2 == ["A-asset"],
            str(seen2),
        )
        # Role switching denied: tenant_a is not a member of tenant_b role.
        try:
            cur.execute("SET ROLE poc_tenant_b")
            check(
                "target: SET ROLE to other tenant denied",
                False,
                "SET ROLE unexpectedly succeeded",
            )
            cur.execute("RESET ROLE")
        except psycopg.Error as exc:
            c.rollback()
            check(
                "target: SET ROLE to other tenant denied",
                "permission denied" in str(exc).lower() or "must be member" in str(exc).lower(),
                str(exc).strip().splitlines()[0],
            )
    # Cross-database connection denied at connect time.
    try:
        with conn("poc_tenant_a", "poc-a-synthetic", "poc_b"):
            check(
                "target: tenant A login cannot connect to tenant B database",
                False,
                "connected unexpectedly",
            )
    except psycopg.Error as exc:
        check(
            "target: tenant A login cannot connect to tenant B database",
            "permission denied" in str(exc).lower(),
            str(exc).strip().splitlines()[0],
        )
    # Pool/connection reuse cannot leak: reusing tenant A's physical
    # connection still targets poc_a; reaching poc_b needs a new denied login.
    with conn("poc_tenant_a", "poc-a-synthetic", "poc_a") as c3, c3.cursor() as cur:
        before = rows(cur, "SELECT name FROM poc_assets ORDER BY name")
        cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(TENANT_B),))
        c3.commit()  # transaction-local settings clear at commit
        after = rows(cur, "SELECT name FROM poc_assets ORDER BY name")
        check(
            "target: connection reuse across transactions cannot leak context",
            before == after == ["A-asset"],
            f"before={before} after={after}",
        )
    # Suspension: NOLOGIN denies new connections immediately.
    with admin_conn() as c, c.cursor() as cur:
        c.autocommit = True
        cur.execute("ALTER ROLE poc_tenant_b NOLOGIN")
    try:
        with conn("poc_tenant_b", "poc-b-synthetic", "poc_b"):
            check(
                "target: suspended tenant (NOLOGIN) cannot connect",
                False,
                "connected unexpectedly",
            )
    except psycopg.Error as exc:
        check(
            "target: suspended tenant (NOLOGIN) cannot connect",
            "nonsuperuser" in str(exc).lower()
            or "denied" in str(exc).lower()
            or "not permitted" in str(exc).lower(),
            str(exc).strip().splitlines()[0],
        )
    with admin_conn() as c, c.cursor() as cur:
        c.autocommit = True
        cur.execute("ALTER ROLE poc_tenant_b LOGIN")


def main() -> None:
    setup()
    baseline()
    target()
    failed = [r for r in results if not r[1]]
    print(f"SUMMARY: {len(results) - len(failed)}/{len(results)} checks passed")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
