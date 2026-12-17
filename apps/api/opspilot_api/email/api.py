"""Email provider, template, routing and outbox API (MVP 3.3).

Session-backed tenant routes use verified sessions + CSRF on unsafe methods;
the organisation id in the path is only a selector. Platform configuration is
server-environment managed and exposed (secret-free) only to accounts listed
in ``PLATFORM_ADMIN_ACCOUNT_IDS``; an empty list fails closed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field

from ..dependencies import (
    RequiredPrincipalDep,
    SessionPrincipal,
    SettingsDep,
    get_email_store,
    require_csrf,
)
from .adapters import adapter_for
from .store import (
    BrandingRecord,
    EmailAttemptRecord,
    EmailOutboxRecord,
    EmailProviderRecord,
    EmailStore,
    EmailTemplateRecord,
    OperationsOverview,
    RoutingPolicyRecord,
    WorkerHeartbeatRecord,
    resolve_platform_provider,
)

router = APIRouter(tags=["email"])

EmailStoreDep = Annotated[EmailStore, Depends(get_email_store)]
ProviderType = Literal["smtp", "sendgrid", "mailgun", "ses", "brevo", "resend"]


def _ts(value: Any) -> str | None:
    return str(value) if value is not None else None


def require_platform_admin(
    principal: RequiredPrincipalDep, settings: SettingsDep
) -> SessionPrincipal:
    if str(principal.account_id) not in settings.platform_admin_account_set:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden",
            headers={"Cache-Control": "no-store"},
        )
    return principal


PlatformAdminDep = Annotated[SessionPrincipal, Depends(require_platform_admin)]


# ------------------------------------------------------------------- models
class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    type: ProviderType
    config: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, Any] = Field(default_factory=dict)
    sender_name: str | None = Field(default=None, max_length=120)
    sender_address: str = Field(min_length=3, max_length=320)
    reply_to_address: str | None = Field(default=None, max_length=320)
    priority: int = Field(default=100, ge=0, le=1000)


class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    config: dict[str, Any] | None = None
    credentials: dict[str, Any] | None = None
    sender_name: str | None = Field(default=None, max_length=120)
    sender_address: str | None = Field(default=None, max_length=320)
    reply_to_address: str | None = Field(default=None, max_length=320)
    clear_reply_to: bool = False
    priority: int | None = Field(default=None, ge=0, le=1000)


class ProviderResponse(BaseModel):
    id: str
    organisation_id: str
    name: str
    type: str
    status: str
    health: str
    priority: int
    config: dict[str, Any]
    credentials_hint: str | None
    has_credentials: bool
    sender_name: str | None
    sender_address: str
    reply_to_address: str | None
    verified_at: str | None
    verification_error: str | None
    last_used_at: str | None
    created_at: str
    updated_at: str


class ProviderVerifyResponse(BaseModel):
    provider: ProviderResponse
    verification_ok: bool
    error_code: str | None
    response_status: int | None


class ProviderTestSendRequest(BaseModel):
    recipient_email: str = Field(min_length=3, max_length=320)


class ProviderTestSendResponse(BaseModel):
    provider: ProviderResponse
    delivered: bool
    error_code: str | None
    response_status: int | None


class RoutingPolicyUpsert(BaseModel):
    primary_provider_id: UUID | None = None
    fallback_provider_id: UUID | None = None
    fallback_policy: Literal["platform_if_available", "fail", "queue"] = (
        "platform_if_available"
    )
    enabled: bool = True


class RoutingPolicyResponse(BaseModel):
    id: str
    organisation_id: str
    category: str
    primary_provider_id: str | None
    fallback_provider_id: str | None
    fallback_policy: str
    enabled: bool
    updated_at: str


class RoutingListResponse(BaseModel):
    items: list[RoutingPolicyResponse]


class TemplateCreate(BaseModel):
    category: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    subject_template: str = Field(min_length=1, max_length=200)
    html_template: str = Field(min_length=1, max_length=50000)
    text_template: str = Field(min_length=1, max_length=20000)
    sender_name_override: str | None = Field(default=None, max_length=120)
    sender_address_override: str | None = Field(default=None, max_length=320)


class TemplateResponse(BaseModel):
    id: str
    organisation_id: str
    category: str
    name: str
    version: int
    subject_template: str
    html_template: str
    text_template: str
    sender_name_override: str | None
    sender_address_override: str | None
    is_active: bool
    is_system: bool
    created_at: str
    updated_at: str


class TemplatePreviewRequest(BaseModel):
    variables: dict[str, Any] = Field(default_factory=dict)


class TemplatePreviewResponse(BaseModel):
    subject: str
    html_body: str
    text_body: str


class BrandingUpdate(BaseModel):
    brand_name: str | None = Field(default=None, max_length=120)
    primary_color: str | None = Field(default=None, max_length=7)
    logo_url: str | None = Field(default=None, max_length=2048)
    support_email: str | None = Field(default=None, max_length=320)


class BrandingResponse(BaseModel):
    organisation_id: str
    brand_name: str | None
    primary_color: str
    logo_url: str | None
    support_email: str | None
    updated_at: str


class EmailSendRequest(BaseModel):
    category: str = Field(min_length=1, max_length=64)
    recipient_email: str = Field(min_length=3, max_length=320)
    recipient_name: str | None = Field(default=None, max_length=200)
    variables: dict[str, Any] = Field(default_factory=dict)
    dedupe_key: str | None = Field(default=None, max_length=256)
    template_id: UUID | None = None


class OutboxResponse(BaseModel):
    id: str
    organisation_id: str
    notification_id: str | None
    category: str
    recipient_email: str
    recipient_name: str | None
    subject: str
    provider_id: str | None
    provider_type: str | None
    sender_name: str
    sender_address: str
    reply_to_address: str | None
    status: str
    attempts: int
    max_attempts: int
    next_attempt_at: str
    last_error: str | None
    last_response_status: int | None
    provider_message_id: str | None
    sent_at: str | None
    created_at: str
    updated_at: str
    dedupe_key: str | None
    template_id: str | None
    template_version: int | None
    routing_policy_id: str | None
    last_attempt_at: str | None
    fallback_used: bool
    fallback_reason: str | None


class SendResponse(BaseModel):
    record: OutboxResponse
    created: bool


class AttemptResponse(BaseModel):
    id: str
    attempt_number: int
    provider_id: str | None
    provider_type: str | None
    sender_address: str
    recipient_email: str
    status: str
    error_code: str | None
    response_status: int | None
    provider_message_id: str | None
    started_at: str
    finished_at: str | None


class OutboxDetailResponse(OutboxResponse):
    attempts_detail: list[AttemptResponse]


class OutboxListResponse(BaseModel):
    items: list[OutboxResponse]
    total: int
    limit: int
    offset: int


class ProcessDueResponse(BaseModel):
    attempted: int
    delivered: int
    failed: int
    dead: int


class PlatformStatusResponse(BaseModel):
    configured: bool
    available: bool
    provider_type: str | None
    sender_address: str | None
    sender_name: str | None
    reply_to_address: str | None
    error_code: str | None


class PlatformVerifyResponse(BaseModel):
    ok: bool
    error_code: str | None
    response_status: int | None


class WorkerHeartbeatResponse(BaseModel):
    worker_id: str
    status: str
    started_at: str | None
    last_poll_at: str
    last_success_at: str | None
    polls: int
    claimed: int
    delivered: int
    failed: int
    dead: int
    lost_lease: int
    released: int
    tenant_failures: int
    discovery_failures: int
    last_error_type: str | None


class OperationsOverviewResponse(BaseModel):
    server_time: str
    outbox_counts: dict[str, int]
    outbox_due: int
    outbox_oldest_pending_at: str | None
    delivered_24h: int
    failed_24h: int
    worker_jobs_counts: dict[str, int]
    worker_jobs_by_type: dict[str, int]
    scheduled_enabled: int
    scheduled_due: int
    scheduled_by_last_status: dict[str, int]
    provider_counts: dict[str, int]
    workers: list[WorkerHeartbeatResponse]


# ------------------------------------------------------------------ mappers
def _provider_health(status: str) -> str:
    if status == "verified":
        return "healthy"
    if status == "error":
        return "error"
    if status == "disabled":
        return "disabled"
    return "unverified"


def _provider_response(record: EmailProviderRecord) -> ProviderResponse:
    return ProviderResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        name=record.name,
        type=record.type,
        status=record.status,
        health=_provider_health(record.status),
        priority=record.priority,
        config=record.config,
        credentials_hint=record.credentials_hint,
        has_credentials=record.has_credentials,
        sender_name=record.sender_name,
        sender_address=record.sender_address,
        reply_to_address=record.reply_to_address,
        verified_at=_ts(record.verified_at),
        verification_error=record.verification_error,
        last_used_at=_ts(record.last_used_at),
        created_at=str(record.created_at),
        updated_at=str(record.updated_at),
    )


def _routing_response(record: RoutingPolicyRecord) -> RoutingPolicyResponse:
    return RoutingPolicyResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        category=record.category,
        primary_provider_id=(
            str(record.primary_provider_id) if record.primary_provider_id else None
        ),
        fallback_provider_id=(
            str(record.fallback_provider_id) if record.fallback_provider_id else None
        ),
        fallback_policy=record.fallback_policy,
        enabled=record.enabled,
        updated_at=str(record.updated_at),
    )


def _template_response(record: EmailTemplateRecord) -> TemplateResponse:
    return TemplateResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        category=record.category,
        name=record.name,
        version=record.version,
        subject_template=record.subject_template,
        html_template=record.html_template,
        text_template=record.text_template,
        sender_name_override=record.sender_name_override,
        sender_address_override=record.sender_address_override,
        is_active=record.is_active,
        is_system=record.is_system,
        created_at=str(record.created_at),
        updated_at=str(record.updated_at),
    )


def _branding_response(record: BrandingRecord) -> BrandingResponse:
    return BrandingResponse(
        organisation_id=str(record.organisation_id),
        brand_name=record.brand_name,
        primary_color=record.primary_color,
        logo_url=record.logo_url,
        support_email=record.support_email,
        updated_at=str(record.updated_at),
    )


def _outbox_response(record: EmailOutboxRecord) -> OutboxResponse:
    return OutboxResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        notification_id=str(record.notification_id) if record.notification_id else None,
        category=record.category,
        recipient_email=record.recipient_email,
        recipient_name=record.recipient_name,
        subject=record.subject,
        provider_id=str(record.provider_id) if record.provider_id else None,
        provider_type=record.provider_type,
        sender_name=record.sender_name,
        sender_address=record.sender_address,
        reply_to_address=record.reply_to_address,
        status=record.status,
        attempts=record.attempts,
        max_attempts=record.max_attempts,
        next_attempt_at=str(record.next_attempt_at),
        last_error=record.last_error,
        last_response_status=record.last_response_status,
        provider_message_id=record.provider_message_id,
        sent_at=_ts(record.sent_at),
        created_at=str(record.created_at),
        updated_at=str(record.updated_at),
        dedupe_key=record.dedupe_key,
        template_id=str(record.template_id) if record.template_id else None,
        template_version=record.template_version,
        routing_policy_id=(
            str(record.routing_policy_id) if record.routing_policy_id else None
        ),
        last_attempt_at=_ts(record.last_attempt_at),
        fallback_used=record.fallback_used,
        fallback_reason=record.fallback_reason,
    )


def _heartbeat_response(record: WorkerHeartbeatRecord) -> WorkerHeartbeatResponse:
    return WorkerHeartbeatResponse(
        worker_id=record.worker_id,
        status=record.status,
        started_at=_ts(record.started_at),
        last_poll_at=str(record.last_poll_at),
        last_success_at=_ts(record.last_success_at),
        polls=record.polls,
        claimed=record.claimed,
        delivered=record.delivered,
        failed=record.failed,
        dead=record.dead,
        lost_lease=record.lost_lease,
        released=record.released,
        tenant_failures=record.tenant_failures,
        discovery_failures=record.discovery_failures,
        last_error_type=record.last_error_type,
    )


def _operations_response(overview: OperationsOverview) -> OperationsOverviewResponse:
    return OperationsOverviewResponse(
        server_time=str(overview.server_time),
        outbox_counts=overview.outbox_counts,
        outbox_due=overview.outbox_due,
        outbox_oldest_pending_at=_ts(overview.outbox_oldest_pending_at),
        delivered_24h=overview.delivered_24h,
        failed_24h=overview.failed_24h,
        worker_jobs_counts=overview.worker_jobs_counts,
        worker_jobs_by_type=overview.worker_jobs_by_type,
        scheduled_enabled=overview.scheduled_enabled,
        scheduled_due=overview.scheduled_due,
        scheduled_by_last_status=overview.scheduled_by_last_status,
        provider_counts=overview.provider_counts,
        workers=[_heartbeat_response(worker) for worker in overview.workers],
    )


def _attempt_response(record: EmailAttemptRecord) -> AttemptResponse:
    return AttemptResponse(
        id=str(record.id),
        attempt_number=record.attempt_number,
        provider_id=str(record.provider_id) if record.provider_id else None,
        provider_type=record.provider_type,
        sender_address=record.sender_address,
        recipient_email=record.recipient_email,
        status=record.status,
        error_code=record.error_code,
        response_status=record.response_status,
        provider_message_id=record.provider_message_id,
        started_at=str(record.started_at),
        finished_at=_ts(record.finished_at),
    )


# ------------------------------------------------------- platform (env-only)
@router.get("/email/platform", response_model=PlatformStatusResponse)
def get_platform_email_status(
    response: Response,
    principal: PlatformAdminDep,
    settings: SettingsDep,
) -> PlatformStatusResponse:
    response.headers["Cache-Control"] = "no-store"
    provider, error_code = resolve_platform_provider(settings)
    raw_type = (settings.email_platform_provider or "").strip().lower() or None
    return PlatformStatusResponse(
        configured=bool(raw_type),
        available=provider is not None,
        provider_type=provider.provider_type if provider else raw_type,
        sender_address=(
            provider.sender_address if provider else settings.email_platform_sender_address
        ),
        sender_name=(provider.sender_name if provider else settings.email_platform_sender_name),
        reply_to_address=(
            provider.reply_to_address if provider else settings.email_platform_reply_to_address
        ),
        error_code=error_code,
    )


@router.post("/email/platform/verify", response_model=PlatformVerifyResponse)
def verify_platform_email(
    request: Request,
    response: Response,
    principal: PlatformAdminDep,
    settings: SettingsDep,
) -> PlatformVerifyResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    provider, error_code = resolve_platform_provider(settings)
    if provider is None:
        return PlatformVerifyResponse(
            ok=False, error_code=error_code or "platform_provider_not_configured",
            response_status=None,
        )
    try:
        result = adapter_for(provider.provider_type).verify(
            provider.config, provider.credentials
        )
    except Exception:
        result = None
    if result is None:
        return PlatformVerifyResponse(
            ok=False, error_code="verification_failed", response_status=None
        )
    return PlatformVerifyResponse(
        ok=result.ok,
        error_code=result.error_code,
        response_status=result.response_status,
    )


# ----------------------------------------------------------------- providers
@router.get(
    "/organisations/{organisation_id}/email/providers",
    response_model=list[ProviderResponse],
)
def list_email_providers(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> list[ProviderResponse]:
    response.headers["Cache-Control"] = "no-store"
    items = store.list_providers(
        account_id=principal.account_id, organisation_id=organisation_id
    )
    return [_provider_response(item) for item in items]


@router.post(
    "/organisations/{organisation_id}/email/providers",
    response_model=ProviderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_email_provider(
    organisation_id: UUID,
    payload: ProviderCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> ProviderResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.create_provider(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        name=payload.name,
        type=payload.type,
        config=payload.config,
        credentials=payload.credentials,
        sender_name=payload.sender_name,
        sender_address=payload.sender_address,
        reply_to_address=payload.reply_to_address,
        priority=payload.priority,
    )
    return _provider_response(record)


@router.get(
    "/organisations/{organisation_id}/email/providers/{provider_id}",
    response_model=ProviderResponse,
)
def get_email_provider(
    organisation_id: UUID,
    provider_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> ProviderResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_provider(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        provider_id=provider_id,
    )
    return _provider_response(record)


@router.patch(
    "/organisations/{organisation_id}/email/providers/{provider_id}",
    response_model=ProviderResponse,
)
def update_email_provider(
    organisation_id: UUID,
    provider_id: UUID,
    payload: ProviderUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> ProviderResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.update_provider(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        provider_id=provider_id,
        name=payload.name,
        config=payload.config,
        credentials=payload.credentials,
        sender_name=payload.sender_name,
        sender_address=payload.sender_address,
        reply_to_address=payload.reply_to_address,
        clear_reply_to=payload.clear_reply_to,
        priority=payload.priority,
    )
    return _provider_response(record)


@router.delete(
    "/organisations/{organisation_id}/email/providers/{provider_id}",
    response_model=ProviderResponse,
)
def disable_email_provider(
    organisation_id: UUID,
    provider_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> ProviderResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.disable_provider(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        provider_id=provider_id,
    )
    return _provider_response(record)


@router.post(
    "/organisations/{organisation_id}/email/providers/{provider_id}/enable",
    response_model=ProviderResponse,
)
def enable_email_provider(
    organisation_id: UUID,
    provider_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> ProviderResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.enable_provider(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        provider_id=provider_id,
    )
    return _provider_response(record)


@router.post(
    "/organisations/{organisation_id}/email/providers/{provider_id}/test-send",
    response_model=ProviderTestSendResponse,
)
def test_send_email_provider(
    organisation_id: UUID,
    provider_id: UUID,
    payload: ProviderTestSendRequest,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> ProviderTestSendResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record, result = store.test_send_provider(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        provider_id=provider_id,
        recipient_email=payload.recipient_email,
    )
    return ProviderTestSendResponse(
        provider=_provider_response(record),
        delivered=result.delivered,
        error_code=result.error_code,
        response_status=result.response_status,
    )


@router.post(
    "/organisations/{organisation_id}/email/providers/{provider_id}/verify",
    response_model=ProviderVerifyResponse,
)
def verify_email_provider(
    organisation_id: UUID,
    provider_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> ProviderVerifyResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record, result = store.verify_provider(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        provider_id=provider_id,
    )
    return ProviderVerifyResponse(
        provider=_provider_response(record),
        verification_ok=result.ok,
        error_code=result.error_code,
        response_status=result.response_status,
    )


# ------------------------------------------------------------------- routing
@router.get(
    "/organisations/{organisation_id}/email/routing",
    response_model=RoutingListResponse,
)
def list_email_routing(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> RoutingListResponse:
    response.headers["Cache-Control"] = "no-store"
    items = store.list_routing_policies(
        account_id=principal.account_id, organisation_id=organisation_id
    )
    return RoutingListResponse(items=[_routing_response(i) for i in items])


@router.put(
    "/organisations/{organisation_id}/email/routing/{category}",
    response_model=RoutingPolicyResponse,
)
def upsert_email_routing(
    organisation_id: UUID,
    category: str,
    payload: RoutingPolicyUpsert,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> RoutingPolicyResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.upsert_routing_policy(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        category=category,
        primary_provider_id=payload.primary_provider_id,
        fallback_provider_id=payload.fallback_provider_id,
        fallback_policy=payload.fallback_policy,
        enabled=payload.enabled,
    )
    return _routing_response(record)


# ----------------------------------------------------------------- templates
@router.get(
    "/organisations/{organisation_id}/email/templates",
    response_model=list[TemplateResponse],
)
def list_email_templates(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
    category: Annotated[str | None, Query(max_length=64)] = None,
) -> list[TemplateResponse]:
    response.headers["Cache-Control"] = "no-store"
    items = store.list_templates(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        category=category,
    )
    return [_template_response(i) for i in items]


@router.post(
    "/organisations/{organisation_id}/email/templates",
    response_model=TemplateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_email_template(
    organisation_id: UUID,
    payload: TemplateCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> TemplateResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.create_template(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        category=payload.category,
        name=payload.name,
        subject_template=payload.subject_template,
        html_template=payload.html_template,
        text_template=payload.text_template,
        sender_name_override=payload.sender_name_override,
        sender_address_override=payload.sender_address_override,
    )
    return _template_response(record)


@router.get(
    "/organisations/{organisation_id}/email/templates/{template_id}",
    response_model=TemplateResponse,
)
def get_email_template(
    organisation_id: UUID,
    template_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> TemplateResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_template(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        template_id=template_id,
    )
    return _template_response(record)


@router.post(
    "/organisations/{organisation_id}/email/templates/{template_id}/preview",
    response_model=TemplatePreviewResponse,
)
def preview_email_template(
    organisation_id: UUID,
    template_id: UUID,
    payload: TemplatePreviewRequest,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> TemplatePreviewResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    rendered = store.preview_template(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        template_id=template_id,
        variables=payload.variables,
    )
    return TemplatePreviewResponse(
        subject=rendered.subject,
        html_body=rendered.html_body,
        text_body=rendered.text_body,
    )


# ------------------------------------------------------------------ branding
@router.get(
    "/organisations/{organisation_id}/email/branding",
    response_model=BrandingResponse,
)
def get_email_branding(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> BrandingResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_branding(
        account_id=principal.account_id, organisation_id=organisation_id
    )
    return _branding_response(record)


@router.put(
    "/organisations/{organisation_id}/email/branding",
    response_model=BrandingResponse,
)
def update_email_branding(
    organisation_id: UUID,
    payload: BrandingUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> BrandingResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.update_branding(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        brand_name=payload.brand_name,
        primary_color=payload.primary_color,
        logo_url=payload.logo_url,
        support_email=payload.support_email,
    )
    return _branding_response(record)


# --------------------------------------------------------------- outbox/send
@router.post(
    "/organisations/{organisation_id}/email/messages",
    response_model=SendResponse,
)
def enqueue_email_message(
    organisation_id: UUID,
    payload: EmailSendRequest,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> SendResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record, created = store.enqueue_email(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        category=payload.category,
        recipient_email=payload.recipient_email,
        recipient_name=payload.recipient_name,
        variables=payload.variables,
        dedupe_key=payload.dedupe_key,
        template_id=payload.template_id,
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return SendResponse(record=_outbox_response(record), created=created)


@router.get(
    "/organisations/{organisation_id}/email/outbox",
    response_model=OutboxListResponse,
)
def list_email_outbox(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
    status_filter: Annotated[str | None, Query(max_length=20, alias="status")] = None,
    category: Annotated[str | None, Query(max_length=64)] = None,
    provider_id: UUID | None = None,
    recipient: Annotated[str | None, Query(max_length=200)] = None,
    created_from: Annotated[datetime | None, Query(alias="from")] = None,
    created_to: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OutboxListResponse:
    response.headers["Cache-Control"] = "no-store"
    items, total = store.list_outbox(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        status=status_filter,
        category=category,
        provider_id=provider_id,
        recipient=recipient,
        created_from=created_from,
        created_to=created_to,
        limit=limit,
        offset=offset,
    )
    return OutboxListResponse(
        items=[_outbox_response(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/organisations/{organisation_id}/email/outbox/{outbox_id}",
    response_model=OutboxDetailResponse,
)
def get_email_outbox_message(
    organisation_id: UUID,
    outbox_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> OutboxDetailResponse:
    response.headers["Cache-Control"] = "no-store"
    record, attempts = store.get_outbox(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        outbox_id=outbox_id,
    )
    base = _outbox_response(record)
    return OutboxDetailResponse(
        **base.model_dump(),
        attempts_detail=[_attempt_response(a) for a in attempts],
    )


@router.get(
    "/organisations/{organisation_id}/email/operations",
    response_model=OperationsOverviewResponse,
)
def get_email_operations(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> OperationsOverviewResponse:
    response.headers["Cache-Control"] = "no-store"
    overview = store.operations_overview(
        account_id=principal.account_id, organisation_id=organisation_id
    )
    return _operations_response(overview)


@router.post(
    "/organisations/{organisation_id}/email/outbox/{outbox_id}/retry",
    response_model=OutboxResponse,
)
def retry_email_outbox_message(
    organisation_id: UUID,
    outbox_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
) -> OutboxResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.retry_outbox(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        outbox_id=outbox_id,
    )
    return _outbox_response(record)


@router.post(
    "/organisations/{organisation_id}/email/process-due",
    response_model=ProcessDueResponse,
)
def process_due_email(
    organisation_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: EmailStoreDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ProcessDueResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    summary = store.process_due(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        limit=limit,
    )
    return ProcessDueResponse(**summary)
