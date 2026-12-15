"""Organisation-scoped member administration API.

Every route requires a verified session. Unsafe methods additionally
require a trusted Origin and the session-bound CSRF token. Tenant context
is never read from the request body or a header: routes pass the path
organisation selector to the store, which validates membership and the
named permission before setting transaction-local tenant context. Role
scope rules (admins manage only member/viewer, nobody edits themselves,
the last owner is protected) are enforced server-side in the store.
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
    get_members_store,
    require_csrf,
)
from .members_store import (
    MemberPage,
    MemberRecord,
    MembersStore,
    OrganisationRecord,
)

router = APIRouter(tags=["members"])

MemberRole = Literal["owner", "admin", "member", "viewer"]
MemberStatus = Literal["active", "invited", "suspended", "removed"]


def _strip_required(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("must not be blank")
    return stripped


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class OrganisationUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _strip_required(value)


class MemberCreate(BaseModel):
    identity_subject: str = Field(min_length=1, max_length=255)
    email: str = Field(min_length=1, max_length=320)
    display_name: str | None = Field(default=None, max_length=160)
    role: MemberRole = "member"

    @field_validator("identity_subject", "email")
    @classmethod
    def _required(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class MemberUpdate(BaseModel):
    role: MemberRole | None = None
    status: MemberStatus | None = None
    display_name: str | None = Field(default=None, max_length=160)
    email: str | None = Field(default=None, min_length=1, max_length=320)

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str | None) -> str | None:
        return _strip_optional(value)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value)


class OrganisationResponse(BaseModel):
    id: str
    name: str
    slug: str
    status: str
    created_at: datetime
    updated_at: datetime
    role: str
    permissions: list[str]


class MemberResponse(BaseModel):
    id: str
    organisation_id: str
    email: str
    display_name: str | None
    role: str
    status: str
    linked: bool
    is_self: bool
    created_at: datetime
    updated_at: datetime


class MemberListResponse(BaseModel):
    items: list[MemberResponse]
    total: int
    limit: int
    offset: int


def _organisation_response(record: OrganisationRecord) -> OrganisationResponse:
    return OrganisationResponse(
        id=str(record.id),
        name=record.name,
        slug=record.slug,
        status=record.status,
        created_at=record.created_at,
        updated_at=record.updated_at,
        role=record.role,
        permissions=list(record.permissions),
    )


def _member_response(record: MemberRecord) -> MemberResponse:
    return MemberResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        email=record.email,
        display_name=record.display_name,
        role=record.role,
        status=record.status,
        linked=record.linked,
        is_self=record.is_self,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


MembersStoreDep = Annotated[MembersStore, Depends(get_members_store)]


@router.get(
    "/organisations/{organisation_id}/organisation",
    response_model=OrganisationResponse,
)
def get_organisation(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: MembersStoreDep,
) -> OrganisationResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_organisation(
        account_id=principal.account_id,
        organisation_id=organisation_id,
    )
    return _organisation_response(record)


@router.patch(
    "/organisations/{organisation_id}/organisation",
    response_model=OrganisationResponse,
)
def update_organisation(
    organisation_id: UUID,
    payload: OrganisationUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: MembersStoreDep,
) -> OrganisationResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.update_organisation(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        name=payload.name,
    )
    return _organisation_response(record)


@router.get(
    "/organisations/{organisation_id}/members",
    response_model=MemberListResponse,
)
def list_members(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: MembersStoreDep,
    status_filter: Annotated[MemberStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MemberListResponse:
    response.headers["Cache-Control"] = "no-store"
    page: MemberPage = store.list_members(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return MemberListResponse(
        items=[_member_response(record) for record in page.items],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/organisations/{organisation_id}/members",
    response_model=MemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_member(
    organisation_id: UUID,
    payload: MemberCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: MembersStoreDep,
) -> MemberResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.create_member(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        identity_subject=payload.identity_subject,
        email=payload.email,
        display_name=payload.display_name,
        role=payload.role,
    )
    return _member_response(record)


@router.patch(
    "/organisations/{organisation_id}/members/{member_id}",
    response_model=MemberResponse,
)
def update_member(
    organisation_id: UUID,
    member_id: UUID,
    payload: MemberUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: MembersStoreDep,
) -> MemberResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    provided = payload.model_fields_set
    record = store.update_member(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        member_id=member_id,
        role=payload.role if "role" in provided else None,
        status=payload.status if "status" in provided else None,
        display_name=payload.display_name if "display_name" in provided else None,
        email=payload.email if "email" in provided else None,
    )
    return _member_response(record)
