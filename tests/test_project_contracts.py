"""Project-level checks for tenant migration and local Compose contracts.

These checks intentionally inspect checked-in configuration only. They do not
claim that PostgreSQL enforces the policies at runtime; that needs integration
coverage against a disposable database.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "infra/db/migrations/0001_organisation_members.sql"
COMPOSE = ROOT / "compose.yaml"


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
        assert len(
            re.findall(rf"\b{tenant_column}\s*=\s*{tenant_context}", policy, re.I)
        ) == 2


def test_audit_actor_relationship_cannot_cross_organisation_boundary() -> None:
    members = _table_block(MIGRATION.read_text(encoding="utf-8"), "organisation_members")
    audit = _table_block(MIGRATION.read_text(encoding="utf-8"), "audit_events")
    assert re.search(
        r"UNIQUE\s*\(\s*organisation_id\s*,\s*id\s*\)", members, re.I
    )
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


def test_compose_database_has_readiness_healthcheck() -> None:
    compose = COMPOSE.read_text(encoding="utf-8")
    assert re.search(r"healthcheck:\s*\n\s+test:\s*\[\s*\"CMD-SHELL\"", compose)
    assert "pg_isready" in compose
    assert re.search(r"\bretries:\s*[1-9]\d*", compose)
