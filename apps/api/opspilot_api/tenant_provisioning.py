"""Idempotent per-tenant database provisioning/migration (SEC-001/ADR-010).

Operator tooling only: connects as a cluster administrator, creates the
tenant LOGIN role and database, applies infra/db/tenant/tenant_schema.sql,
registers the tenant in control.tenants, syncs control.membership_index,
and activates only after verification. Passwords are generated with
``secrets``, returned to the caller for a protected secrets file, and are
never logged or stored in the database. Retries are safe: existing role/
database/registry/schema are reused, never recreated inconsistently.
"""

from __future__ import annotations

import secrets as _secrets
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus, urlsplit, urlunsplit
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

REPO_ROOT = Path(__file__).resolve().parents[3]
TENANT_SCHEMA_PATH = REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema.sql"
LEDGER_VERSION = "tenant_schema_0001"
TENANT_SCHEMA_0002_PATH = REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0002_services.sql"
LEDGER_VERSION_0002 = "tenant_schema_0002"
TENANT_SCHEMA_0003_PATH = REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0003_incidents.sql"
LEDGER_VERSION_0003 = "tenant_schema_0003"
TENANT_SCHEMA_0004_PATH = (
    REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0004_notifications.sql"
)
LEDGER_VERSION_0004 = "tenant_schema_0004"
TENANT_SCHEMA_0005_PATH = (
    REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0005_integrations.sql"
)
LEDGER_VERSION_0005 = "tenant_schema_0005"
TENANT_SCHEMA_0006_PATH = (
    REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0006_worker_leases.sql"
)
LEDGER_VERSION_0006 = "tenant_schema_0006"
TENANT_SCHEMA_0007_PATH = (
    REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0007_email_providers_templates.sql"
)
LEDGER_VERSION_0007 = "tenant_schema_0007"
TENANT_SCHEMA_0008_PATH = (
    REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0008_scheduled_reports_worker_jobs.sql"
)
LEDGER_VERSION_0008 = "tenant_schema_0008"
TENANT_SCHEMA_0009_PATH = (
    REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0009_email_delivery_pipeline.sql"
)
LEDGER_VERSION_0009 = "tenant_schema_0009"
TENANT_SCHEMA_0010_PATH = (
    REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0010_operations_email_admin.sql"
)
LEDGER_VERSION_0010 = "tenant_schema_0010"
TENANT_SCHEMA_0011_PATH = (
    REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0011_onboarding_readiness.sql"
)
LEDGER_VERSION_0011 = "tenant_schema_0011"
TENANT_SCHEMA_0012_PATH = (
    REPO_ROOT / "infra" / "db" / "tenant" / "tenant_schema_0012_email_provider_types.sql"
)
LEDGER_VERSION_0012 = "tenant_schema_0012"


class ProvisioningError(RuntimeError):
    pass


@dataclass(frozen=True)
class TenantNames:
    db_name: str
    db_role: str
    credential_env_var: str


def names_for(org: UUID) -> TenantNames:
    suffix = uuid_hex12(org)
    return TenantNames(
        f"opspilot_tenant_{suffix}", f"opspilot_t_{suffix}", f"TENANT_DB_{suffix.upper()}_PASSWORD"
    )


def uuid_hex12(org: UUID) -> str:
    return org.hex[:12]


