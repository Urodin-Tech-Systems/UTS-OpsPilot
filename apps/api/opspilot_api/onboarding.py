"""Customer onboarding and operational readiness API (MVP 3.5)."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from .dependencies import (
    RequiredPrincipalDep,
    SettingsDep,
    get_onboarding_store,
    require_csrf,
)
from .email.store import platform_provider_available
from .onboarding_store import OnboardingRecord, OnboardingStore

router = APIRouter(tags=["onboarding"])
OnboardingStoreDep = Annotated[OnboardingStore, Depends(get_onboarding_store)]

StepStatus = Literal["complete", "pending", "blocked"]
OnboardingState = Literal["not_started", "in_progress", "ready", "complete", "needs_attention"]

_STEP_META: dict[str, tuple[str, str, str, str, str]] = {
    "organisation": (
        "Workspace profile",
        "Confirm the workspace name, URL slug, and active status.",
        "Review workspace settings",
        "/members",
        "members.read",
    ),
    "team": (
        "Team and ownership",
        "Keep at least one active member and an active owner or administrator.",
        "Manage team",
        "/members",
        "members.read",
    ),
    "service": (
        "Initial service",
        "Register at least one active service so operations can track it.",
        "Open services",
        "/services",
        "services.read",
    ),
    "monitoring": (
        "Monitoring source",
        "Connect at least one active monitoring source to an active service.",
        "Open services",
        "/services",
        "services.read",
    ),
    "email": (
        "Email delivery",
        "Verify a tenant email provider or confirm platform-managed email delivery.",
        "Open email and schedules",
        "/email",
        "email.read",
    ),
    "integrations": (
        "Integrations",
        "Optionally enable an inbound or outbound integration.",
        "Open integrations",
        "/integrations",
        "integrations.read",
    ),
    "scheduled_reports": (
        "Scheduled reports",
        "Optionally enable a recurring operational report.",
        "Open email and schedules",
        "/email",
        "scheduled_reports.read",
    ),
}


class OnboardingStepResponse(BaseModel):
    key: str
    title: str
    description: str
    required: bool
    status: StepStatus
    detail: str | None
    blocked_reason: str | None
    action_label: str | None
    action_path: str | None
    can_action: bool


class OnboardingResponse(BaseModel):
    organisation_id: str
    name: str
    slug: str
    status: str
    role: str
    permissions: list[str]
    state: OnboardingState
    completed_at: str | None
    completed_by_name: str | None
    completion_stale: bool
    ready: bool
    required_complete: int
    required_total: int
    recommended_complete: int
    recommended_total: int
    steps: list[OnboardingStepResponse]


def _state(record: OnboardingRecord) -> OnboardingState:
    if record.completed_at is not None:
        return "needs_attention" if record.completion_stale else "complete"
    if record.ready:
        return "ready"
    if record.required_complete > 0:
        return "in_progress"
    return "not_started"


def _response(record: OnboardingRecord) -> OnboardingResponse:
    steps: list[OnboardingStepResponse] = []
    for step in record.steps:
        title, description, action_label, suffix, permission = _STEP_META[step.key]
        can_action = permission in record.permissions
        steps.append(
            OnboardingStepResponse(
                key=step.key,
                title=title,
                description=description,
                required=step.required,
                status=step.status,
                detail=step.detail,
                blocked_reason=step.blocked_reason,
                action_label=action_label if can_action else None,
                action_path=(
                    f"/organisations/{record.organisation_id}{suffix}"
                    if can_action
                    else None
                ),
                can_action=can_action,
            )
        )
    completed_by_name = None
    if record.completed_at is not None:
        completed_by_name = record.completed_by_name or "Workspace administrator"
    return OnboardingResponse(
        organisation_id=str(record.organisation_id),
        name=record.organisation_name,
        slug=record.organisation_slug,
        status=record.organisation_status,
        role=record.role,
        permissions=list(record.permissions),
        state=_state(record),
        completed_at=str(record.completed_at) if record.completed_at is not None else None,
        completed_by_name=completed_by_name,
        completion_stale=record.completion_stale,
        ready=record.ready,
        required_complete=record.required_complete,
        required_total=record.required_total,
        recommended_complete=record.recommended_complete,
        recommended_total=record.recommended_total,
        steps=steps,
    )


@router.get(
    "/organisations/{organisation_id}/onboarding",
    response_model=OnboardingResponse,
)
def get_onboarding(
    organisation_id: UUID,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: OnboardingStoreDep,
) -> OnboardingResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_onboarding(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        platform_email_available=platform_provider_available(settings),
    )
    return _response(record)


@router.post(
    "/organisations/{organisation_id}/onboarding/complete",
    response_model=OnboardingResponse,
)
def complete_onboarding(
    organisation_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: OnboardingStoreDep,
) -> OnboardingResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.complete_onboarding(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        platform_email_available=platform_provider_available(settings),
    )
    return _response(record)


@router.post(
    "/organisations/{organisation_id}/onboarding/reopen",
    response_model=OnboardingResponse,
)
def reopen_onboarding(
    organisation_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: OnboardingStoreDep,
) -> OnboardingResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.reopen_onboarding(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        platform_email_available=platform_provider_available(settings),
    )
    return _response(record)
