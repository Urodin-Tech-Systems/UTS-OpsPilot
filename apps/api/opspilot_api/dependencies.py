"""FastAPI dependencies for authentication, CSRF, and tenant stores."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.exc import SQLAlchemyError

from .audit_store import AuditStore
from .auth_store import AuthStore
from .config import Settings, get_settings
from .db import get_auth_session_factory, get_session_factory
from .email.store import EmailStore
from .incidents_store import IncidentsStore
from .integrations_store import IntegrationsStore
from .inventory_store import InventoryStore
from .members_store import MembersStore
from .notifications_store import NotificationsStore
from .oidc import OidcConfigurationError, OidcProvider
from .onboarding_store import OnboardingStore
from .reports_store import ReportsStore
from .scheduled_reports_store import ScheduledReportsStore
from .security import (
    decode_session_token,
    derive_csrf_token,
    hash_session_token,
    is_trusted_origin,
    verify_csrf_token,
)
from .services_store import ServicesStore
from .tenant_routing import get_tenant_resolver
from .tenant_store import TenantStore
from .transfers_store import TransfersStore

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class SessionPrincipal:
    """Verified server-side session data for the current request."""

    account_id: UUID
    session_id: UUID
    idle_expires_at: datetime
    absolute_expires_at: datetime
    session_token: bytes
    csrf_token: str


def get_auth_store() -> AuthStore:
    return AuthStore(get_auth_session_factory())


def get_tenant_store() -> TenantStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return TenantStore(tenant_resolver=get_tenant_resolver())
    return TenantStore(get_session_factory())


def get_inventory_store() -> InventoryStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return InventoryStore(tenant_resolver=get_tenant_resolver())
    return InventoryStore(get_session_factory())


def get_members_store() -> MembersStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return MembersStore(tenant_resolver=get_tenant_resolver())
    return MembersStore(get_session_factory())


def get_transfers_store() -> TransfersStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return TransfersStore(tenant_resolver=get_tenant_resolver())
    return TransfersStore(get_session_factory())


def get_audit_store() -> AuditStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return AuditStore(tenant_resolver=get_tenant_resolver())
    return AuditStore(get_session_factory())


def get_services_store() -> ServicesStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return ServicesStore(tenant_resolver=get_tenant_resolver())
    return ServicesStore(get_session_factory())


def get_incidents_store() -> IncidentsStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return IncidentsStore(tenant_resolver=get_tenant_resolver())
    return IncidentsStore(get_session_factory())


def get_notifications_store() -> NotificationsStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return NotificationsStore(tenant_resolver=get_tenant_resolver())
    return NotificationsStore(get_session_factory())


def get_integrations_store() -> IntegrationsStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return IntegrationsStore(tenant_resolver=get_tenant_resolver())
    return IntegrationsStore(get_session_factory())


def get_reports_store() -> ReportsStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return ReportsStore(tenant_resolver=get_tenant_resolver())
    return ReportsStore(get_session_factory())


def get_email_store() -> EmailStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return EmailStore(tenant_resolver=get_tenant_resolver())
    return EmailStore(get_session_factory())


def get_onboarding_store() -> OnboardingStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        return OnboardingStore(tenant_resolver=get_tenant_resolver())
    return OnboardingStore(get_session_factory())


def get_scheduled_reports_store() -> ScheduledReportsStore:
    if get_settings().tenant_isolation_mode == "per_tenant_database":
        resolver = get_tenant_resolver()
        return ScheduledReportsStore(
            tenant_resolver=resolver,
            email_store=EmailStore(tenant_resolver=resolver),
        )
    return ScheduledReportsStore(
        get_session_factory(), email_store=EmailStore(get_session_factory())
    )


def get_oidc_provider(request: Request) -> OidcProvider:
    provider = getattr(request.app.state, "oidc_provider", None)
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_NOT_CONFIGURED"},
        )
    return provider


SettingsDep = Annotated[Settings, Depends(get_settings)]
AuthStoreDep = Annotated[AuthStore, Depends(get_auth_store)]
TenantStoreDep = Annotated[TenantStore, Depends(get_tenant_store)]
OidcProviderDep = Annotated[OidcProvider, Depends(get_oidc_provider)]


def get_optional_principal(
    request: Request,
    settings: SettingsDep,
    auth_store: AuthStoreDep,
) -> SessionPrincipal | None:
    """Validate the session cookie against PostgreSQL; return None if absent/invalid."""
    cookie_value = request.cookies.get(settings.resolved_session_cookie_name)
    session_token = decode_session_token(cookie_value)
    if session_token is None:
        return None

    try:
        record = auth_store.validate_session(hash_session_token(session_token))
    except SQLAlchemyError:
        logger.warning("session_store_unavailable")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_UNAVAILABLE"},
        ) from None
    if record is None:
        return None

    secret = settings.session_csrf_secret
    if secret is None:
        logger.warning("csrf_secret_missing_for_live_session")
        return None

    return SessionPrincipal(
        account_id=record.account_id,
        session_id=record.session_id,
        idle_expires_at=record.idle_expires_at,
        absolute_expires_at=record.absolute_expires_at,
        session_token=session_token,
        csrf_token=derive_csrf_token(secret, session_token),
    )


OptionalPrincipalDep = Annotated[SessionPrincipal | None, Depends(get_optional_principal)]


def require_principal(principal: OptionalPrincipalDep) -> SessionPrincipal:
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHENTICATED"},
        )
    return principal


RequiredPrincipalDep = Annotated[SessionPrincipal, Depends(require_principal)]


def validate_origin(request: Request, settings: Settings) -> None:
    """Reject unsafe requests whose Origin is missing or not trusted."""
    if not is_trusted_origin(request.headers.get("origin"), settings.trusted_origin_set):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "CSRF_REJECTED"},
        )


def require_csrf(
    request: Request,
    principal: SessionPrincipal,
    settings: Settings,
) -> None:
    """Validate Origin and the session-bound CSRF token for unsafe methods."""
    validate_origin(request, settings)
    if settings.session_csrf_secret is None or not verify_csrf_token(
        settings.session_csrf_secret,
        principal.session_token,
        request.headers.get("x-csrf-token"),
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "CSRF_REJECTED"},
        )


__all__ = [
    "AuthStore",
    "AuthStoreDep",
    "AuditStore",
    "InventoryStore",
    "OidcConfigurationError",
    "OidcProviderDep",
    "OptionalPrincipalDep",
    "RequiredPrincipalDep",
    "SessionPrincipal",
    "SettingsDep",
    "ServicesStore",
    "TenantStoreDep",
    "get_auth_store",
    "get_email_store",
    "get_inventory_store",
    "get_incidents_store",
    "get_integrations_store",
    "get_oidc_provider",
    "get_onboarding_store",
    "get_scheduled_reports_store",
    "get_optional_principal",
    "get_services_store",
    "get_tenant_store",
    "require_csrf",
    "require_principal",
    "validate_origin",
]
