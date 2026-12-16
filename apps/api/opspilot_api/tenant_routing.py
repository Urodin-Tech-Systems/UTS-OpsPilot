"""Server-side tenant database routing (SEC-001 / ADR-010, Option D).

This is the credential broker for tenant databases. A tenant connection is
resolved **only** from a verified account + organisation selector, by:

1. reading ``control.membership_index`` (active membership projection),
2. reading ``control.tenants`` (must be ``active``),
3. reading the tenant password from the environment variable named by the
   registry row (never from the request, never stored in the database),
4. opening (or reusing) a small per-tenant pool bound to that tenant's
   database and LOGIN role,
5. verifying ``current_database()`` / ``session_user`` match the registry
   before handing out a session factory — fail closed on any mismatch.

No database name, role or credential is ever accepted from a request
parameter or header. Registry values are additionally shape-checked
(``opspilot_tenant_<12 hex>`` / ``opspilot_t_<12 hex>``) so a poisoned
registry row cannot redirect a tenant credential at the control database.

Threat honesty (ADR-010): the broker necessarily holds access to every
tenant credential at runtime (via the process environment). A fully
compromised FastAPI process can therefore still reach all tenants; this
module contains the blast radius of credential theft and SQL injection to
one tenant, and makes GUC forgery inert across tenants. It does not claim
protection against process compromise. Mitigations: credentials live only
in environment/secret-store variables (rotatable per tenant, see
scripts/security/provision_tenant.py), pools are per-tenant and bounded,
and engines recycle connections so rotation takes effect.
"""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Callable, Mapping
from functools import lru_cache
from typing import Any
from urllib.parse import quote_plus
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .authz import TenantAuthorizationError
from .config import get_settings
from .db import get_control_session_factory

DB_NAME_PATTERN = re.compile(r"^opspilot_tenant_[0-9a-f]{12}$")
DB_ROLE_PATTERN = re.compile(r"^opspilot_t_[0-9a-f]{12}$")
CREDENTIAL_ENV_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{7,127}$")

EngineMaker = Callable[..., Engine]


class TenantUnavailableError(SQLAlchemyError):
    """Tenant database cannot be resolved/routed to (fail closed).

    Subclasses SQLAlchemyError so existing handlers that map database
    failures to a generic 503 keep working unchanged; the message never
    contains connection strings or credentials.
    """


def _default_engine_maker(url: str, **kwargs: Any) -> Engine:
    return create_engine(url, **kwargs)