def _lit(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _parts(url: str):
    p = urlsplit(url)
    return p


def derive_url(base_url: str, *, user: str, password: str, dbname: str) -> str:
    p = urlsplit(base_url)
    netloc = f"{quote_plus(user)}:{quote_plus(password)}@{p.hostname}:{p.port or 5432}"
    # postgres urls in this project have no query in admin urls; preserve none
    return urlunsplit((p.scheme, netloc, f"/{dbname}", "", ""))


def _engine(url: str, autocommit: bool = False):
    kw = {"pool_pre_ping": True}
    if autocommit:
        kw["isolation_level"] = "AUTOCOMMIT"
    return create_engine(url, **kw)


def provision_tenant(
    *, admin_url: str, organisation_id: UUID, password: str | None = None, activate: bool = False
) -> dict:
    """Provision (idempotently) and optionally activate a tenant.

    admin_url must point at the *control-plane* database as a cluster admin
    that can CREATE ROLE/DATABASE and SET ROLE opspilot_migrator.
    Returns a dict including the generated password under 'password'
    (None when the role already existed and no password was supplied).
    """
    names = names_for(organisation_id)
    generated = password is None
    pwd = password or _secrets.token_urlsafe(32)
    admin = _engine(admin_url, autocommit=True)
    try:
        with admin.connect() as c:
            exists = c.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname=:r"), {"r": names.db_role}
            ).first()
            if exists is None:
                c.execute(
                    text(
                        f"CREATE ROLE {names.db_role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS PASSWORD {_lit(pwd)}"  # noqa: E501
                    )
                )
                used_pwd = pwd
            else:
                used_pwd = password  # None on pure retry: caller reuses secret store
            dbexists = c.execute(
                text("SELECT 1 FROM pg_database WHERE datname=:d"), {"d": names.db_name}
            ).first()
            if dbexists is None:
                c.execute(text(f"CREATE DATABASE {names.db_name} OWNER opspilot_migrator"))
            c.execute(text(f"REVOKE CONNECT ON DATABASE {names.db_name} FROM PUBLIC"))
            c.execute(text(f"GRANT CONNECT ON DATABASE {names.db_name} TO {names.db_role}"))
            # Registry (idempotent)
            c.execute(
                text(
                    "INSERT INTO control.tenants (organisation_id, db_name, db_role, credential_env_var, status) VALUES (:o,:d,:r,:e,'provisioning') ON CONFLICT (organisation_id) DO NOTHING"  # noqa: E501
                ),
                {
                    "o": str(organisation_id),
                    "d": names.db_name,
                    "r": names.db_role,
                    "e": names.credential_env_var,
                },
            )
            row = (
                c.execute(
                    text(
                        "SELECT db_name, db_role, credential_env_var FROM control.tenants WHERE organisation_id=:o"  # noqa: E501
                    ),
                    {"o": str(organisation_id)},
                )
                .mappings()
                .first()
            )
            if (
                row is None
                or row["db_name"] != names.db_name
                or row["db_role"] != names.db_role
                or row["credential_env_var"] != names.credential_env_var
            ):
                raise ProvisioningError("tenant_registry_mismatch")
    finally:
        admin.dispose()
    # Apply tenant schema if absent
    tenant_admin_url = derive_url(
        admin_url,
        user=_parts(admin_url).username or "postgres",
        password=_parts(admin_url).password or "",
        dbname=names.db_name,
    )
    schema_sql = TENANT_SCHEMA_PATH.read_text(encoding="utf-8")
    if "__TENANT_ROLE__" not in schema_sql:
        raise ProvisioningError("tenant_schema_template_invalid")
    schema_sql = schema_sql.replace("__TENANT_ROLE__", names.db_role)
    eng = _engine(tenant_admin_url)
    try:
        with eng.connect() as c:
            has_ledger = c.execute(text("SELECT to_regclass('public.schema_migrations')")).scalar()
            applied = False
            if has_ledger:
                applied = (
                    c.execute(
                        text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                        {"v": LEDGER_VERSION},
                    ).first()
                    is not None
                )
            if not applied:
                # Script contains its own BEGIN/COMMIT; run session-level as migrator.
                c.exec_driver_sql("SET ROLE opspilot_migrator")
                c.exec_driver_sql(schema_sql.replace("%", "%%"))
                c.exec_driver_sql("RESET ROLE")
            # MVP 2A (tenant_schema_0002): services/monitoring tables. Applied
            # whenever the ledger version is absent, so provisioning retries
            # and upgrades of pre-2A tenant databases converge idempotently.
            applied_0002 = (
                has_ledger
                and c.execute(
                    text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                    {"v": LEDGER_VERSION_0002},
                ).first()
                is not None
            )
            if not applied_0002:
                upgrade_sql = TENANT_SCHEMA_0002_PATH.read_text(encoding="utf-8")
                if "__TENANT_ROLE__" not in upgrade_sql:
                    raise ProvisioningError("tenant_schema_template_invalid")
                upgrade_sql = upgrade_sql.replace("__TENANT_ROLE__", names.db_role)
                c.exec_driver_sql("SET ROLE opspilot_migrator")
                c.exec_driver_sql(upgrade_sql.replace("%", "%%"))
                c.exec_driver_sql("RESET ROLE")
            # MVP 2B (tenant_schema_0003): incident management tables.
            # Same convergence rule as 0002: apply whenever absent.
            applied_0003 = (
                has_ledger
                and c.execute(
                    text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                    {"v": LEDGER_VERSION_0003},
                ).first()
                is not None
            )
            if not applied_0003:
                upgrade_sql = TENANT_SCHEMA_0003_PATH.read_text(encoding="utf-8")
                if "__TENANT_ROLE__" not in upgrade_sql:
                    raise ProvisioningError("tenant_schema_template_invalid")
                upgrade_sql = upgrade_sql.replace("__TENANT_ROLE__", names.db_role)
                c.exec_driver_sql("SET ROLE opspilot_migrator")
                c.exec_driver_sql(upgrade_sql.replace("%", "%%"))
                c.exec_driver_sql("RESET ROLE")
            # MVP 2C (tenant_schema_0004): notifications & operational reporting.
            applied_0004 = (
                has_ledger
                and c.execute(
                    text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                    {"v": LEDGER_VERSION_0004},
                ).first()
                is not None
            )
            if not applied_0004:
                upgrade_sql = TENANT_SCHEMA_0004_PATH.read_text(encoding="utf-8")
                if "__TENANT_ROLE__" not in upgrade_sql:
                    raise ProvisioningError("tenant_schema_template_invalid")
                upgrade_sql = upgrade_sql.replace("__TENANT_ROLE__", names.db_role)
                c.exec_driver_sql("SET ROLE opspilot_migrator")
                c.exec_driver_sql(upgrade_sql.replace("%", "%%"))
                c.exec_driver_sql("RESET ROLE")
            # MVP 2D (tenant_schema_0005): integrations & automation.
            applied_0005 = (
                has_ledger
                and c.execute(
                    text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                    {"v": LEDGER_VERSION_0005},
                ).first()
                is not None
            )
            if not applied_0005:
                upgrade_sql = TENANT_SCHEMA_0005_PATH.read_text(encoding="utf-8")
                if "__TENANT_ROLE__" not in upgrade_sql:
                    raise ProvisioningError("tenant_schema_template_invalid")
                upgrade_sql = upgrade_sql.replace("__TENANT_ROLE__", names.db_role)
                c.exec_driver_sql("SET ROLE opspilot_migrator")
                c.exec_driver_sql(upgrade_sql.replace("%", "%%"))
                c.exec_driver_sql("RESET ROLE")
            # MVP 3.1 (tenant_schema_0006): outbound delivery leases.
            applied_0006 = (
                has_ledger
                and c.execute(
                    text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                    {"v": LEDGER_VERSION_0006},
                ).first()
                is not None
            )
            if not applied_0006:
                upgrade_sql = TENANT_SCHEMA_0006_PATH.read_text(encoding="utf-8")
                if "__TENANT_ROLE__" not in upgrade_sql:
                    raise ProvisioningError("tenant_schema_template_invalid")
                upgrade_sql = upgrade_sql.replace("__TENANT_ROLE__", names.db_role)
                c.exec_driver_sql("SET ROLE opspilot_migrator")
                c.exec_driver_sql(upgrade_sql.replace("%", "%%"))
                c.exec_driver_sql("RESET ROLE")
            # MVP 3.2 (tenant_schema_0007): email providers/templates/routing.
            # MVP 3.2 (tenant_schema_0008): scheduled reports/worker jobs.
            # MVP 3.3 (tenant_schema_0009): email delivery pipeline.
            for schema_path, ledger_version in (
                (TENANT_SCHEMA_0007_PATH, LEDGER_VERSION_0007),
                (TENANT_SCHEMA_0008_PATH, LEDGER_VERSION_0008),
                (TENANT_SCHEMA_0009_PATH, LEDGER_VERSION_0009),
                (TENANT_SCHEMA_0010_PATH, LEDGER_VERSION_0010),
                (TENANT_SCHEMA_0011_PATH, LEDGER_VERSION_0011),
                (TENANT_SCHEMA_0012_PATH, LEDGER_VERSION_0012),
            ):
                applied_version = (
                    has_ledger
                    and c.execute(
                        text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                        {"v": ledger_version},
                    ).first()
                    is not None
                )
                if applied_version:
                    continue
                upgrade_sql = schema_path.read_text(encoding="utf-8")
                if "__TENANT_ROLE__" not in upgrade_sql:
                    raise ProvisioningError("tenant_schema_template_invalid")
                upgrade_sql = upgrade_sql.replace("__TENANT_ROLE__", names.db_role)
                c.exec_driver_sql("SET ROLE opspilot_migrator")
                c.exec_driver_sql(upgrade_sql.replace("%", "%%"))
                c.exec_driver_sql("RESET ROLE")
        # Sync membership index from tenant DB
        with eng.connect() as c:
            members = (
                c.execute(
                    text(
                        "SELECT account_id, id, role, status FROM organisation_members WHERE account_id IS NOT NULL"  # noqa: E501
                    )
                )
                .mappings()
                .all()
                if c.execute(text("SELECT to_regclass('public.organisation_members')")).scalar()
                else []
            )
    finally:
        eng.dispose()
    admin = _engine(admin_url, autocommit=True)
    try:
        with admin.connect() as c:
            for m in members:
                c.execute(
                    text(
                        "INSERT INTO control.membership_index (account_id, organisation_id, membership_id, role, status) VALUES (:a,:o,:m,:r,:s) ON CONFLICT (organisation_id, account_id) DO UPDATE SET membership_id=EXCLUDED.membership_id, role=EXCLUDED.role, status=EXCLUDED.status, updated_at=now()"  # noqa: E501
                    ),
                    {
                        "a": str(m["account_id"]),
                        "o": str(organisation_id),
                        "m": str(m["id"]),
                        "r": m["role"],
                        "s": m["status"],
                    },
                )
            if activate:
                # Caller verified via verify_tenant before activating (done below in CLI flow when activate=True we verify here)  # noqa: E501
                pass
    finally:
        admin.dispose()
    result = {
        "organisation_id": str(organisation_id),
        "db_name": names.db_name,
        "db_role": names.db_role,
        "credential_env_var": names.credential_env_var,
        "password": used_pwd,
        "password_generated": generated and used_pwd is not None,
    }
    if activate:
        verify_tenant(
            admin_url=admin_url,
            organisation_id=organisation_id,
            password=used_pwd or password or "",
        )
        set_tenant_status(admin_url=admin_url, organisation_id=organisation_id, status="active")
        result["status"] = "active"
    else:
        result["status"] = "provisioning"
    return result


