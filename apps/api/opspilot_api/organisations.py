"""Tenant-scoped organisation inventory access endpoints."""

from __future__ import annotations

from uuid import UUID

import structlog
from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from .dependencies import RequiredPrincipalDep, TenantStoreDep

router = APIRouter(tags=["organisations"])
logger = structlog.get_logger(__name__)


class InventoryAccessResponse(BaseModel):
    organisation_id: str
    name: str
    slug: str
    role: str
    permissions: list[str]


@router.get(
    "/organisations/{organisation_id}/inventory/access",
    response_model=InventoryAccessResponse,
)
def inventory_access(
    organisation_id: UUID,
    principal: RequiredPrincipalDep,
    tenant_store: TenantStoreDep,
    response: Response,
) -> InventoryAccessResponse:
    """Return the validated tenant's inventory access metadata only."""
    response.headers["Cache-Control"] = "no-store"
    try:
        access = tenant_store.get_inventory_access(
            account_id=principal.account_id,
            organisation_id=organisation_id,
        )
    except SQLAlchemyError:
        logger.warning("inventory_access_lookup_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "TENANT_UNAVAILABLE"},
        ) from None

    return InventoryAccessResponse(
        organisation_id=str(access.organisation_id),
        name=access.name,
        slug=access.slug,
        role=access.role,
        permissions=list(access.permissions),
    )


class ServicesAccessResponse(BaseModel):
    organisation_id: str
    name: str
    slug: str
    role: str
    permissions: list[str]


@router.get(
    "/organisations/{organisation_id}/services/access",
    response_model=ServicesAccessResponse,
)
def services_access(
    organisation_id: UUID,
    principal: RequiredPrincipalDep,
    tenant_store: TenantStoreDep,
    response: Response,
) -> ServicesAccessResponse:
    """Return the validated tenant's services access metadata only."""
    response.headers["Cache-Control"] = "no-store"
    try:
        access = tenant_store.get_services_access(
            account_id=principal.account_id,
            organisation_id=organisation_id,
        )
    except SQLAlchemyError:
        logger.warning("services_access_lookup_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "TENANT_UNAVAILABLE"},
        ) from None

    return ServicesAccessResponse(
        organisation_id=str(access.organisation_id),
        name=access.name,
        slug=access.slug,
        role=access.role,
        permissions=list(access.permissions),
    )


class IncidentsAccessResponse(BaseModel):
    organisation_id: str
    name: str
    slug: str
    role: str
    permissions: list[str]


@router.get(
    "/organisations/{organisation_id}/incidents/access",
    response_model=IncidentsAccessResponse,
)
def incidents_access(
    organisation_id: UUID,
    principal: RequiredPrincipalDep,
    tenant_store: TenantStoreDep,
    response: Response,
) -> IncidentsAccessResponse:
    """Return the validated tenant's incidents access metadata only."""
    response.headers["Cache-Control"] = "no-store"
    try:
        access = tenant_store.get_incidents_access(
            account_id=principal.account_id,
            organisation_id=organisation_id,
        )
    except SQLAlchemyError:
        logger.warning("incidents_access_lookup_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "TENANT_UNAVAILABLE"},
        ) from None

    return IncidentsAccessResponse(
        organisation_id=str(access.organisation_id),
        name=access.name,
        slug=access.slug,
        role=access.role,
        permissions=list(access.permissions),
    )


class NotificationsAccessResponse(BaseModel):
    organisation_id: str
    name: str
    slug: str
    role: str
    permissions: list[str]


@router.get(
    "/organisations/{organisation_id}/notifications/access",
    response_model=NotificationsAccessResponse,
)
def notifications_access(
    organisation_id: UUID,
    principal: RequiredPrincipalDep,
    tenant_store: TenantStoreDep,
    response: Response,
) -> NotificationsAccessResponse:
    """Return the validated tenant's notifications access metadata only."""
    response.headers["Cache-Control"] = "no-store"
    try:
        access = tenant_store.get_notifications_access(
            account_id=principal.account_id,
            organisation_id=organisation_id,
        )
    except SQLAlchemyError:
        logger.warning("notifications_access_lookup_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "TENANT_UNAVAILABLE"},
        ) from None

    return NotificationsAccessResponse(
        organisation_id=str(access.organisation_id),
        name=access.name,
        slug=access.slug,
        role=access.role,
        permissions=list(access.permissions),
    )