class TenantDatabaseResolver:
    """Resolves verified (account, organisation) pairs to tenant DB sessions."""

    is_shared = False

    def __init__(
        self,
        control_session_factory: sessionmaker[Session],
        *,
        tenant_db_host: str = "localhost",
        tenant_db_port: int = 5432,
        tenant_db_sslmode: str | None = None,
        environ: Mapping[str, str] | None = None,
        engine_maker: EngineMaker | None = None,
        pool_size: int = 2,
        max_overflow: int = 2,
        pool_timeout_seconds: float = 5.0,
    ) -> None:
        self._control_session_factory = control_session_factory
        self._host = tenant_db_host
        self._port = tenant_db_port
        self._sslmode = tenant_db_sslmode
        self._environ: Mapping[str, str] = os.environ if environ is None else environ
        self._engine_maker: EngineMaker = engine_maker or _default_engine_maker
        self._pool_size = pool_size
        self._max_overflow = max_overflow
        self._pool_timeout = pool_timeout_seconds
        self._engines: dict[UUID, Engine] = {}
        self._lock = threading.Lock()

    # ---------------------------------------------------------- control reads
    def _tenant_row(self, organisation_id: UUID) -> Mapping[str, Any] | None:
        with self._control_session_factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT db_name, db_role, credential_env_var, status "
                        "FROM control.tenants WHERE organisation_id = :org"
                    ),
                    {"org": str(organisation_id)},
                )
                .mappings()
                .first()
            )
        return row

    def _membership_row(
        self, *, account_id: UUID, organisation_id: UUID
    ) -> Mapping[str, Any] | None:
        with self._control_session_factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT role, status FROM control.membership_index "
                        "WHERE organisation_id = :org AND account_id = :account"
                    ),
                    {"org": str(organisation_id), "account": str(account_id)},
                )
                .mappings()
                .first()
            )
        return row

    def tenant_ids_for_account(self, account_id: UUID) -> list[UUID]:
        """Return tenant ids with an active membership index row (discovery)."""
        with self._control_session_factory() as session, session.begin():
            rows = (
                session.execute(
                    text(
                        "SELECT organisation_id FROM control.membership_index "
                        "WHERE account_id = :account AND status = 'active' "
                        "ORDER BY organisation_id"
                    ),
                    {"account": str(account_id)},
                )
                .mappings()
                .all()
            )
        return [UUID(str(row["organisation_id"])) for row in rows]

    def list_active_tenant_ids(self) -> list[UUID]:
        """Return every ``active`` tenant id (background-worker discovery).

        Reads only ids from ``control.tenants``; credentials are resolved
        lazily per tenant by :meth:`session_factory_for_organisation` and
        never leave that method.
        """
        with self._control_session_factory() as session, session.begin():
            rows = (
                session.execute(
                    text(
                        "SELECT organisation_id FROM control.tenants "
                        "WHERE status = 'active' ORDER BY organisation_id"
                    )
                )
                .mappings()
                .all()
            )
        return [UUID(str(row["organisation_id"])) for row in rows]

    def sync_membership(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        membership_id: UUID | None,
        role: str,
        status: str,
    ) -> None:
        """Best-effort upsert of the routing index after a tenant-DB mutation.

        The tenant database remains authoritative (authorize_organisation
        re-checks inside it); this projection only gates routing/discovery.
        Callers treat failures as non-fatal and rely on reconciliation.
        """
        with self._control_session_factory() as session, session.begin():
            session.execute(
                text(
                    "INSERT INTO control.membership_index "
                    "  (account_id, organisation_id, membership_id, role, status) "
                    "VALUES (:account, :org, :membership, :role, :status) "
                    "ON CONFLICT (organisation_id, account_id) DO UPDATE SET "
                    "  membership_id = EXCLUDED.membership_id, "
                    "  role = EXCLUDED.role, status = EXCLUDED.status, "
                    "  updated_at = now()"
                ),
                {
                    "account": str(account_id),
                    "org": str(organisation_id),
                    "membership": str(membership_id) if membership_id else None,
                    "role": role,
                    "status": status,
                },
            )

    # --------------------------------------------------------------- routing
    def session_factory_for(self, account_id: UUID, organisation_id: UUID) -> sessionmaker[Session]:
        """Return a session factory bound to the caller's tenant database.

        Raises TenantAuthorizationError when the verified account has no
        active membership projection for the organisation, and
        TenantUnavailableError for every provisioning/credential/connection
        failure. Never falls back to another tenant or the shared database.
        """
        membership = self._membership_row(account_id=account_id, organisation_id=organisation_id)
        if membership is None or membership["status"] != "active":
            raise TenantAuthorizationError("membership_not_found")
        return self.session_factory_for_organisation(organisation_id)

    def session_factory_for_organisation(self, organisation_id: UUID) -> sessionmaker[Session]:
        """Return a tenant session factory without an account membership check.

        Used only by token-authenticated monitoring ingestion, where the
        token hash (resolved in the control plane) is the authority and the
        caller has no OpsPilot session. The tenant must still be registered
        and ``active``; any other status fails closed. Membership-based
        routes must use :meth:`session_factory_for` instead.
        """

        tenant = self._tenant_row(organisation_id)
        if tenant is None:
            raise TenantUnavailableError("tenant_not_registered")
        if tenant["status"] != "active":
            raise TenantUnavailableError("tenant_not_active")

        db_name = str(tenant["db_name"])
        db_role = str(tenant["db_role"])
        credential_env = str(tenant["credential_env_var"])
        if (
            not DB_NAME_PATTERN.match(db_name)
            or not DB_ROLE_PATTERN.match(db_role)
            or not CREDENTIAL_ENV_PATTERN.match(credential_env)
        ):
            raise TenantUnavailableError("tenant_registry_invalid")

        password = self._environ.get(credential_env)
        if not password:
            raise TenantUnavailableError("tenant_credential_unavailable")

        engine = self._engine_for(organisation_id, db_name, db_role, password)
        self._verify_engine_identity(engine, db_name=db_name, db_role=db_role)
        return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    # ------------------------------------------- monitoring token routing
    def resolve_monitoring_token(self, token_hash: str) -> tuple[UUID, UUID, UUID] | None:
        """Resolve an ingestion token hash to (org, service, source) ids.

        Reads only the control-plane hash index; the tenant database then
        re-validates the source row before accepting any event.
        """
        with self._control_session_factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT organisation_id, service_id, source_id "
                        "FROM control.monitoring_token_index "
                        "WHERE token_hash = :hash AND status = 'active'"
                    ),
                    {"hash": token_hash},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return (
            UUID(str(row["organisation_id"])),
            UUID(str(row["service_id"])),
            UUID(str(row["source_id"])),
        )

    def sync_monitoring_token(
        self,
        *,
        token_hash: str,
        organisation_id: UUID,
        service_id: UUID,
        source_id: UUID,
        status: str,
    ) -> None:
        """Upsert/revoke a token hash in the control-plane routing index."""
        with self._control_session_factory() as session, session.begin():
            session.execute(
                text(
                    "INSERT INTO control.monitoring_token_index "
                    "  (token_hash, organisation_id, service_id, source_id, status) "
                    "VALUES (:hash, :org, :service, :source, :status) "
                    "ON CONFLICT (token_hash) DO UPDATE SET "
                    "  organisation_id = EXCLUDED.organisation_id, "
                    "  service_id = EXCLUDED.service_id, "
                    "  source_id = EXCLUDED.source_id, "
                    "  status = EXCLUDED.status, updated_at = now()"
                ),
                {
                    "hash": token_hash,
                    "org": str(organisation_id),
                    "service": str(service_id),
                    "source": str(source_id),
                    "status": status,
                },
            )

    def resolve_integration_token(self, token_hash: str) -> tuple[UUID, UUID] | None:
        """Resolve an inbound integration token hash to (org, integration)."""
        with self._control_session_factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT organisation_id, integration_id "
                        "FROM control.integration_token_index "
                        "WHERE token_hash = :hash AND status = 'active'"
                    ),
                    {"hash": token_hash},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return (UUID(str(row["organisation_id"])), UUID(str(row["integration_id"])))

    def sync_integration_token(
        self,
        *,
        token_hash: str,
        organisation_id: UUID,
        integration_id: UUID,
        status: str,
    ) -> None:
        """Upsert/revoke an inbound integration token in the control index."""
        with self._control_session_factory() as session, session.begin():
            session.execute(
                text(
                    "INSERT INTO control.integration_token_index "
                    "  (token_hash, organisation_id, integration_id, status) "
                    "VALUES (:hash, :org, :integration, :status) "
                    "ON CONFLICT (token_hash) DO UPDATE SET "
                    "  organisation_id = EXCLUDED.organisation_id, "
                    "  integration_id = EXCLUDED.integration_id, "
                    "  status = EXCLUDED.status, updated_at = now()"
                ),
                {
                    "hash": token_hash,
                    "org": str(organisation_id),
                    "integration": str(integration_id),
                    "status": status,
                },
            )

    def _engine_for(
        self, organisation_id: UUID, db_name: str, db_role: str, password: str
    ) -> Engine:
        with self._lock:
            existing = self._engines.get(organisation_id)
            if existing is not None:
                return existing
            query = f"?sslmode={quote_plus(self._sslmode)}" if self._sslmode else ""
            url = (
                f"postgresql+psycopg://{quote_plus(db_role)}:{quote_plus(password)}"
                f"@{self._host}:{self._port}/{db_name}{query}"
            )
            engine = self._engine_maker(
                url,
                pool_pre_ping=True,
                pool_size=self._pool_size,
                max_overflow=self._max_overflow,
                pool_timeout=self._pool_timeout,
                pool_recycle=300,
                connect_args={"connect_timeout": 5},
            )
            self._engines[organisation_id] = engine
            return engine

    def _verify_engine_identity(self, engine: Engine, *, db_name: str, db_role: str) -> None:
        try:
            with engine.connect() as connection:
                row = (
                    connection.execute(text("SELECT current_database() AS db, session_user AS usr"))
                    .mappings()
                    .first()
                )
        except SQLAlchemyError:
            raise TenantUnavailableError("tenant_database_unavailable") from None
        if row is None or str(row["db"]) != db_name or str(row["usr"]) != db_role:
            # Identity mismatch: dispose rather than ever hand out a session
            # bound to the wrong database/role.
            engine.dispose()
            raise TenantUnavailableError("tenant_database_identity_mismatch")

    def invalidate_tenant(self, organisation_id: UUID) -> None:
        """Dispose the cached engine for a tenant (e.g. after rotation)."""
        with self._lock:
            engine = self._engines.pop(organisation_id, None)
        if engine is not None:
            engine.dispose()

    def dispose_all(self) -> None:
        with self._lock:
            engines = list(self._engines.values())
            self._engines.clear()
        for engine in engines:
            engine.dispose()


