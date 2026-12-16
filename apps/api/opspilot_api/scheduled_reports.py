"""Scheduled report administration API (MVP 3.4)."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field

from .dependencies import (
    RequiredPrincipalDep,
    SettingsDep,
    get_scheduled_reports_store,
    require_csrf,
)
from .scheduled_reports_store import (
    ScheduledReportExecutionRecord,
    ScheduledReportRecord,
    ScheduledReportsStore,
)

router = APIRouter(tags=["scheduled-reports"])
ScheduledReportsStoreDep = Annotated[
    ScheduledReportsStore, Depends(get_scheduled_reports_store)
]


def _ts(value: Any) -> str | None:
    return str(value) if value is not None else None


class ScheduledReportCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    report_type: str = Field(min_length=1, max_length=64)
    report_config: dict[str, Any] = Field(default_factory=dict)
    schedule_cron: str = Field(min_length=1, max_length=120)
    schedule_timezone: str = Field(default="UTC", min_length=1, max_length=64)
    email_recipients: list[str] = Field(min_length=1, max_length=20)
    email_template_category: str | None = Field(default=None, max_length=64)
    enabled: bool = True


class ScheduledReportUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    report_type: str | None = Field(default=None, min_length=1, max_length=64)
    report_config: dict[str, Any] | None = None
    schedule_cron: str | None = Field(default=None, min_length=1, max_length=120)
    schedule_timezone: str | None = Field(default=None, min_length=1, max_length=64)
    email_recipients: list[str] | None = Field(default=None, min_length=1, max_length=20)
    email_template_category: str | None = Field(default=None, max_length=64)
    enabled: bool | None = None


class ScheduledReportResponse(BaseModel):
    id: str
    organisation_id: str
    name: str
    description: str | None
    report_type: str
    report_config: dict[str, Any]
    schedule_cron: str
    schedule_timezone: str
    email_recipients: list[str]
    email_template_category: str | None
    enabled: bool
    last_run_at: str | None
    last_run_status: str | None
    last_run_error: str | None
    next_run_at: str | None
    created_at: str
    updated_at: str


class ScheduledReportListResponse(BaseModel):
    items: list[ScheduledReportResponse]


class ScheduledReportExecutionResponse(BaseModel):
    id: str
    organisation_id: str
    scheduled_report_id: str
    scheduled_at: str
    started_at: str
    completed_at: str | None
    status: str
    row_count: int | None
    error: str | None
    retry_count: int
    result_summary: dict[str, Any]
    email_count: int


class ScheduledReportExecutionListResponse(BaseModel):
    items: list[ScheduledReportExecutionResponse]


def _report_response(record: ScheduledReportRecord) -> ScheduledReportResponse:
    return ScheduledReportResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        name=record.name,
        description=record.description,
        report_type=record.report_type,
        report_config=record.report_config,
        schedule_cron=record.schedule_cron,
        schedule_timezone=record.schedule_timezone,
        email_recipients=record.email_recipients,
        email_template_category=record.email_template_category,
        enabled=record.enabled,
        last_run_at=_ts(record.last_run_at),
        last_run_status=record.last_run_status,
        last_run_error=record.last_run_error,
        next_run_at=_ts(record.next_run_at),
        created_at=str(record.created_at),
        updated_at=str(record.updated_at),
    )


def _execution_response(
    record: ScheduledReportExecutionRecord,
) -> ScheduledReportExecutionResponse:
    return ScheduledReportExecutionResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        scheduled_report_id=str(record.scheduled_report_id),
        scheduled_at=str(record.scheduled_at),
        started_at=str(record.started_at),
        completed_at=_ts(record.completed_at),
        status=record.status,
        row_count=record.row_count,
        error=record.error,
        retry_count=record.retry_count,
        result_summary=record.result_summary,
        email_count=record.email_count,
    )


@router.get(
    "/organisations/{organisation_id}/scheduled-reports",
    response_model=ScheduledReportListResponse,
)
def list_scheduled_reports(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: ScheduledReportsStoreDep,
) -> ScheduledReportListResponse:
    response.headers["Cache-Control"] = "no-store"
    items = store.list_reports(
        account_id=principal.account_id, organisation_id=organisation_id
    )
    return ScheduledReportListResponse(items=[_report_response(i) for i in items])


@router.post(
    "/organisations/{organisation_id}/scheduled-reports",
    response_model=ScheduledReportResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_scheduled_report(
    organisation_id: UUID,
    payload: ScheduledReportCreate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ScheduledReportsStoreDep,
) -> ScheduledReportResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.create_report(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        name=payload.name,
        description=payload.description,
        report_type=payload.report_type,
        report_config=payload.report_config,
        schedule_cron=payload.schedule_cron,
        schedule_timezone=payload.schedule_timezone,
        email_recipients=payload.email_recipients,
        email_template_category=payload.email_template_category,
        enabled=payload.enabled,
    )
    return _report_response(record)


@router.get(
    "/organisations/{organisation_id}/scheduled-reports/executions",
    response_model=ScheduledReportExecutionListResponse,
)
def list_scheduled_report_executions(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: ScheduledReportsStoreDep,
    report_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ScheduledReportExecutionListResponse:
    response.headers["Cache-Control"] = "no-store"
    items = store.list_executions(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        report_id=report_id,
        limit=limit,
    )
    return ScheduledReportExecutionListResponse(
        items=[_execution_response(i) for i in items]
    )


@router.get(
    "/organisations/{organisation_id}/scheduled-reports/{report_id}",
    response_model=ScheduledReportResponse,
)
def get_scheduled_report(
    organisation_id: UUID,
    report_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: ScheduledReportsStoreDep,
) -> ScheduledReportResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_report(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        report_id=report_id,
    )
    return _report_response(record)


@router.patch(
    "/organisations/{organisation_id}/scheduled-reports/{report_id}",
    response_model=ScheduledReportResponse,
)
def update_scheduled_report(
    organisation_id: UUID,
    report_id: UUID,
    payload: ScheduledReportUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ScheduledReportsStoreDep,
) -> ScheduledReportResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.update_report(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        report_id=report_id,
        name=payload.name,
        description=payload.description,
        report_type=payload.report_type,
        report_config=payload.report_config,
        schedule_cron=payload.schedule_cron,
        schedule_timezone=payload.schedule_timezone,
        email_recipients=payload.email_recipients,
        email_template_category=payload.email_template_category,
        enabled=payload.enabled,
    )
    return _report_response(record)


@router.delete(
    "/organisations/{organisation_id}/scheduled-reports/{report_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_scheduled_report(
    organisation_id: UUID,
    report_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ScheduledReportsStoreDep,
) -> Response:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    store.delete_report(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        report_id=report_id,
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post(
    "/organisations/{organisation_id}/scheduled-reports/{report_id}/run",
    response_model=ScheduledReportExecutionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def run_scheduled_report(
    organisation_id: UUID,
    report_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: ScheduledReportsStoreDep,
) -> ScheduledReportExecutionResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.run_now(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        report_id=report_id,
    )
    return _execution_response(record)