def verify_tenant(*, admin_url: str, organisation_id: UUID, password: str) -> bool:
    names = names_for(organisation_id)
    url = derive_url(admin_url, user=names.db_role, password=password, dbname=names.db_name)
    eng = _engine(url)
    try:
        with eng.connect() as c:
            row = c.execute(text("SELECT current_database() d, session_user u")).mappings().first()
            if not row or row["d"] != names.db_name or row["u"] != names.db_role:
                raise ProvisioningError("tenant_identity_mismatch")
            if (
                c.execute(
                    text("SELECT 1 FROM schema_migrations WHERE version=:v"), {"v": LEDGER_VERSION}
                ).first()
                is None
            ):
                raise ProvisioningError("tenant_schema_missing")
            if (
                c.execute(
                    text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                    {"v": LEDGER_VERSION_0002},
                ).first()
                is None
            ):
                raise ProvisioningError("tenant_schema_missing")
            if (
                c.execute(
                    text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                    {"v": LEDGER_VERSION_0003},
                ).first()
                is None
            ):
                raise ProvisioningError("tenant_schema_missing")
            if (
                c.execute(
                    text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                    {"v": LEDGER_VERSION_0004},
                ).first()
                is None
            ):
                raise ProvisioningError("tenant_schema_missing")
            if (
                c.execute(
                    text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                    {"v": LEDGER_VERSION_0005},
                ).first()
                is None
            ):
                raise ProvisioningError("tenant_schema_missing")
            for required_version in (
                LEDGER_VERSION_0006,
                LEDGER_VERSION_0007,
                LEDGER_VERSION_0008,
                LEDGER_VERSION_0009,
                LEDGER_VERSION_0010,
                LEDGER_VERSION_0011,
            ):
                if (
                    c.execute(
                        text("SELECT 1 FROM schema_migrations WHERE version=:v"),
                        {"v": required_version},
                    ).first()
                    is None
                ):
                    raise ProvisioningError("tenant_schema_missing")
    except SQLAlchemyError:
        raise ProvisioningError("tenant_verification_failed") from None
    finally:
        eng.dispose()
    return True


