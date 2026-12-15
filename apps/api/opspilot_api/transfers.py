"""Asset accountability transfer API.

Every route requires a verified session. Unsafe methods additionally
require a trusted Origin and the session-bound CSRF token. Listing requires
``inventory.read``; initiating, completing and cancelling a transfer
requires ``inventory.manage``. The store validates the destination
custodian (an active member of this organisation) and destination site
(active, this organisation) before any change, and completion re-validates
everything against the locked asset row in the same transaction.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field, field_validator

from .dependencies import (
    RequiredPrincipalDep,
    SettingsDep,
    get_transfers_store,
    require_csrf,
)
from .transfers_store import TransferRecord, TransfersStore

router = APIRouter(tags=["transfers"])


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class TransferCreate(BaseModel):
    # Omit a field to keep the current custodian/site; send null explicitly
    # to clear it. At least one resulting value must differ (store-enforced).
    to_custodian_member_id: UUID | None = None
    to_site_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("notes")
    @classmethod
    def _notes(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class TransferResponse(BaseModel):
    id: str
    organisation_id: str
    asset_id: str
    from_custodian_member_id: str | None
    to_custodian_member_id: str | None
    from_custodian_label: str | None
    to_custodian_label: str | None
    from_site_id: str | None
    to_site_id: str | None
    from_site_label: str | None
    to_site_label: str | None
    status: str
    notes: str | None
    initiated_by_member_id: str
    initiated_by_label: str | None
    completed_by_member_id: str | None
    completed_by_label: str | None
    cancelled_by_member_id: str | None
    cancelled_by_label: str | None
    created_at: datetime
    completed_at: datetime | None
    cancelled_at: datetime | None


class TransferListResponse(BaseModel):
    items: list[TransferResponse]


def _transfer_response(record: TransferRecord) -> TransferResponse:
    return TransferResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        asset_id=str(record.asset_id),
        from_custodian_member_id=str(record.from_custodian_member_id)
        if record.from_custodian_member_id is not None
        else None,
        to_custodian_member_id=str(record.to_custodian_member_id)
        if record.to_custodian_member_id is not None
        else None,
        from_custodian_label=record.from_custodian_label,
        to_custodian_label=record.to_custodian_label,
        from_site_id=str(record.from_site_id) if record.from_site_id is not None else None,
        to_site_id=str(record.to_site_id) if record.to_site_id is not None else None,
        from_site_label=record.from_site_label,
        to_site_label=record.to_site_label,
        status=record.status,
        notes=record.notes,
        initiated_by_member_id=str(record.initiated_by_member_id),
        initiated_by_label=record.initiated_by_label,
        completed_by_member_id=str(record.completed_by_member_id)
        if record.completed_by_member_id is not None
        else None,
        completed_by_label=record.completed_by_label,
        cancelled_by_member_id=str(record.cancelled_by_member_id)
        if record.cancelled_by_member_id is not None
        else None,
        cancelled_by_label=record.cancelled_by_label,
        created_at=record.created_at,
        completed_at=record.completed_at,
        cancelled_at=record.cancelled_at,
    )


TransfersStoreDep = Annotated[TransfersStore, Depends(get_transfers_store)]


@router.get(
    "/organisations/{organisation_id}/assets/{asset_id}/transfers",
    response_model=TransferListResponse,
)
def list_transfers(
    organisation_id: UUID,
    asset_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: TransfersStoreDep,
) -> TransferListResponse:
    response.headers["Cache-Control"] = "no-store"
    records = store.list_transfers(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        asset_id=asset_id,
    )
    return TransferListResponse(items=[_transfer_response(r) for r in records])


@router.post(
    "/organisations/{organisation_id}/assets/{asset_id}/transfers",
    response_model=TransferResponse,
    status_code=status.HTTP_201_CREATED,
)
def initiate_transfer(
    organisation_id: UUID,
    asset_id: UUID,
    payload: TransferCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: TransfersStoreDep,
) -> TransferResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    provided = payload.model_fields_set
    record = store.initiate_transfer(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        asset_id=asset_id,
        to_custodian_member_id=payload.to_custodian_member_id,
        to_custodian_provided="to_custodian_member_id" in provided,
        to_site_id=payload.to_site_id,
        to_site_provided="to_site_id" in provided,
        notes=payload.notes,
    )
    return _transfer_response(record)


@router.post(
    "/organisations/{organisation_id}/assets/{asset_id}/transfers/{transfer_id}/complete",
    response_model=TransferResponse,
)
def complete_transfer(
    organisation_id: UUID,
    asset_id: UUID,
    transfer_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: TransfersStoreDep,
) -> TransferResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.complete_transfer(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        asset_id=asset_id,
        transfer_id=transfer_id,
    )
    return _transfer_response(record)


@router.post(
    "/organisations/{organisation_id}/assets/{asset_id}/transfers/{transfer_id}/cancel",
    response_model=TransferResponse,
)
def cancel_transfer(
    organisation_id: UUID,
    asset_id: UUID,
    transfer_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: TransfersStoreDep,
) -> TransferResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.cancel_transfer(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        asset_id=asset_id,
        transfer_id=transfer_id,
    )
    return _transfer_response(record)
