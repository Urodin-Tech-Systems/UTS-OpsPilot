"""Service Registry and Monitoring Foundation API.

Session-backed routes follow the inventory pattern (verified session +
CSRF on unsafe methods; organisation id in the path is a selector only).
The ingestion route is deliberately separate: it is authenticated by a
per-source bearer token header, accepts no organisation selector, and is
not exposed through the browser proxy. Token plaintext is returned exactly
once (create/rotate responses) and never logged.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from .dependencies import (
    RequiredPrincipalDep,
    SettingsDep,
    get_services_store,
    require_csrf,
)
from .services_store import (
    CreatedSource,
    IngestionAuthError,
    MonitoringEventRecord,
    MonitoringSourceRecord,
    ServiceRecord,
    ServicesStore,
    ServicesValidationError,
)

router = APIRouter(tags=["services"])

Environment = Literal["production", "staging", "development"]
Criticality = Literal["critical", "high", "medium", "low"]
EventType = Literal["alert", "heartbeat", "status_change"]
Severity = Literal["ok", "warning", "critical"]

MAX_INGESTION_BODY_BYTES = 16_384
INGESTION_TOKEN_HEADER = "x-opspilot-ingestion-token"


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


class ServiceCreate(BaseModel):
    identifier: str = Field(min_length=2, max_length=63)
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    category: str = Field(min_length=1, max_length=80)
    environment: Environment
    criticality: Criticality
    owner_member_id: UUID | None = None
    primary_site_id: UUID | None = None
    asset_ids: list[UUID] = Field(default_factory=list, max_length=100)

    _name = field_validator("name", "category")(_strip_required)

    @field_validator("description")
    @classmethod
    def _description(cls, value: str | None) -> str | None:
        return _optional_text(value)


class ServiceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    category: str | None = Field(default=None, min_length=1, max_length=80)
    environment: Environment | None = None
    criticality: Criticality | None = None
    owner_member_id: UUID | None = None
    primary_site_id: UUID | None = None
    asset_ids: list[UUID] | None = Field(default=None, max_length=100)

    @field_validator("name", "category")
    @classmethod
    def _required(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required(value)

    @field_validator("description")
    @classmethod
    def _description(cls, value: str | None) -> str | None:
        return _optional_text(value)


class ServiceAssetsReplace(BaseModel):
    asset_ids: list[UUID] = Field(default_factory=list, max_length=100)


class ServiceResponse(BaseModel):
    id: str
    organisation_id: str
    identifier: str
    name: str
    description: str | None
    category: str
    environment: str
    criticality: str
    owner_member_id: str | None
    owner_label: str | None
    primary_site_id: str | None
    primary_site_name: str | None
    status: str
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    asset_ids: list[str]
    asset_count: int
    health_status: str
    last_severity: str | None
    last_event_type: str | None
    last_occurred_at: datetime | None
    last_received_at: datetime | None
    event_count: int


class ServiceListResponse(BaseModel):
    items: list[ServiceResponse]
    total: int
    limit: int
    offset: int


class MonitoringSourceCreate(BaseModel):
    label: str = Field(min_length=1, max_length=80)

    _label = field_validator("label")(_strip_required)


class MonitoringSourceResponse(BaseModel):
    id: str
    organisation_id: str
    service_id: str
    label: str
    status: str
    created_at: datetime
    updated_at: datetime
    last_used_at: datetime | None


class MonitoringSourceCreatedResponse(MonitoringSourceResponse):
    token: str


class MonitoringEventResponse(BaseModel):
    id: str
    organisation_id: str
    service_id: str
    asset_id: str | None
    source_id: str
    source_event_id: str
    event_type: str
    severity: str
    message: str | None
    occurred_at: datetime
    received_at: datetime


class IngestionEventResponse(MonitoringEventResponse):
    # True when (service_id, source_id, source_event_id) was already
    # recorded: the stored event is returned unchanged and nothing was
    # written twice. Senders can treat both outcomes as accepted (202).
    duplicate: bool


class MonitoringEventListResponse(BaseModel):
    items: list[MonitoringEventResponse]
    total: int
    limit: int
    offset: int


class IngestionPayload(BaseModel):
    source_event_id: str = Field(min_length=1, max_length=128)
    event_type: EventType
    severity: Severity
    occurred_at: datetime
    message: str | None = Field(default=None, max_length=1000)
    asset_id: UUID | None = None

    @field_validator("source_event_id")
    @classmethod
    def _source_event(cls, value: str) -> str:
        return _strip_required(value)


def _service_response(record: ServiceRecord) -> ServiceResponse:
    return ServiceResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        identifier=record.identifier,
        name=record.name,
        description=record.description,
        category=record.category,
        environment=record.environment,
        criticality=record.criticality,
        owner_member_id=str(record.owner_member_id) if record.owner_member_id else None,
        owner_label=record.owner_label,
        primary_site_id=str(record.primary_site_id) if record.primary_site_id else None,
        primary_site_name=record.primary_site_name,
        status=record.status,
        archived_at=record.archived_at,
        created_at=record.created_at,
        updated_at=record.updated_at,
        asset_ids=[str(a) for a in record.asset_ids],
        asset_count=record.asset_count,
        health_status=record.health_status,
        last_severity=record.last_severity,
        last_event_type=record.last_event_type,
        last_occurred_at=record.last_occurred_at,
        last_received_at=record.last_received_at,
        event_count=record.event_count,
    )


def _source_response(source: MonitoringSourceRecord) -> MonitoringSourceResponse:
    return MonitoringSourceResponse(
        id=str(source.id),
        organisation_id=str(source.organisation_id),
        service_id=str(source.service_id),
        label=source.label,
        status=source.status,
        created_at=source.created_at,
        updated_at=source.updated_at,
        last_used_at=source.last_used_at,
    )


def _created_response(created: CreatedSource) -> MonitoringSourceCreatedResponse:
    base = _source_response(created.source)
    return MonitoringSourceCreatedResponse(**base.model_dump(), token=created.token)


def _event_response(event: MonitoringEventRecord) -> MonitoringEventResponse:
    return MonitoringEventResponse(
        id=str(event.id),
        organisation_id=str(event.organisation_id),
        service_id=str(event.service_id),
        asset_id=str(event.asset_id) if event.asset_id else None,
        source_id=str(event.source_id),
        source_event_id=event.source_event_id,
        event_type=event.event_type,
        severity=event.severity,
        message=event.message,
        occurred_at=event.occurred_at,
        received_at=event.received_at,
    )


ServicesStoreDep = Annotated[ServicesStore, Depends(get_services_store)]


@router.get("/organisations/{organisation_id}/services", response_model=ServiceListResponse)
def list_services(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    environment: str | None = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ServiceListResponse:
    response.headers["Cache-Control"] = "no-store"
    page = store.list_services(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        status=status_filter,
        environment=environment,
        search=search,
        limit=limit,
        offset=offset,
    )
    return ServiceListResponse(
        items=[_service_response(r) for r in page.items],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/organisations/{organisation_id}/services",
    response_model=ServiceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_service(
    organisation_id: UUID,
    payload: ServiceCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
) -> ServiceResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.create_service(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        identifier=payload.identifier,
        name=payload.name,
        description=payload.description,
        category=payload.category,
        environment=payload.environment,
        criticality=payload.criticality,
        owner_member_id=payload.owner_member_id,
        primary_site_id=payload.primary_site_id,
        asset_ids=payload.asset_ids,
    )
    return _service_response(record)


@router.get(
    "/organisations/{organisation_id}/services/{service_id}", response_model=ServiceResponse
)
def get_service(
    organisation_id: UUID,
    service_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
) -> ServiceResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_service(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        service_id=service_id,
    )
    return _service_response(record)


@router.patch(
    "/organisations/{organisation_id}/services/{service_id}", response_model=ServiceResponse
)
def update_service(
    organisation_id: UUID,
    service_id: UUID,
    payload: ServiceUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
) -> ServiceResponse:
    require_csrf(request, principal, settings)
    if not payload.model_fields_set:
        raise ServicesValidationError("empty_update")
    response.headers["Cache-Control"] = "no-store"
    record = store.update_service(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        service_id=service_id,
        name=payload.name,
        description=payload.description,
        description_provided="description" in payload.model_fields_set,
        category=payload.category,
        environment=payload.environment,
        criticality=payload.criticality,
        owner_member_id=payload.owner_member_id,
        owner_provided="owner_member_id" in payload.model_fields_set,
        primary_site_id=payload.primary_site_id,
        site_provided="primary_site_id" in payload.model_fields_set,
        asset_ids=payload.asset_ids,
    )
    return _service_response(record)


@router.post(
    "/organisations/{organisation_id}/services/{service_id}/archive", response_model=ServiceResponse
)
def archive_service(
    organisation_id: UUID,
    service_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
) -> ServiceResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    return _service_response(
        store.archive_service(
            account_id=principal.account_id, organisation_id=organisation_id, service_id=service_id
        )
    )


@router.post(
    "/organisations/{organisation_id}/services/{service_id}/restore", response_model=ServiceResponse
)
def restore_service(
    organisation_id: UUID,
    service_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
) -> ServiceResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    return _service_response(
        store.restore_service(
            account_id=principal.account_id, organisation_id=organisation_id, service_id=service_id
        )
    )


@router.post(
    "/organisations/{organisation_id}/services/{service_id}/assets", response_model=ServiceResponse
)
def replace_service_assets(
    organisation_id: UUID,
    service_id: UUID,
    payload: ServiceAssetsReplace,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
) -> ServiceResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.update_service(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        service_id=service_id,
        asset_ids=payload.asset_ids,
    )
    return _service_response(record)


@router.get(
    "/organisations/{organisation_id}/services/{service_id}/monitoring-events",
    response_model=MonitoringEventListResponse,
)
def list_monitoring_events(
    organisation_id: UUID,
    service_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MonitoringEventListResponse:
    response.headers["Cache-Control"] = "no-store"
    items, total = store.list_events(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        service_id=service_id,
        limit=limit,
        offset=offset,
    )
    return MonitoringEventListResponse(
        items=[_event_response(e) for e in items], total=total, limit=limit, offset=offset
    )


@router.get(
    "/organisations/{organisation_id}/services/{service_id}/ingestion-sources",
    response_model=list[MonitoringSourceResponse],
)
def list_ingestion_sources(
    organisation_id: UUID,
    service_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
) -> list[MonitoringSourceResponse]:
    response.headers["Cache-Control"] = "no-store"
    sources = store.list_sources(
        account_id=principal.account_id, organisation_id=organisation_id, service_id=service_id
    )
    return [_source_response(s) for s in sources]


@router.post(
    "/organisations/{organisation_id}/services/{service_id}/ingestion-sources",
    response_model=MonitoringSourceCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_ingestion_source(
    organisation_id: UUID,
    service_id: UUID,
    payload: MonitoringSourceCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
) -> MonitoringSourceCreatedResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    created = store.create_source(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        service_id=service_id,
        label=payload.label,
    )
    return _created_response(created)


@router.post(
    "/organisations/{organisation_id}/services/{service_id}/ingestion-sources/{source_id}/rotate",
    response_model=MonitoringSourceCreatedResponse,
)
def rotate_ingestion_source(
    organisation_id: UUID,
    service_id: UUID,
    source_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
) -> MonitoringSourceCreatedResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    created = store.rotate_source(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        service_id=service_id,
        source_id=source_id,
    )
    return _created_response(created)


@router.post(
    "/organisations/{organisation_id}/services/{service_id}/ingestion-sources/{source_id}/revoke",
    response_model=MonitoringSourceResponse,
)
def revoke_ingestion_source(
    organisation_id: UUID,
    service_id: UUID,
    source_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ServicesStoreDep,
) -> MonitoringSourceResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    source = store.revoke_source(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        service_id=service_id,
        source_id=source_id,
    )
    return _source_response(source)


# --------------------------------------------------------------- ingestion
# Token-authenticated, no session, no organisation selector: the URL
# identifies only the service; authority is the token, and routing to the
# tenant database happens server-side from the token hash.


@router.post(
    "/services/{service_id}/monitoring-events",
    response_model=IngestionEventResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest_monitoring_event(
    service_id: UUID,
    request: Request,
    store: ServicesStoreDep,
) -> IngestionEventResponse:
    body = await request.body()
    if len(body) > MAX_INGESTION_BODY_BYTES:
        return JSONResponse(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            content={"detail": {"code": "PAYLOAD_TOO_LARGE"}},
            headers={"Cache-Control": "no-store"},
        )
    try:
        payload = IngestionPayload.model_validate_json(body)
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": {"code": "VALIDATION_ERROR"}},
            headers={"Cache-Control": "no-store"},
        )
    token = request.headers.get(INGESTION_TOKEN_HEADER)
    try:
        result = store.ingest_event(
            token=token,
            expected_service_id=service_id,
            source_event_id=payload.source_event_id,
            event_type=payload.event_type,
            severity=payload.severity,
            occurred_at=payload.occurred_at,
            message=payload.message,
            asset_id=payload.asset_id,
        )
    except IngestionAuthError:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": {"code": "UNAUTHORIZED"}},
            headers={"Cache-Control": "no-store"},
        )
    event = _event_response(result.event)
    return IngestionEventResponse(**event.model_dump(), duplicate=result.duplicate)


__all__ = ["router", "RequestValidationError"]
