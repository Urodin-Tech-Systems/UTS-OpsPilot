"""Authenticated account profile and organisation discovery endpoints."""

from __future__ import annotations

from datetime import datetime

import structlog
from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from .dependencies import RequiredPrincipalDep, TenantStoreDep

router = APIRouter(tags=["me"])
logger = structlog.get_logger(__name__)


class ProfileResponse(BaseModel):
    account_id: str
    authenticated: bool
    expires_at: datetime
    idle_expires_at: datetime


class OrganisationItem(BaseModel):
    id: str
    name: str
    slug: str
    role: str


class OrganisationListResponse(BaseModel):
    items: list[OrganisationItem]


@router.get("/me", response_model=ProfileResponse)
def me(principal: RequiredPrincipalDep, response: Response) -> ProfileResponse:
    """Return safe profile metadata for the verified account only."""
    response.headers["Cache-Control"] = "no-store"
    return ProfileResponse(
        account_id=str(principal.account_id),
        authenticated=True,
        expires_at=principal.absolute_expires_at,
        idle_expires_at=principal.idle_expires_at,
    )


@router.get("/me/organisations", response_model=OrganisationListResponse)
def my_organisations(
    principal: RequiredPrincipalDep,
    tenant_store: TenantStoreDep,
    response: Response,
) -> OrganisationListResponse:
    """Return only organisations reachable through the account's active memberships."""
    response.headers["Cache-Control"] = "no-store"
    try:
        memberships = tenant_store.list_active_organisations(principal.account_id)
    except SQLAlchemyError:
        logger.warning("tenant_membership_lookup_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "TENANT_UNAVAILABLE"},
        ) from None

    return OrganisationListResponse(
        items=[
            OrganisationItem(
                id=str(membership.organisation_id),
                name=membership.name,
                slug=membership.slug,
                role=membership.role,
            )
            for membership in memberships
        ]
    )


__all__ = ["router"]