def set_tenant_status(*, admin_url: str, organisation_id: UUID, status: str) -> None:
    if status not in {"provisioning", "active", "suspended", "failed"}:
        raise ProvisioningError("invalid_status")
    names = names_for(organisation_id)
    eng = _engine(admin_url, autocommit=True)
    try:
        with eng.connect() as c:
            if status == "suspended":
                c.execute(text(f"ALTER ROLE {names.db_role} NOLOGIN"))
            elif status == "active":
                c.execute(text(f"ALTER ROLE {names.db_role} LOGIN"))
            res = c.execute(
                text(
                    "UPDATE control.tenants SET status=:s, updated_at=now() WHERE organisation_id=:o"  # noqa: E501
                ),
                {"s": status, "o": str(organisation_id)},
            )
            if res.rowcount == 0:
                raise ProvisioningError("tenant_not_registered")
    finally:
        eng.dispose()


def rotate_tenant_credential(*, admin_url: str, organisation_id: UUID) -> dict:
    names = names_for(organisation_id)
    pwd = _secrets.token_urlsafe(32)
    eng = _engine(admin_url, autocommit=True)
    try:
        with eng.connect() as c:
            c.execute(text(f"ALTER ROLE {names.db_role} PASSWORD {_lit(pwd)}"))
    finally:
        eng.dispose()
    return {
        "organisation_id": str(organisation_id),
        "db_role": names.db_role,
        "credential_env_var": names.credential_env_var,
        "password": pwd,
    }