class SharedTenantResolver:
    """Shared-layout resolver: every tenant resolves to the legacy factory.

    Used only when TENANT_ISOLATION_MODE=shared (development/demo). The
    authoritative checks remain authorize_organisation's RLS-backed flow.
    """

    is_shared = True

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def session_factory_for(self, account_id: UUID, organisation_id: UUID) -> sessionmaker[Session]:
        return self._session_factory

    def session_factory_for_organisation(self, organisation_id: UUID) -> sessionmaker[Session]:
        return self._session_factory

    def resolve_monitoring_token(self, token_hash: str) -> tuple[UUID, UUID, UUID] | None:
        # Shared mode has no control-plane index; ingestion locates the
        # source through monitoring_source_lookup() in the shared database.
        return None

    def sync_monitoring_token(self, **_kwargs: Any) -> None:
        return None

    def resolve_integration_token(self, token_hash: str) -> tuple[UUID, UUID] | None:
        return None

    def sync_integration_token(self, **_kwargs: Any) -> None:
        return None

    def tenant_ids_for_account(self, account_id: UUID) -> list[UUID]:
        raise TenantUnavailableError("shared_mode_has_no_control_index")

    def list_active_tenant_ids(self) -> list[UUID]:
        """Return active organisation ids via the narrow 0018 lookup function.

        The runtime role has no direct organisations read without tenant
        context; ``active_organisation_ids()`` returns ids only.
        """
        with self._session_factory() as session, session.begin():
            rows = (
                session.execute(text("SELECT organisation_id FROM active_organisation_ids()"))
                .mappings()
                .all()
            )
        return [UUID(str(row["organisation_id"])) for row in rows]

    def sync_membership(self, **_kwargs: Any) -> None:
        return None


@lru_cache
def get_tenant_resolver() -> Any:
    """Return the process resolver for the configured isolation mode."""
    from .db import get_session_factory

    resolved = get_settings()
    if resolved.tenant_isolation_mode == "per_tenant_database":
        return TenantDatabaseResolver(
            get_control_session_factory(),
            tenant_db_host=resolved.tenant_db_host,
            tenant_db_port=resolved.tenant_db_port,
            tenant_db_sslmode=resolved.tenant_db_sslmode,
        )
    return SharedTenantResolver(get_session_factory())
