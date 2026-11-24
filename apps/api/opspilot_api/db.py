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


def get_session_factory() -> sessionmaker[Session]:
    """Provide a typed session factory for future domain repositories."""
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db_session() -> Generator[Session, None, None]:
    """Yield a transaction-scoped session for FastAPI dependency injection."""
    with get_session_factory()() as session:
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


def check_database_connection() -> bool:
    """Return whether PostgreSQL accepts a minimal query."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return False
    return True