# ------------------------------------------------------------ data migration
TABLES: list[tuple[str, list[str]]] = [
    ("organisations", ["id", "slug", "name", "status", "created_at", "updated_at"]),
    (
        "organisation_members",
        [
            "id",
            "organisation_id",
            "identity_subject",
            "email",
            "display_name",
            "role",
            "status",
            "account_id",
            "created_at",
            "updated_at",
        ],
    ),
    (
        "organisation_onboarding",
        [
            "organisation_id",
            "completed_at",
            "completed_by_member_id",
            "created_at",
            "updated_at",
        ],
    ),
    (
        "sites",
        [
            "id",
            "organisation_id",
            "name",
            "address",
            "status",
            "archived_at",
            "created_at",
            "updated_at",
        ],
    ),
    (
        "assets",
        [
            "id",
            "organisation_id",
            "site_id",
            "custodian_member_id",
            "name",
            "asset_type",
            "status",
            "hostname",
            "serial_number",
            "archived_at",
            "created_at",
            "updated_at",
        ],
    ),
    (
        "asset_transfers",
        [
            "id",
            "organisation_id",
            "asset_id",
            "from_custodian_member_id",
            "to_custodian_member_id",
            "from_site_id",
            "to_site_id",
            "status",
            "notes",
            "initiated_by_member_id",
            "completed_by_member_id",
            "cancelled_by_member_id",
            "created_at",
            "completed_at",
            "cancelled_at",
        ],
    ),
    (
        "audit_events",
        [
            "id",
            "organisation_id",
            "actor_member_id",
            "action",
            "entity_type",
            "entity_id",
            "request_id",
            "details",
            "occurred_at",
        ],
    ),
    # MVP 2A service registry / monitoring foundation. Order respects the
    # composite foreign keys: services reference members/sites, then the
    # join/source/event tables reference services (and assets).
    (
        "services",
        [
            "id",
            "organisation_id",
            "identifier",
            "name",
            "description",
            "category",
            "environment",
            "criticality",
            "owner_member_id",
            "primary_site_id",
            "status",
            "archived_at",
            "created_at",
            "updated_at",
        ],
    ),
    (
        "service_assets",
        [
            "organisation_id",
            "service_id",
            "asset_id",
            "created_at",
        ],
    ),
    (
        "monitoring_sources",
        [
            "id",
            "organisation_id",
            "service_id",
            "label",
            "token_hash",
            "status",
            "created_at",
            "updated_at",
            "last_used_at",
        ],
    ),
    (
        "monitoring_events",
        [
            "id",
            "organisation_id",
            "service_id",
            "asset_id",
            "source_id",
            "source_event_id",
            "event_type",
            "severity",
            "message",
            "occurred_at",
            "received_at",
        ],
    ),
    # MVP 2B incident management. Order respects composite FKs:
    # incidents reference services/sites/assets/members/events, then
    # incident_events and incident_activity reference incidents.
    (
        "incidents",
        [
            "id",
            "organisation_id",
            "reference",
            "title",
            "description",
            "severity",
            "status",
            "service_id",
            "site_id",
            "asset_id",
            "source",
            "triggering_event_id",
            "creator_member_id",
            "assignee_member_id",
            "acknowledged_at",
            "acknowledged_by_member_id",
            "resolved_at",
            "resolved_by_member_id",
            "resolution_summary",
            "closed_at",
            "closed_by_member_id",
            "created_at",
            "updated_at",
        ],
    ),
    (
        "incident_events",
        [
            "organisation_id",
            "incident_id",
            "event_id",
            "associated_at",
        ],
    ),
    (
        "incident_activity",
        [
            "id",
            "organisation_id",
            "incident_id",
            "actor_member_id",
            "action",
            "note",
            "from_status",
            "to_status",
            "from_severity",
            "to_severity",
            "related_event_id",
            "created_at",
        ],
    ),
    # MVP 2C notifications & operational reporting (tenant 0004).
    # Order: notifications/preferences/outbox have no inter-table FKs beyond
    # organisation_members, so they can follow incidents.
    (
        "notifications",
        [
            "id",
            "organisation_id",
            "recipient_member_id",
            "category",
            "event_type",
            "title",
            "message",
            "incident_id",
            "service_id",
            "dedupe_key",
            "read_at",
            "created_at",
        ],
    ),
    (
        "notification_preferences",
        [
            "organisation_id",
            "member_id",
            "incidents_enabled",
            "assignments_enabled",
            "health_enabled",
            "updated_at",
        ],
    ),
    (
        "notification_outbox",
        [
            "id",
            "organisation_id",
            "notification_id",
            "channel",
            "status",
            "recipient_email",
            "attempts",
            "last_error",
            "created_at",
            "updated_at",
        ],
    ),
    # MVP 2D integrations & automation (tenant 0005).
    (
        "integrations",
        [
            "id",
            "organisation_id",
            "name",
            "description",
            "type",
            "status",
            "config",
            "secret_hash",
            "secret_hint",
            "signing_secret_enc",
            "last_success_at",
            "last_failure_at",
            "last_error_code",
            "created_by_member_id",
            "created_at",
            "updated_at",
        ],
    ),
    (
        "inbound_deliveries",
        [
            "id",
            "organisation_id",
            "integration_id",
            "provider_event_id",
            "dedupe_key",
            "payload_hash",
            "status",
            "service_id",
            "incident_id",
            "monitoring_event_id",
            "error_code",
            "received_at",
            "processed_at",
        ],
    ),
    (
        "outbound_deliveries",
        [
            "id",
            "organisation_id",
            "integration_id",
            "event_type",
            "payload",
            "dedupe_key",
            "status",
            "attempts",
            "max_attempts",
            "next_attempt_at",
            "last_response_status",
            "last_error",
            "delivered_at",
            "created_at",
            "updated_at",
        ],
    ),
    (
        "automation_rules",
        [
            "id",
            "organisation_id",
            "name",
            "description",
            "trigger_event_type",
            "conditions",
            "action_type",
            "action_config",
            "status",
            "created_by_member_id",
            "created_at",
            "updated_at",
        ],
    ),
    (
        "automation_executions",
        [
            "id",
            "organisation_id",
            "rule_id",
            "trigger_event_type",
            "trigger_ref",
            "dedupe_key",
            "status",
            "detail",
            "error_code",
            "incident_id",
            "executed_at",
        ],
    ),
]

