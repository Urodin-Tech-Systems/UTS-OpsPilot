"""Organisation-scoped Inventory Core API.

Every route requires a verified session. Unsafe methods additionally require a
trusted Origin and the session-bound CSRF token. Tenant context is never read
from the request body or a header: routes pass the path organisation selector to
the store, which validates membership and permission before setting the
transaction-local tenant context.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field, field_validator

from .dependencies import (
    RequiredPrincipalDep,
    SettingsDep,
    get_inventory_store,
    require_csrf,
)
from .inventory_store import (
    AssetPage,
    AssetRecord,
    InventoryStore,
    InventoryValidationError,
    SitePage,
    SiteRecord,
)

router = APIRouter(tags=["inventory"])

AssetType = Literal["server", "network", "storage", "endpoint", "other"]
AssetStatus = Literal["active", "maintenance"]
SiteStatus = Literal["active", "archived"]


def _strip_required(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("must not be blank")
    return stripped


class SiteCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    address: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("address")
    @classmethod
    def _address(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class SiteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    address: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value)

    @field_validator("address")
    @classmethod
    def _address(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class AssetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    asset_type: AssetType
    status: AssetStatus = "active"
    site_id: UUID | None = None
    hostname: str | None = Field(default=None, max_length=255)
    serial_number: str | None = Field(default=None, max_length=160)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("hostname", "serial_number")
    @classmethod
    def _optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class AssetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    asset_type: AssetType | None = None
    status: AssetStatus | None = None
    site_id: UUID | None = None
    hostname: str | None = Field(default=None, max_length=255)
    serial_number: str | None = Field(default=None, max_length=160)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value)

    @field_validator("hostname", "serial_number")
    @classmethod
    def _optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class SiteResponse(BaseModel):
    id: str
    organisation_id: str
    name: str
    address: str | None
    status: str
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AssetResponse(BaseModel):
    id: str
    organisation_id: str
    site_id: str | None
    name: str
    asset_type: str
    status: str
    hostname: str | None
    serial_number: str | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    custodian_member_id: str | None
    custodian_label: str | None


class SiteListResponse(BaseModel):
    items: list[SiteResponse]
    total: int
    limit: int
    offset: int


class AssetListResponse(BaseModel):
    items: list[AssetResponse]
    total: int
    limit: int
    offset: int


def _site_response(record: SiteRecord) -> SiteResponse:
    return SiteResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        name=record.name,
        address=record.address,
        status=record.status,
        archived_at=record.archived_at,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _asset_response(record: AssetRecord) -> AssetResponse:
    return AssetResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        site_id=str(record.site_id) if record.site_id is not None else None,
        name=record.name,
        asset_type=record.asset_type,
        status=record.status,
        hostname=record.hostname,
        serial_number=record.serial_number,
        archived_at=record.archived_at,
        created_at=record.created_at,
        updated_at=record.updated_at,
        custodian_member_id=str(record.custodian_member_id)
        if record.custodian_member_id is not None
        else None,
        custodian_label=record.custodian_label,
    )


InventoryStoreDep = Annotated[InventoryStore, Depends(get_inventory_store)]


@router.get(
    "/organisations/{organisation_id}/sites",
    response_model=SiteListResponse,
)
def list_sites(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
    status_filter: Annotated[SiteStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SiteListResponse:
    response.headers["Cache-Control"] = "no-store"
    page: SitePage = store.list_sites(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return SiteListResponse(
        items=[_site_response(record) for record in page.items],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/organisations/{organisation_id}/sites",
    response_model=SiteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_site(
    organisation_id: UUID,
    payload: SiteCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
) -> SiteResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.create_site(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        name=payload.name,
        address=payload.address,
    )
    return _site_response(record)


@router.get(
    "/organisations/{organisation_id}/sites/{site_id}",
    response_model=SiteResponse,
)
def get_site(
    organisation_id: UUID,
    site_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
) -> SiteResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_site(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        site_id=site_id,
    )
    return _site_response(record)


@router.patch(
    "/organisations/{organisation_id}/sites/{site_id}",
    response_model=SiteResponse,
)
def update_site(
    organisation_id: UUID,
    site_id: UUID,
    payload: SiteUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
) -> SiteResponse:
    require_csrf(request, principal, settings)
    # BE15-02: a PATCH with no fields must not bump updated_at or write a
    # misleading "updated" audit event for a change that did not happen.
    if not payload.model_fields_set:
        raise InventoryValidationError("empty_update")
    response.headers["Cache-Control"] = "no-store"
    record = store.update_site(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        site_id=site_id,
        name=payload.name,
        address=payload.address,
        address_provided="address" in payload.model_fields_set,
    )
    return _site_response(record)


@router.post(
    "/organisations/{organisation_id}/sites/{site_id}/archive",
    response_model=SiteResponse,
)
def archive_site(
    organisation_id: UUID,
    site_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
) -> SiteResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.archive_site(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        site_id=site_id,
    )
    return _site_response(record)


@router.post(
    "/organisations/{organisation_id}/sites/{site_id}/restore",
    response_model=SiteResponse,
)
def restore_site(
    organisation_id: UUID,
    site_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
) -> SiteResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.restore_site(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        site_id=site_id,
    )
    return _site_response(record)


@router.get(
    "/organisations/{organisation_id}/assets",
    response_model=AssetListResponse,
)
def list_assets(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
    status_filter: Annotated[AssetStatus | None, Query(alias="status")] = None,
    site_id: UUID | None = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AssetListResponse:
    response.headers["Cache-Control"] = "no-store"
    page: AssetPage = store.list_assets(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        status=status_filter,
        site_id=site_id,
        search=search,
        limit=limit,
        offset=offset,
    )
    return AssetListResponse(
        items=[_asset_response(record) for record in page.items],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/organisations/{organisation_id}/assets",
    response_model=AssetResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_asset(
    organisation_id: UUID,
    payload: AssetCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
) -> AssetResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.create_asset(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        name=payload.name,
        asset_type=payload.asset_type,
        status=payload.status,
        site_id=payload.site_id,
        hostname=payload.hostname,
        serial_number=payload.serial_number,
    )
    return _asset_response(record)


@router.get(
    "/organisations/{organisation_id}/assets/{asset_id}",
    response_model=AssetResponse,
)
def get_asset(
    organisation_id: UUID,
    asset_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
) -> AssetResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_asset(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        asset_id=asset_id,
    )
    return _asset_response(record)


@router.patch(
    "/organisations/{organisation_id}/assets/{asset_id}",
    response_model=AssetResponse,
)
def update_asset(
    organisation_id: UUID,
    asset_id: UUID,
    payload: AssetUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
) -> AssetResponse:
    require_csrf(request, principal, settings)
    # BE15-02: see update_site.
    if not payload.model_fields_set:
        raise InventoryValidationError("empty_update")
    response.headers["Cache-Control"] = "no-store"
    record = store.update_asset(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        asset_id=asset_id,
        name=payload.name,
        asset_type=payload.asset_type,
        status=payload.status,
        hostname=payload.hostname,
        hostname_provided="hostname" in payload.model_fields_set,
        serial_number=payload.serial_number,
        serial_number_provided="serial_number" in payload.model_fields_set,
        site_id=payload.site_id,
        site_id_provided="site_id" in payload.model_fields_set,
    )
    return _asset_response(record)


@router.post(
    "/organisations/{organisation_id}/assets/{asset_id}/archive",
    response_model=AssetResponse,
)
def archive_asset(
    organisation_id: UUID,
    asset_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
) -> AssetResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.archive_asset(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        asset_id=asset_id,
    )
    return _asset_response(record)


@router.post(
    "/organisations/{organisation_id}/assets/{asset_id}/restore",
    response_model=AssetResponse,
)
def restore_asset(
    organisation_id: UUID,
    asset_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: InventoryStoreDep,
) -> AssetResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.restore_asset(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        asset_id=asset_id,
    )
    return _asset_response(record)


__all__ = ["router"]
