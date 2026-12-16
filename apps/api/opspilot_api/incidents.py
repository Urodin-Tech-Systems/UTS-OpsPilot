"""Incident Management API (MVP 2B).

Session-backed routes follow the inventory/services pattern: verified
session + CSRF on unsafe methods; the organisation id in the path is a
selector only and tenant context is established server-side by
``authorize_organisation`` inside the store. Monitoring-triggered
creation is available per monitoring event (idempotent).
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from .dependencies import (
    RequiredPrincipalDep,
    SettingsDep,
    get_incidents_store,
    require_csrf,
)
from .incidents_store import (
    IncidentActivityRecord,
    IncidentEventRecord,
    IncidentRecord,
    IncidentsStore,
)

router = APIRouter(tags=["incidents"])

Severity = Literal["low", "medium", "high", "critical"]
IncidentStatus = Literal["open", "acknowledged", "investigating", "resolved", "closed"]


def _strip_required(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("must not be blank")
    return stripped


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class IncidentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    severity: Severity
    service_id: UUID
    site_id: UUID | None = None
    asset_id: UUID | None = None
    assignee_member_id: UUID | None = None

    _title = field_validator("title")(_strip_required)

    @field_validator("description")
    @classmethod
    def _description(cls, value: str | None) -> str | None:
        return _optional_text(value)


class IncidentAssign(BaseModel):
    assignee_member_id: UUID | None = None


class IncidentSeverity(BaseModel):
    severity: Severity


class IncidentNote(BaseModel):
    note: str = Field(min_length=1, max_length=2000)

    _note = field_validator("note")(_strip_required)


class IncidentResolve(BaseModel):
    resolution_summary: str = Field(min_length=1, max_length=2000)

    _summary = field_validator("resolution_summary")(_strip_required)


class IncidentReopen(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str | None) -> str | None:
        return _optional_text(value)


class IncidentResponse(BaseModel):
    id: str
    organisation_id: str
    reference: str
    title: str
    description: str | None
    severity: str
    status: str
    service_id: str
    service_identifier: str | None
    service_name: str | None
    site_id: str | None
    site_name: str | None
    asset_id: str | None
    asset_name: str | None
    source: str
    triggering_event_id: str | None
    creator_member_id: str | None
    creator_label: str | None
    assignee_member_id: str | None
    assignee_label: str | None
    acknowledged_at: str | None
    resolved_at: str | None
    resolution_summary: str | None
    closed_at: str | None
    created_at: str
    updated_at: str
    event_count: int


class IncidentListResponse(BaseModel):
    items: list[IncidentResponse]
    total: int
    active_total: int
    high_total: int
    unassigned_total: int
    limit: int
    offset: int


class IncidentActivityResponse(BaseModel):
    id: str
    incident_id: str
    actor_member_id: str | None
    actor_label: str | None
    action: str
    note: str | None
    from_status: str | None
    to_status: str | None
    from_severity: str | None
    to_severity: str | None
    related_event_id: str | None
    created_at: str


class IncidentEventResponse(BaseModel):
    event_id: str
    source_event_id: str
    event_type: str
    severity: str
    message: str | None
    occurred_at: str
    received_at: str
    associated_at: str


class IncidentDetailResponse(IncidentResponse):
    activity: list[IncidentActivityResponse]
    events: list[IncidentEventResponse]


def _incident_response(record: IncidentRecord) -> IncidentResponse:
    return IncidentResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        reference=record.reference,
        title=record.title,
        description=record.description,
        severity=record.severity,
        status=record.status,
        service_id=str(record.service_id),
        service_identifier=record.service_identifier,
        service_name=record.service_name,
        site_id=str(record.site_id) if record.site_id else None,
        site_name=record.site_name,
        asset_id=str(record.asset_id) if record.asset_id else None,
        asset_name=record.asset_name,
        source=record.source,
        triggering_event_id=str(record.triggering_event_id) if record.triggering_event_id else None,
        creator_member_id=str(record.creator_member_id) if record.creator_member_id else None,
        creator_label=record.creator_label,
        assignee_member_id=str(record.assignee_member_id) if record.assignee_member_id else None,
        assignee_label=record.assignee_label,
        acknowledged_at=str(record.acknowledged_at) if record.acknowledged_at else None,
        resolved_at=str(record.resolved_at) if record.resolved_at else None,
        resolution_summary=record.resolution_summary,
        closed_at=str(record.closed_at) if record.closed_at else None,
        created_at=str(record.created_at),
        updated_at=str(record.updated_at),
        event_count=record.event_count,
    )


def _activity_response(item: IncidentActivityRecord) -> IncidentActivityResponse:
    return IncidentActivityResponse(
        id=str(item.id),
        incident_id=str(item.incident_id),
        actor_member_id=str(item.actor_member_id) if item.actor_member_id else None,
        actor_label=item.actor_label,
        action=item.action,
        note=item.note,
        from_status=item.from_status,
        to_status=item.to_status,
        from_severity=item.from_severity,
        to_severity=item.to_severity,
        related_event_id=str(item.related_event_id) if item.related_event_id else None,
        created_at=str(item.created_at),
    )


def _event_response(item: IncidentEventRecord) -> IncidentEventResponse:
    return IncidentEventResponse(
        event_id=str(item.event_id),
        source_event_id=item.source_event_id,
        event_type=item.event_type,
        severity=item.severity,
        message=item.message,
        occurred_at=str(item.occurred_at),
        received_at=str(item.received_at),
        associated_at=str(item.associated_at),
    )


IncidentsStoreDep = Annotated[IncidentsStore, Depends(get_incidents_store)]


@router.get("/organisations/{organisation_id}/incidents", response_model=IncidentListResponse)
def list_incidents(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: IncidentsStoreDep,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    severity: str | None = None,
    service_id: UUID | None = None,
    assignee_member_id: UUID | None = None,
    unassigned: bool = False,
    search: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IncidentListResponse:
    response.headers["Cache-Control"] = "no-store"
    page = store.list_incidents(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        status=status_filter,
        severity=severity,
        service_id=service_id,
        assignee_member_id=assignee_member_id,
        unassigned=unassigned,
        search=search,
        limit=limit,
        offset=offset,
    )
    return IncidentListResponse(
        items=[_incident_response(r) for r in page.items],
        total=page.total,
        active_total=page.active_total,
        high_total=page.high_total,
        unassigned_total=page.unassigned_total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/organisations/{organisation_id}/incidents",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_incident(
    organisation_id: UUID,
    payload: IncidentCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IncidentsStoreDep,
) -> IncidentResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.create_incident(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        title=payload.title,
        description=payload.description,
        severity=payload.severity,
        service_id=payload.service_id,
        site_id=payload.site_id,
        asset_id=payload.asset_id,
        assignee_member_id=payload.assignee_member_id,
    )
    return _incident_response(record)


@router.post(
    "/organisations/{organisation_id}/services/{service_id}/monitoring-events/{event_id}/incidents",
    response_model=IncidentResponse,
)
def create_incident_from_event(
    organisation_id: UUID,
    service_id: UUID,
    event_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IncidentsStoreDep,
) -> JSONResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record, created = store.create_incident_from_event(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        service_id=service_id,
        event_id=event_id,
    )
    return JSONResponse(
        status_code=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        content=_incident_response(record).model_dump(),
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "/organisations/{organisation_id}/incidents/{incident_id}",
    response_model=IncidentDetailResponse,
)
def get_incident(
    organisation_id: UUID,
    incident_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: IncidentsStoreDep,
) -> IncidentDetailResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_incident(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        incident_id=incident_id,
    )
    activity = store.list_activity(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        incident_id=incident_id,
    )
    events = store.list_incident_events(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        incident_id=incident_id,
    )
    base = _incident_response(record)
    return IncidentDetailResponse(
        **base.model_dump(),
        activity=[_activity_response(a) for a in activity],
        events=[_event_response(e) for e in events],
    )


def _action(
    organisation_id: UUID,
    incident_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    call,
) -> IncidentResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    return _incident_response(call())


@router.post(
    "/organisations/{organisation_id}/incidents/{incident_id}/acknowledge",
    response_model=IncidentResponse,
)
def acknowledge_incident(
    organisation_id: UUID, incident_id: UUID, request: Request, response: Response,
    settings: SettingsDep, principal: RequiredPrincipalDep, store: IncidentsStoreDep,
) -> IncidentResponse:
    return _action(
        organisation_id, incident_id, request, response, settings, principal,
        lambda: store.acknowledge(
            account_id=principal.account_id, organisation_id=organisation_id,
            incident_id=incident_id,
        ),
    )


@router.post(
    "/organisations/{organisation_id}/incidents/{incident_id}/start-investigation",
    response_model=IncidentResponse,
)
def start_investigation(
    organisation_id: UUID, incident_id: UUID, request: Request, response: Response,
    settings: SettingsDep, principal: RequiredPrincipalDep, store: IncidentsStoreDep,
) -> IncidentResponse:
    return _action(
        organisation_id, incident_id, request, response, settings, principal,
        lambda: store.start_investigation(
            account_id=principal.account_id, organisation_id=organisation_id,
            incident_id=incident_id,
        ),
    )


@router.post(
    "/organisations/{organisation_id}/incidents/{incident_id}/assign",
    response_model=IncidentResponse,
)
def assign_incident(
    organisation_id: UUID, incident_id: UUID, payload: IncidentAssign, request: Request,
    response: Response, settings: SettingsDep, principal: RequiredPrincipalDep,
    store: IncidentsStoreDep,
) -> IncidentResponse:
    return _action(
        organisation_id, incident_id, request, response, settings, principal,
        lambda: store.assign(
            account_id=principal.account_id, organisation_id=organisation_id,
            incident_id=incident_id, assignee_member_id=payload.assignee_member_id,
        ),
    )


@router.post(
    "/organisations/{organisation_id}/incidents/{incident_id}/severity",
    response_model=IncidentResponse,
)
def set_incident_severity(
    organisation_id: UUID, incident_id: UUID, payload: IncidentSeverity, request: Request,
    response: Response, settings: SettingsDep, principal: RequiredPrincipalDep,
    store: IncidentsStoreDep,
) -> IncidentResponse:
    return _action(
        organisation_id, incident_id, request, response, settings, principal,
        lambda: store.set_severity(
            account_id=principal.account_id, organisation_id=organisation_id,
            incident_id=incident_id, severity=payload.severity,
        ),
    )


@router.post(
    "/organisations/{organisation_id}/incidents/{incident_id}/resolve",
    response_model=IncidentResponse,
)
def resolve_incident(
    organisation_id: UUID, incident_id: UUID, payload: IncidentResolve, request: Request,
    response: Response, settings: SettingsDep, principal: RequiredPrincipalDep,
    store: IncidentsStoreDep,
) -> IncidentResponse:
    return _action(
        organisation_id, incident_id, request, response, settings, principal,
        lambda: store.resolve(
            account_id=principal.account_id, organisation_id=organisation_id,
            incident_id=incident_id, summary=payload.resolution_summary,
        ),
    )


@router.post(
    "/organisations/{organisation_id}/incidents/{incident_id}/reopen",
    response_model=IncidentResponse,
)
def reopen_incident(
    organisation_id: UUID, incident_id: UUID, payload: IncidentReopen, request: Request,
    response: Response, settings: SettingsDep, principal: RequiredPrincipalDep,
    store: IncidentsStoreDep,
) -> IncidentResponse:
    return _action(
        organisation_id, incident_id, request, response, settings, principal,
        lambda: store.reopen(
            account_id=principal.account_id, organisation_id=organisation_id,
            incident_id=incident_id, reason=payload.reason,
        ),
    )


@router.post(
    "/organisations/{organisation_id}/incidents/{incident_id}/close",
    response_model=IncidentResponse,
)
def close_incident(
    organisation_id: UUID, incident_id: UUID, request: Request, response: Response,
    settings: SettingsDep, principal: RequiredPrincipalDep, store: IncidentsStoreDep,
) -> IncidentResponse:
    return _action(
        organisation_id, incident_id, request, response, settings, principal,
        lambda: store.close(
            account_id=principal.account_id, organisation_id=organisation_id,
            incident_id=incident_id,
        ),
    )


@router.post(
    "/organisations/{organisation_id}/incidents/{incident_id}/notes",
    response_model=IncidentActivityResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_incident_note(
    organisation_id: UUID, incident_id: UUID, payload: IncidentNote, request: Request,
    response: Response, settings: SettingsDep, principal: RequiredPrincipalDep,
    store: IncidentsStoreDep,
) -> IncidentActivityResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    item = store.add_note(
        account_id=principal.account_id, organisation_id=organisation_id,
        incident_id=incident_id, note=payload.note,
    )
    return _activity_response(item)


__all__ = ["router"]
