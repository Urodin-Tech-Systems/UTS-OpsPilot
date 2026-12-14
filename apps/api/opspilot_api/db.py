"""Database connection boundary used by API services and readiness checks."""

from collections.abc import Generator
from functools import lru_cache
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings


@lru_cache
def get_engine() -> Engine:
    """Create the process engine lazily, without connecting during app import."""
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )


@lru_cache
def get_auth_engine() -> Engine:
    """Create the restricted auth engine lazily.

    This pool must use the ``opspilot_auth_login`` credential. It can execute
    only the public ``auth.*`` functions and cannot read auth tables directly.
    """
    settings = get_settings()
    if not settings.auth_database_url:
        raise RuntimeError("AUTH_DATABASE_URL is required for authentication operations")
    return create_engine(
        settings.auth_database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )


def get_session_factory() -> sessionmaker[Session]:
    """Provide a typed tenant session factory for domain repositories."""
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_auth_session_factory() -> sessionmaker[Session]:
    """Provide a typed auth session factory for identity/session operations."""
    return sessionmaker(bind=get_auth_engine(), autoflush=False, expire_on_commit=False)


@lru_cache
def get_control_engine() -> Engine:
    """Create the control-plane engine lazily (SEC-001 / ADR-010).

    This pool must use the ``opspilot_control_login`` credential. It can read
    ``control.tenants`` and read/write ``control.membership_index`` only; it
    has no access to tenant databases or auth tables. Tenant routing
    (tenant_routing.py) is the only consumer.
    """
    settings = get_settings()
    if not settings.control_database_url:
        raise RuntimeError(
            "CONTROL_DATABASE_URL is required for control-plane operations"
        )
    return create_engine(
        settings.control_database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_timeout=10,
    )


def get_control_session_factory() -> sessionmaker[Session]:
    """Provide a typed control-plane session factory for tenant routing."""
    return sessionmaker(bind=get_control_engine(), autoflush=False, expire_on_commit=False)


def get_db_session() -> Generator[Session, None, None]:
    """Yield a transaction-scoped tenant session for FastAPI dependency injection."""
    with get_session_factory()() as session:
        yield session


def get_auth_db_session() -> Generator[Session, None, None]:
    """Yield a transaction-scoped auth session for FastAPI dependency injection."""
    with get_auth_session_factory()() as session:
        yield session


def set_tenant_context(session: Session, tenant_id: UUID) -> None:
    """Set the authenticated tenant for the current transaction, as required by RLS.

    Call this with tenant identity derived from verified authentication, before any
    tenant-scoped query. PostgreSQL's transaction-local setting clears on commit/rollback.
    """
    session.execute(
        text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )


def set_authenticated_user_context(session: Session, account_id: UUID) -> None:
    """Set transaction-local account context from a server-validated session only.

    Callers must pass the account identifier returned by the auth session store,
    never a request field. PostgreSQL custom settings remain caller-settable by
    arbitrary SQL under the runtime role; this is an application boundary, not
    protection against SQL injection or process compromise.
    """
    session.execute(
        text("SELECT set_config('app.user_id', :account_id, true)"),
        {"account_id": str(account_id)},
    )


def check_database_connection() -> bool:
    """Return whether PostgreSQL accepts a minimal query."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return False
    return True


def check_control_database_connection() -> bool:
    """Return whether the control-plane database accepts a minimal query."""
    try:
        with get_control_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        return False
    return True
