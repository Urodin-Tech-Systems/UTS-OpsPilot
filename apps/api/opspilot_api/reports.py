"""Operational reporting API (MVP 2C).

Current-state metrics and period metrics are returned together but labelled
separately (see ReportsStore). CSV export reuses the audit formula-injection
sanitizer and is capped (EXPORT_LIMIT) server-side.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from .audit import sanitize_csv_cell
from .dependencies import RequiredPrincipalDep, get_reports_store
from .reports_store import (
    ExportRow,
    ReportsStore,
    ReportSummary,
)

router = APIRouter(tags=["reports"])


class NameCountResponse(BaseModel):
    name: str | None
    count: int
    avg_resolution_hours: float | None = None


class ServiceIncidentCountResponse(BaseModel):
    service_id: str
    service_name: str | None
    service_identifier: str | None
    count: int


class TrendPointResponse(BaseModel):
    day: str
    created: int
    resolved: int


class HealthDistributionResponse(BaseModel):
    healthy: int
    degraded: int
    unavailable: int
    unknown: int
    stale: int


class ReportSummaryResponse(BaseModel):
    organisation_id: str
    period_from: str
    period_to: str
    services_total: int
    services_monitored: int
    services_unmonitored: int
    health_distribution: HealthDistributionResponse
    incidents_active: int
    incidents_unassigned: int
    incidents_by_status: list[NameCountResponse]
    incidents_by_severity_active: list[NameCountResponse]
    incidents_created_in_period: int
    incidents_resolved_in_period: int
    avg_resolution_hours: float | None
    incidents_by_service_in_period: list[ServiceIncidentCountResponse]
    trend: list[TrendPointResponse]


def _summary_response(summary: ReportSummary) -> ReportSummaryResponse:
    return ReportSummaryResponse(
        organisation_id=str(summary.organisation_id),
        period_from=str(summary.period_from),
        period_to=str(summary.period_to),
        services_total=summary.services_total,
        services_monitored=summary.services_monitored,
        services_unmonitored=summary.services_unmonitored,
        health_distribution=HealthDistributionResponse(
            healthy=summary.health_distribution.healthy,
            degraded=summary.health_distribution.degraded,
            unavailable=summary.health_distribution.unavailable,
            unknown=summary.health_distribution.unknown,
            stale=summary.health_distribution.stale,
        ),
        incidents_active=summary.incidents_active,
        incidents_unassigned=summary.incidents_unassigned,
        incidents_by_status=[
            NameCountResponse(
                name=c.name, count=c.count, avg_resolution_hours=c.avg_resolution_hours
            )
            for c in summary.incidents_by_status
        ],
        incidents_by_severity_active=[
            NameCountResponse(
                name=c.name, count=c.count, avg_resolution_hours=c.avg_resolution_hours
            )
            for c in summary.incidents_by_severity_active
        ],
        incidents_created_in_period=summary.incidents_created_in_period,
        incidents_resolved_in_period=summary.incidents_resolved_in_period,
        avg_resolution_hours=summary.avg_resolution_hours,
        incidents_by_service_in_period=[
            ServiceIncidentCountResponse(
                service_id=str(c.service_id),
                service_name=c.service_name,
                service_identifier=c.service_identifier,
                count=c.count,
            )
            for c in summary.incidents_by_service_in_period
        ],
        trend=[
            TrendPointResponse(day=t.day, created=t.created, resolved=t.resolved)
            for t in summary.trend
        ],
    )


CSV_HEADERS = [
    "reference",
    "title",
    "severity",
    "status",
    "service_name",
    "service_identifier",
    "site_name",
    "assignee",
    "source",
    "created_at",
    "resolved_at",
    "resolution_hours",
]


def incidents_to_csv(rows: list[ExportRow]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_HEADERS)
    for row in rows:
        writer.writerow(
            [
                sanitize_csv_cell(row.reference),
                sanitize_csv_cell(row.title),
                sanitize_csv_cell(row.severity),
                sanitize_csv_cell(row.status),
                sanitize_csv_cell(row.service_name or ""),
                sanitize_csv_cell(row.service_identifier or ""),
                sanitize_csv_cell(row.site_name or ""),
                sanitize_csv_cell(row.assignee_label or ""),
                sanitize_csv_cell(row.source),
                sanitize_csv_cell(row.created_at.isoformat()),
                sanitize_csv_cell(row.resolved_at.isoformat() if row.resolved_at else ""),
                sanitize_csv_cell(
                    "" if row.resolution_hours is None else f"{row.resolution_hours:.2f}"
                ),
            ]
        )
    return buffer.getvalue()


ReportsStoreDep = Annotated[ReportsStore, Depends(get_reports_store)]


@router.get(
    "/organisations/{organisation_id}/reports/summary",
    response_model=ReportSummaryResponse,
)
def report_summary(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: ReportsStoreDep,
    period_from: Annotated[datetime | None, Query(alias="from")] = None,
    period_to: Annotated[datetime | None, Query(alias="to")] = None,
    service_id: UUID | None = None,
    severity: str | None = None,
    status: str | None = None,
    site_id: UUID | None = None,
) -> ReportSummaryResponse:
    response.headers["Cache-Control"] = "no-store"
    summary = store.summary(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        period_from=period_from,
        period_to=period_to,
        service_id=service_id,
        severity=severity,
        status=status,
        site_id=site_id,
    )
    return _summary_response(summary)


@router.get("/organisations/{organisation_id}/reports/incidents.csv")
def report_incidents_csv(
    organisation_id: UUID,
    principal: RequiredPrincipalDep,
    store: ReportsStoreDep,
    period_from: Annotated[datetime | None, Query(alias="from")] = None,
    period_to: Annotated[datetime | None, Query(alias="to")] = None,
    service_id: UUID | None = None,
    severity: str | None = None,
    status: str | None = None,
    site_id: UUID | None = None,
) -> PlainTextResponse:
    rows = store.export_incidents(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        period_from=period_from,
        period_to=period_to,
        service_id=service_id,
        severity=severity,
        status=status,
        site_id=site_id,
    )
    body = incidents_to_csv(rows)
    return PlainTextResponse(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": 'attachment; filename="incidents-export.csv"',
        },
    )


__all__ = ["incidents_to_csv", "router"]