class ReportsAccessResponse(BaseModel):
    organisation_id: str
    name: str
    slug: str
    role: str
    permissions: list[str]


@router.get(
    "/organisations/{organisation_id}/reports/access",
    response_model=ReportsAccessResponse,
)
def reports_access(
    organisation_id: UUID,
    principal: RequiredPrincipalDep,
    tenant_store: TenantStoreDep,
    response: Response,
) -> ReportsAccessResponse:
    """Return the validated tenant's reports access metadata only."""
    response.headers["Cache-Control"] = "no-store"
    try:
        access = tenant_store.get_reports_access(
            account_id=principal.account_id,
            organisation_id=organisation_id,
        )
    except SQLAlchemyError:
        logger.warning("reports_access_lookup_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "TENANT_UNAVAILABLE"},
        ) from None

    return ReportsAccessResponse(
        organisation_id=str(access.organisation_id),
        name=access.name,
        slug=access.slug,
        role=access.role,
        permissions=list(access.permissions),
    )


class IntegrationsAccessResponse(BaseModel):
    organisation_id: str
    name: str
    slug: str
    role: str
    permissions: list[str]


@router.get(
    "/organisations/{organisation_id}/integrations/access",
    response_model=IntegrationsAccessResponse,
)
def integrations_access(
    organisation_id: UUID,
    principal: RequiredPrincipalDep,
    tenant_store: TenantStoreDep,
    response: Response,
) -> IntegrationsAccessResponse:
    """Return validated tenant integrations access metadata only."""
    response.headers["Cache-Control"] = "no-store"
    try:
        access = tenant_store.get_integrations_access(
            account_id=principal.account_id,
            organisation_id=organisation_id,
        )
    except SQLAlchemyError:
        logger.warning("integrations_access_lookup_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "TENANT_UNAVAILABLE"},
        ) from None
    return IntegrationsAccessResponse(
        organisation_id=str(access.organisation_id),
        name=access.name,
        slug=access.slug,
        role=access.role,
        permissions=list(access.permissions),
    )


@router.get(
    "/organisations/{organisation_id}/automations/access",
    response_model=IntegrationsAccessResponse,
)
def automations_access(
    organisation_id: UUID,
    principal: RequiredPrincipalDep,
    tenant_store: TenantStoreDep,
    response: Response,
) -> IntegrationsAccessResponse:
    """Return validated tenant automations access metadata only."""
    response.headers["Cache-Control"] = "no-store"
    try:
        access = tenant_store.get_automations_access(
            account_id=principal.account_id,
            organisation_id=organisation_id,
        )
    except SQLAlchemyError:
        logger.warning("automations_access_lookup_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "TENANT_UNAVAILABLE"},
        ) from None
    return IntegrationsAccessResponse(
        organisation_id=str(access.organisation_id),
        name=access.name,
        slug=access.slug,
        role=access.role,
        permissions=list(access.permissions),
    )


class EmailAccessResponse(BaseModel):
    organisation_id: str
    name: str
    slug: str
    role: str
    permissions: list[str]


@router.get(
    "/organisations/{organisation_id}/email/access",
    response_model=EmailAccessResponse,
)
def email_access(
    organisation_id: UUID,
    principal: RequiredPrincipalDep,
    tenant_store: TenantStoreDep,
    response: Response,
) -> EmailAccessResponse:
    """Return validated tenant email/operations access metadata only."""
    response.headers["Cache-Control"] = "no-store"
    try:
        access = tenant_store.get_email_access(
            account_id=principal.account_id,
            organisation_id=organisation_id,
        )
    except SQLAlchemyError:
        logger.warning("email_access_lookup_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "TENANT_UNAVAILABLE"},
        ) from None
    return EmailAccessResponse(
        organisation_id=str(access.organisation_id),
        name=access.name,
        slug=access.slug,
        role=access.role,
        permissions=list(access.permissions),
    )


__all__ = ["router"]