# service_assets has a composite primary key; every other migrated table
# has a single-column ``id`` primary key used as the retry-safe conflict
# target.
CONFLICT_TARGETS: dict[str, str] = {
    "organisation_onboarding": "organisation_id",
    "service_assets": "service_id, asset_id",
    "incident_events": "incident_id, event_id",
    "notification_preferences": "organisation_id, member_id",
}


class MigrationError(RuntimeError):
    pass


def migrate_tenant_data(*, source_url: str, tenant_admin_url: str, organisation_id: UUID) -> dict:
    """Copy one tenant's rows source->tenant DB. Retry-safe (ON CONFLICT DO NOTHING).
    Orphan/inconsistency checks run first; on mismatch raises MigrationError and
    callers must not activate. Source is never modified. Rollback: leave tenant
    in 'provisioning' and delete/reprovision its disposable DB."""
    org = str(organisation_id)
    src = _engine(source_url)
    dst = _engine(tenant_admin_url)
    report: dict = {"organisation_id": org, "tables": {}}
    try:
        with src.connect() as c:
            # orphan checks (source-side invariants)
            checks = {
                "member_orphans": "SELECT count(*) FROM organisation_members m LEFT JOIN organisations o ON o.id=m.organisation_id WHERE m.organisation_id=:o AND o.id IS NULL",  # noqa: E501
                "asset_site_orphans": "SELECT count(*) FROM assets a LEFT JOIN sites s ON s.id=a.site_id WHERE a.organisation_id=:o AND a.site_id IS NOT NULL AND s.id IS NULL",  # noqa: E501
                "asset_org_orphans": "SELECT count(*) FROM assets a LEFT JOIN organisations o ON o.id=a.organisation_id WHERE a.organisation_id=:o AND o.id IS NULL",  # noqa: E501
                "transfer_asset_orphans": "SELECT count(*) FROM asset_transfers t LEFT JOIN assets a ON a.id=t.asset_id WHERE t.organisation_id=:o AND a.id IS NULL",  # noqa: E501
                "audit_org_orphans": "SELECT count(*) FROM audit_events e LEFT JOIN organisations o ON o.id=e.organisation_id WHERE e.organisation_id=:o AND o.id IS NULL",  # noqa: E501
                "service_org_orphans": "SELECT count(*) FROM services s LEFT JOIN organisations o ON o.id=s.organisation_id WHERE s.organisation_id=:o AND o.id IS NULL",  # noqa: E501
                "service_asset_service_orphans": "SELECT count(*) FROM service_assets x LEFT JOIN services s ON s.id=x.service_id WHERE x.organisation_id=:o AND s.id IS NULL",  # noqa: E501
                "service_asset_asset_orphans": "SELECT count(*) FROM service_assets x LEFT JOIN assets a ON a.id=x.asset_id WHERE x.organisation_id=:o AND a.id IS NULL",  # noqa: E501
                "monitoring_source_service_orphans": "SELECT count(*) FROM monitoring_sources s LEFT JOIN services v ON v.id=s.service_id WHERE s.organisation_id=:o AND v.id IS NULL",  # noqa: E501
                "monitoring_event_source_orphans": "SELECT count(*) FROM monitoring_events e LEFT JOIN monitoring_sources s ON s.id=e.source_id WHERE e.organisation_id=:o AND s.id IS NULL",  # noqa: E501
                "incident_service_orphans": "SELECT count(*) FROM incidents i LEFT JOIN services s ON s.id=i.service_id WHERE i.organisation_id=:o AND s.id IS NULL",  # noqa: E501
                "incident_org_orphans": "SELECT count(*) FROM incidents i LEFT JOIN organisations o ON o.id=i.organisation_id WHERE i.organisation_id=:o AND o.id IS NULL",  # noqa: E501
                "incident_event_incident_orphans": "SELECT count(*) FROM incident_events x LEFT JOIN incidents i ON i.id=x.incident_id WHERE x.organisation_id=:o AND i.id IS NULL",  # noqa: E501
                "incident_event_event_orphans": "SELECT count(*) FROM incident_events x LEFT JOIN monitoring_events e ON e.id=x.event_id WHERE x.organisation_id=:o AND e.id IS NULL",  # noqa: E501
                "incident_activity_incident_orphans": "SELECT count(*) FROM incident_activity a LEFT JOIN incidents i ON i.id=a.incident_id WHERE a.organisation_id=:o AND i.id IS NULL",  # noqa: E501
                "notification_recipient_orphans": "SELECT count(*) FROM notifications n LEFT JOIN organisation_members m ON m.id=n.recipient_member_id AND m.organisation_id=n.organisation_id WHERE n.organisation_id=:o AND m.id IS NULL",  # noqa: E501
                "notification_incident_orphans": "SELECT count(*) FROM notifications n LEFT JOIN incidents i ON i.id=n.incident_id AND i.organisation_id=n.organisation_id WHERE n.organisation_id=:o AND i.id IS NULL",  # noqa: E501
                "notification_service_orphans": "SELECT count(*) FROM notifications n LEFT JOIN services s ON s.id=n.service_id AND s.organisation_id=n.organisation_id WHERE n.organisation_id=:o AND s.id IS NULL",  # noqa: E501
                "notification_outbox_notification_orphans": "SELECT count(*) FROM notification_outbox o LEFT JOIN notifications n ON n.id=o.notification_id AND n.organisation_id=o.notification_id WHERE o.organisation_id=:o AND n.id IS NULL",  # noqa: E501
                "notification_preference_member_orphans": "SELECT count(*) FROM notification_preferences p LEFT JOIN organisation_members m ON m.id=p.member_id AND m.organisation_id=p.organisation_id WHERE p.organisation_id=:o AND m.id IS NULL",  # noqa: E501
                "integration_creator_orphans": "SELECT count(*) FROM integrations i LEFT JOIN organisation_members m ON m.id=i.created_by_member_id AND m.organisation_id=i.organisation_id WHERE i.organisation_id=:o AND m.id IS NULL",  # noqa: E501
                "inbound_integration_orphans": "SELECT count(*) FROM inbound_deliveries d LEFT JOIN integrations i ON i.id=d.integration_id AND i.organisation_id=d.organisation_id WHERE d.organisation_id=:o AND i.id IS NULL",  # noqa: E501
                "inbound_service_orphans": "SELECT count(*) FROM inbound_deliveries d LEFT JOIN services s ON s.id=d.service_id AND s.organisation_id=d.organisation_id WHERE d.organisation_id=:o AND d.service_id IS NOT NULL AND s.id IS NULL",  # noqa: E501
                "inbound_incident_orphans": "SELECT count(*) FROM inbound_deliveries d LEFT JOIN incidents i ON i.id=d.incident_id AND i.organisation_id=d.organisation_id WHERE d.organisation_id=:o AND d.incident_id IS NOT NULL AND i.id IS NULL",  # noqa: E501
                "inbound_event_orphans": "SELECT count(*) FROM inbound_deliveries d LEFT JOIN monitoring_events e ON e.id=d.monitoring_event_id AND e.organisation_id=d.organisation_id WHERE d.organisation_id=:o AND d.monitoring_event_id IS NOT NULL AND e.id IS NULL",  # noqa: E501
                "outbound_integration_orphans": "SELECT count(*) FROM outbound_deliveries d LEFT JOIN integrations i ON i.id=d.integration_id AND i.organisation_id=d.organisation_id WHERE d.organisation_id=:o AND i.id IS NULL",  # noqa: E501
                "automation_rule_creator_orphans": "SELECT count(*) FROM automation_rules r LEFT JOIN organisation_members m ON m.id=r.created_by_member_id AND m.organisation_id=r.organisation_id WHERE r.organisation_id=:o AND m.id IS NULL",  # noqa: E501
                "automation_execution_rule_orphans": "SELECT count(*) FROM automation_executions x LEFT JOIN automation_rules r ON r.id=x.rule_id AND r.organisation_id=x.organisation_id WHERE x.organisation_id=:o AND r.id IS NULL",  # noqa: E501
                "automation_execution_incident_orphans": "SELECT count(*) FROM automation_executions x LEFT JOIN incidents i ON i.id=x.incident_id AND i.organisation_id=x.organisation_id WHERE x.organisation_id=:o AND x.incident_id IS NOT NULL AND i.id IS NULL",  # noqa: E501
            }
            for name, sql in checks.items():
                val = c.execute(text(sql), {"o": org}).scalar()
                report[name] = int(val or 0)
                if val:
                    raise MigrationError(f"orphaned_rows:{name}")
            data = {}
            for table, cols in TABLES:
                where = "id=:o" if table == "organisations" else "organisation_id=:o"
                rows = (
                    c.execute(
                        text(f"SELECT {','.join(cols)} FROM {table} WHERE {where}"), {"o": org}
                    )
                    .mappings()
                    .all()
                )
                data[table] = [dict(r) for r in rows]
        with dst.begin() as tx:
            for table, cols in TABLES:
                import json as _json

                rows = []
                for r in data[table]:
                    r = dict(r)
                    if isinstance(r.get("details"), dict):
                        r["details"] = _json.dumps(r["details"])
                    rows.append(r)
                placeholders = ",".join(
                    f"CAST(:{col} AS jsonb)" if col == "details" else f":{col}" for col in cols
                )
                conflict = CONFLICT_TARGETS.get(table, "id")
                sql = f"INSERT INTO {table} ({','.join(cols)}) VALUES ({placeholders}) ON CONFLICT ({conflict}) DO NOTHING"  # noqa: E501
                if rows:
                    tx.execute(text(sql), rows)
            # Keep the tenant reference sequence ahead of migrated
            # references so post-migration creation cannot collide.
            tx.execute(
                text(
                    "SELECT setval('incidents_reference_seq', "
                    "GREATEST(1, COALESCE((SELECT MAX(CAST(substring(reference from 5) AS bigint)) "
                    "FROM incidents WHERE organisation_id=:o), 1)))"
                ),
                {"o": org},
            )
        with dst.connect() as c:
            for table, _cols in TABLES:
                src_n = len(data[table])
                where = "id=:o" if table == "organisations" else "organisation_id=:o"
                dst_n = c.execute(
                    text(f"SELECT count(*) FROM {table} WHERE {where}"), {"o": org}
                ).scalar()
                report["tables"][table] = {"source": src_n, "tenant": int(dst_n or 0)}
                if int(dst_n or 0) != src_n:
                    raise MigrationError(f"count_mismatch:{table}")
        report["status"] = "reconciled"
        return report
    finally:
        src.dispose()
        dst.dispose()
