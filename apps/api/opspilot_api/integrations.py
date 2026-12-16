"""Integrations & Automation API (MVP 2D).

Session-backed management routes follow the notifications pattern
(verified session + CSRF on unsafe methods; organisation id is a
selector only). The inbound webhook route is deliberately separate:
token/signature authenticated, no session, no organisation selector,
and not exposed through the browser proxy. Integration secrets are
returned exactly once (create/rotate) and never logged.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .dependencies import (
    RequiredPrincipalDep,
    SettingsDep,
    get_integrations_store,
    require_csrf,
)
from .integrations_store import (
    AutomationExecutionRecord,
    AutomationRuleRecord,
    CreatedIntegration,
    InboundDeliveryRecord,
    IntegrationAuthError,
    IntegrationRecord,
    IntegrationsStore,
    OutboundDeliveryRecord,
    _InboundRejected,
)

router = APIRouter(tags=["integrations"])

IntegrationType = Literal["inbound_webhook", "outbound_webhook"]
MAX_INBOUND_BODY_BYTES = 32_768
TOKEN_HEADER = "x-opspilot-integration-token"
SIGNATURE_HEADER = "x-opspilot-signature"
TIMESTAMP_HEADER = "x-opspilot-timestamp"


class IntegrationResponse(BaseModel):
    id: str
    organisation_id: str
    name: str
    description: str
    type: str
    status: str
    config: dict[str, Any]
    secret_hint: str | None
    has_secret: bool
    last_success_at: str | None
    last_failure_at: str | None
    last_error_code: str | None
    created_at: str
    updated_at: str


class CreatedIntegrationResponse(IntegrationResponse):
    secret: str | None


class IntegrationListResponse(BaseModel):
    items: list[IntegrationResponse]
    total: int
    limit: int
    offset: int


class IntegrationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    type: IntegrationType
    config: dict[str, Any] | None = None


class IntegrationUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    config: dict[str, Any] | None = None


class InboundDeliveryResponse(BaseModel):
    id: str
    integration_id: str
    provider_event_id: str
    status: str
    service_id: str | None
    incident_id: str | None
    monitoring_event_id: str | None
    error_code: str | None
    received_at: str
    processed_at: str | None


class OutboundDeliveryResponse(BaseModel):
    id: str
    integration_id: str
    event_type: str
    dedupe_key: str
    status: str
    attempts: int
    max_attempts: int
    next_attempt_at: str
    last_response_status: int | None
    last_error: str | None
    delivered_at: str | None
    lease_expires_at: str | None = None
    created_at: str
    updated_at: str


class InboundListResponse(BaseModel):
    items: list[InboundDeliveryResponse]
    total: int


class OutboundListResponse(BaseModel):
    items: list[OutboundDeliveryResponse]
    total: int


class ProcessDueResponse(BaseModel):
    attempted: int
    delivered: int
    failed: int
    dead: int


class RuleResponse(BaseModel):
    id: str
    organisation_id: str
    name: str
    description: str
    trigger_event_type: str
    conditions: dict[str, Any]
    action_type: str
    action_config: dict[str, Any]
    status: str
    created_at: str
    updated_at: str


class RuleListResponse(BaseModel):
    items: list[RuleResponse]
    total: int


class RuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    trigger_event_type: str = Field(min_length=1, max_length=64)
    conditions: dict[str, Any] | None = None
    action_type: str = Field(min_length=1, max_length=64)
    action_config: dict[str, Any] | None = None


class RuleUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    trigger_event_type: str | None = Field(default=None, max_length=64)
    conditions: dict[str, Any] | None = None
    action_type: str | None = Field(default=None, max_length=64)
    action_config: dict[str, Any] | None = None


class ExecutionResponse(BaseModel):
    id: str
    rule_id: str
    trigger_event_type: str
    trigger_ref: str
    status: str
    detail: str | None
    error_code: str | None
    incident_id: str | None
    executed_at: str


class ExecutionListResponse(BaseModel):
    items: list[ExecutionResponse]
    total: int


class InboundAcceptedResponse(BaseModel):
    delivery_id: str
    status: str
    incident_id: str | None
    monitoring_event_id: str | None


def _ts(value: datetime | None) -> str | None:
    return str(value) if value else None


def _integration_response(record: IntegrationRecord) -> IntegrationResponse:
    return IntegrationResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        name=record.name,
        description=record.description,
        type=record.type,
        status=record.status,
        config=record.config,
        secret_hint=record.secret_hint,
        has_secret=record.has_secret,
        last_success_at=_ts(record.last_success_at),
        last_failure_at=_ts(record.last_failure_at),
        last_error_code=record.last_error_code,
        created_at=str(record.created_at),
        updated_at=str(record.updated_at),
    )


def _created_response(created: CreatedIntegration) -> CreatedIntegrationResponse:
    base = _integration_response(created.record)
    return CreatedIntegrationResponse(**base.model_dump(), secret=created.secret)


def _inbound_response(record: InboundDeliveryRecord) -> InboundDeliveryResponse:
    return InboundDeliveryResponse(
        id=str(record.id),
        integration_id=str(record.integration_id),
        provider_event_id=record.provider_event_id,
        status=record.status,
        service_id=str(record.service_id) if record.service_id else None,
        incident_id=str(record.incident_id) if record.incident_id else None,
        monitoring_event_id=(
            str(record.monitoring_event_id) if record.monitoring_event_id else None
        ),
        error_code=record.error_code,
        received_at=str(record.received_at),
        processed_at=_ts(record.processed_at),
    )


def _outbound_response(record: OutboundDeliveryRecord) -> OutboundDeliveryResponse:
    return OutboundDeliveryResponse(
        id=str(record.id),
        integration_id=str(record.integration_id),
        event_type=record.event_type,
        dedupe_key=record.dedupe_key,
        status=record.status,
        attempts=record.attempts,
        max_attempts=record.max_attempts,
        next_attempt_at=str(record.next_attempt_at),
        last_response_status=record.last_response_status,
        last_error=record.last_error,
        delivered_at=_ts(record.delivered_at),
        lease_expires_at=_ts(record.lease_expires_at),
        created_at=str(record.created_at),
        updated_at=str(record.updated_at),
    )


def _rule_response(record: AutomationRuleRecord) -> RuleResponse:
    return RuleResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        name=record.name,
        description=record.description,
        trigger_event_type=record.trigger_event_type,
        conditions=record.conditions,
        action_type=record.action_type,
        action_config=record.action_config,
        status=record.status,
        created_at=str(record.created_at),
        updated_at=str(record.updated_at),
    )


def _execution_response(record: AutomationExecutionRecord) -> ExecutionResponse:
    return ExecutionResponse(
        id=str(record.id),
        rule_id=str(record.rule_id),
        trigger_event_type=record.trigger_event_type,
        trigger_ref=record.trigger_ref,
        status=record.status,
        detail=record.detail,
        error_code=record.error_code,
        incident_id=str(record.incident_id) if record.incident_id else None,
        executed_at=str(record.executed_at),
    )


IntegrationsStoreDep = Annotated[IntegrationsStore, Depends(get_integrations_store)]


# ------------------------------------------------------------- integrations
@router.get(
    "/organisations/{organisation_id}/integrations",
    response_model=IntegrationListResponse,
)
def list_integrations(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
    search: Annotated[str | None, Query(max_length=100)] = None,
    status_filter: Annotated[str | None, Query(max_length=20)] = None,
    type_filter: Annotated[str | None, Query(max_length=30)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IntegrationListResponse:
    response.headers["Cache-Control"] = "no-store"
    items, total = store.list_integrations(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        search=search,
        status=status_filter,
        type=type_filter,
        limit=limit,
        offset=offset,
    )
    return IntegrationListResponse(
        items=[_integration_response(r) for r in items], total=total, limit=limit, offset=offset
    )


@router.post(
    "/organisations/{organisation_id}/integrations",
    response_model=CreatedIntegrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_integration(
    organisation_id: UUID,
    payload: IntegrationCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> CreatedIntegrationResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    created = store.create_integration(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        name=payload.name,
        description=payload.description,
        type=payload.type,
        config=payload.config,
    )
    return _created_response(created)


@router.get(
    "/organisations/{organisation_id}/integrations/deliveries/inbound",
    response_model=InboundListResponse,
)
def list_inbound_deliveries(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
    integration_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InboundListResponse:
    response.headers["Cache-Control"] = "no-store"
    items, total = store.list_inbound_deliveries(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        integration_id=integration_id,
        limit=limit,
        offset=offset,
    )
    return InboundListResponse(items=[_inbound_response(r) for r in items], total=total)


@router.get(
    "/organisations/{organisation_id}/integrations/deliveries/outbound",
    response_model=OutboundListResponse,
)
def list_outbound_deliveries(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
    integration_id: UUID | None = None,
    status_filter: Annotated[str | None, Query(max_length=20)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OutboundListResponse:
    response.headers["Cache-Control"] = "no-store"
    items, total = store.list_outbound_deliveries(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        integration_id=integration_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return OutboundListResponse(items=[_outbound_response(r) for r in items], total=total)


@router.post(
    "/organisations/{organisation_id}/integrations/deliveries/outbound/process",
    response_model=ProcessDueResponse,
)
def process_outbound_deliveries(
    organisation_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> ProcessDueResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    summary = store.process_due_deliveries(
        account_id=principal.account_id, organisation_id=organisation_id
    )
    return ProcessDueResponse(**summary)


@router.post(
    "/organisations/{organisation_id}/integrations/deliveries/outbound/{delivery_id}/retry",
    response_model=OutboundDeliveryResponse,
)
def retry_outbound_delivery(
    organisation_id: UUID,
    delivery_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> OutboundDeliveryResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.retry_outbound_delivery(
        account_id=principal.account_id, organisation_id=organisation_id, delivery_id=delivery_id
    )
    return _outbound_response(record)


@router.get(
    "/organisations/{organisation_id}/integrations/{integration_id}",
    response_model=IntegrationResponse,
)
def get_integration(
    organisation_id: UUID,
    integration_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> IntegrationResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_integration(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        integration_id=integration_id,
    )
    return _integration_response(record)


@router.put(
    "/organisations/{organisation_id}/integrations/{integration_id}",
    response_model=IntegrationResponse,
)
def update_integration(
    organisation_id: UUID,
    integration_id: UUID,
    payload: IntegrationUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> IntegrationResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.update_integration(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        integration_id=integration_id,
        name=payload.name,
        description=payload.description,
        config=payload.config,
    )
    return _integration_response(record)


@router.post(
    "/organisations/{organisation_id}/integrations/{integration_id}/enable",
    response_model=IntegrationResponse,
)
def enable_integration(
    organisation_id: UUID,
    integration_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> IntegrationResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.set_integration_status(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        integration_id=integration_id,
        status="enabled",
    )
    return _integration_response(record)


@router.post(
    "/organisations/{organisation_id}/integrations/{integration_id}/disable",
    response_model=IntegrationResponse,
)
def disable_integration(
    organisation_id: UUID,
    integration_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> IntegrationResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.set_integration_status(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        integration_id=integration_id,
        status="disabled",
    )
    return _integration_response(record)


@router.post(
    "/organisations/{organisation_id}/integrations/{integration_id}/rotate-secret",
    response_model=CreatedIntegrationResponse,
)
def rotate_integration_secret(
    organisation_id: UUID,
    integration_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> CreatedIntegrationResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    created = store.rotate_integration_secret(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        integration_id=integration_id,
    )
    return _created_response(created)


# --------------------------------------------------------------- automations
@router.get(
    "/organisations/{organisation_id}/automations/executions",
    response_model=ExecutionListResponse,
)
def list_all_executions(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
    rule_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExecutionListResponse:
    response.headers["Cache-Control"] = "no-store"
    items, total = store.list_executions(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        rule_id=rule_id,
        limit=limit,
        offset=offset,
    )
    return ExecutionListResponse(items=[_execution_response(r) for r in items], total=total)


@router.get(
    "/organisations/{organisation_id}/automations",
    response_model=RuleListResponse,
)
def list_rules(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RuleListResponse:
    response.headers["Cache-Control"] = "no-store"
    items, total = store.list_rules(
        account_id=principal.account_id, organisation_id=organisation_id, limit=limit, offset=offset
    )
    return RuleListResponse(items=[_rule_response(r) for r in items], total=total)


@router.post(
    "/organisations/{organisation_id}/automations",
    response_model=RuleResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_rule(
    organisation_id: UUID,
    payload: RuleCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> RuleResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.create_rule(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        name=payload.name,
        description=payload.description,
        trigger_event_type=payload.trigger_event_type,
        conditions=payload.conditions,
        action_type=payload.action_type,
        action_config=payload.action_config,
    )
    return _rule_response(record)


@router.put(
    "/organisations/{organisation_id}/automations/{rule_id}",
    response_model=RuleResponse,
)
def update_rule(
    organisation_id: UUID,
    rule_id: UUID,
    payload: RuleUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> RuleResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.update_rule(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        rule_id=rule_id,
        name=payload.name,
        description=payload.description,
        trigger_event_type=payload.trigger_event_type,
        conditions=payload.conditions,
        action_type=payload.action_type,
        action_config=payload.action_config,
    )
    return _rule_response(record)


@router.post(
    "/organisations/{organisation_id}/automations/{rule_id}/enable",
    response_model=RuleResponse,
)
def enable_rule(
    organisation_id: UUID,
    rule_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> RuleResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.set_rule_status(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        rule_id=rule_id,
        status="enabled",
    )
    return _rule_response(record)


@router.post(
    "/organisations/{organisation_id}/automations/{rule_id}/disable",
    response_model=RuleResponse,
)
def disable_rule(
    organisation_id: UUID,
    rule_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
) -> RuleResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.set_rule_status(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        rule_id=rule_id,
        status="disabled",
    )
    return _rule_response(record)


@router.get(
    "/organisations/{organisation_id}/automations/{rule_id}/executions",
    response_model=ExecutionListResponse,
)
def list_rule_executions(
    organisation_id: UUID,
    rule_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: IntegrationsStoreDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExecutionListResponse:
    response.headers["Cache-Control"] = "no-store"
    items, total = store.list_executions(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        rule_id=rule_id,
        limit=limit,
        offset=offset,
    )
    return ExecutionListResponse(items=[_execution_response(r) for r in items], total=total)


# --------------------------------------------------------------- inbound hook
# Token/signature authenticated, no session and no organisation
# selector: the token hash resolves the tenant server-side. This route
# is deliberately not exposed through the browser proxy allowlist.
@router.post(
    "/integrations/inbound",
    response_model=InboundAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest_inbound_webhook(
    request: Request,
    store: IntegrationsStoreDep,
) -> Any:
    body = await request.body()
    if len(body) > MAX_INBOUND_BODY_BYTES:
        return JSONResponse(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            content={"detail": {"code": "PAYLOAD_TOO_LARGE"}},
            headers={"Cache-Control": "no-store"},
        )
    content_type = request.headers.get("content-type", "")
    if "application/json" not in content_type.lower():
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": {"code": "VALIDATION_ERROR"}},
            headers={"Cache-Control": "no-store"},
        )
    try:
        payload: Any = json.loads(body.decode("utf-8"))
    except Exception:
        payload = None
    try:
        result = store.ingest_inbound(
            token=request.headers.get(TOKEN_HEADER),
            raw_body=body,
            signature=request.headers.get(SIGNATURE_HEADER),
            timestamp=request.headers.get(TIMESTAMP_HEADER),
            payload=payload,
        )
    except IntegrationAuthError:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": {"code": "UNAUTHORIZED"}},
            headers={"Cache-Control": "no-store"},
        )
    except _InboundRejected as exc:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )
    response = InboundAcceptedResponse(
        delivery_id=str(result.delivery_id),
        status=result.status,
        incident_id=str(result.incident_id) if result.incident_id else None,
        monitoring_event_id=(
            str(result.monitoring_event_id) if result.monitoring_event_id else None
        ),
    )
    if result.status == "duplicate":
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=response.model_dump(),
            headers={"Cache-Control": "no-store"},
        )
    return response


__all__ = ["router"]
