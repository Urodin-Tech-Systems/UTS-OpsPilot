"""Organisation-scoped audit viewer API and CSV export.

Read-only: list, summary and export all require the ``audit.read``
permission (owner/admin) and a verified session. There is no route to
create, edit or delete audit records. CSV cells are neutralised against
spreadsheet formula injection before serialization.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import Response as StarletteResponse
from pydantic import BaseModel

from .audit_store import (
    EXPORT_LIMIT,
    AuditEventRecord,
    AuditStore,
    AuditSummary,
    sanitize_details,
)
from .dependencies import RequiredPrincipalDep, get_audit_store

router = APIRouter(tags=["audit"])

FORMULA_PREFIXES = ("=", "+", "-", "@")


def sanitize_csv_cell(value: object) -> str:
    """Neutralise spreadsheet formula injection in a single CSV cell.

    A cell whose first non-whitespace character is one of ``= + - @`` (or a
    leading tab/CR) would be evaluated as a formula by spreadsheet
    applications. Prefixing with a single quote forces text interpretation.
    """
    text = "" if value is None else str(value)
    stripped = text.lstrip(" \t\r\n")
    if stripped and (stripped[0] in FORMULA_PREFIXES or text[:1] in ("\t", "\r")):
        return "'" + text
    return text


def audit_events_to_csv(records: list[AuditEventRecord]) -> str:
    """Serialize sanitized audit records to CSV text (CRLF line endings)."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(
        [
            "occurred_at",
            "action",
            "actor_label",
            "actor_member_id",
            "entity_type",
            "entity_id",
            "request_id",
            "details",
        ]
    )
    for record in records:
        writer.writerow(
            [
                sanitize_csv_cell(record.occurred_at.isoformat()),
                sanitize_csv_cell(record.action),
                sanitize_csv_cell(record.actor_label or ""),
                sanitize_csv_cell(str(record.actor_member_id) if record.actor_member_id else ""),
                sanitize_csv_cell(record.entity_type),
                sanitize_csv_cell(str(record.entity_id) if record.entity_id else ""),
                sanitize_csv_cell(record.request_id or ""),
                sanitize_csv_cell(
                    json.dumps(
                        sanitize_details(record.details),
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                ),
            ]
        )
    return buffer.getvalue()


class AuditEventResponse(BaseModel):
    id: str
    organisation_id: str
    actor_member_id: str | None
    actor_label: str | None
    action: str
    entity_type: str
    entity_id: str | None
    request_id: str | None
    details: dict
    occurred_at: datetime


class AuditListResponse(BaseModel):
    items: list[AuditEventResponse]
    total: int
    limit: int
    offset: int


class NamedCount(BaseModel):
    name: str
    count: int


class ActorCount(BaseModel):
    actor_member_id: str | None
    actor_label: str | None
    count: int


class AuditSummaryResponse(BaseModel):
    total_events: int
    events_last_24_hours: int
    events_last_7_days: int
    events_last_30_days: int
    distinct_actions: int
    first_event_at: datetime | None
    last_event_at: datetime | None
    by_action: list[NamedCount]
    by_entity_type: list[NamedCount]
    by_actor: list[ActorCount]


def _event_response(record: AuditEventRecord) -> AuditEventResponse:
    return AuditEventResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        actor_member_id=str(record.actor_member_id) if record.actor_member_id else None,
        actor_label=record.actor_label,
        action=record.action,
        entity_type=record.entity_type,
        entity_id=str(record.entity_id) if record.entity_id else None,
        request_id=record.request_id,
        details=record.details,
        occurred_at=record.occurred_at,
    )


AuditStoreDep = Annotated[AuditStore, Depends(get_audit_store)]


@router.get(
    "/organisations/{organisation_id}/audit/events",
    response_model=AuditListResponse,
)
def list_audit_events(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: AuditStoreDep,
    action: Annotated[str | None, Query(max_length=120)] = None,
    entity_type: Annotated[str | None, Query(alias="entity_type", max_length=120)] = None,
    entity_id: UUID | None = None,
    actor_member_id: UUID | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditListResponse:
    response.headers["Cache-Control"] = "no-store"
    page = store.list_events(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_member_id=actor_member_id,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        limit=limit,
        offset=offset,
    )
    return AuditListResponse(
        items=[_event_response(r) for r in page.items],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/organisations/{organisation_id}/audit/summary",
    response_model=AuditSummaryResponse,
)
def get_audit_summary(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: AuditStoreDep,
) -> AuditSummaryResponse:
    response.headers["Cache-Control"] = "no-store"
    summary: AuditSummary = store.get_summary(
        account_id=principal.account_id, organisation_id=organisation_id
    )
    return AuditSummaryResponse(
        total_events=summary.total_events,
        events_last_24_hours=summary.events_last_24_hours,
        events_last_7_days=summary.events_last_7_days,
        events_last_30_days=summary.events_last_30_days,
        distinct_actions=summary.distinct_actions,
        first_event_at=summary.first_event_at,
        last_event_at=summary.last_event_at,
        by_action=[NamedCount(name=n, count=c) for n, c in summary.by_action],
        by_entity_type=[NamedCount(name=n, count=c) for n, c in summary.by_entity_type],
        by_actor=[
            ActorCount(actor_member_id=str(aid) if aid else None, actor_label=label, count=c)
            for aid, label, c in summary.by_actor
        ],
    )


@router.get("/organisations/{organisation_id}/audit/export.csv")
def export_audit_events(
    organisation_id: UUID,
    principal: RequiredPrincipalDep,
    store: AuditStoreDep,
    action: Annotated[str | None, Query(max_length=120)] = None,
    entity_type: Annotated[str | None, Query(alias="entity_type", max_length=120)] = None,
    entity_id: UUID | None = None,
    actor_member_id: UUID | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
) -> StarletteResponse:
    records = store.export_events(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_member_id=actor_member_id,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        limit=EXPORT_LIMIT,
    )
    body = audit_events_to_csv(records)
    # UTF-8 BOM helps spreadsheet applications open non-ASCII labels correctly;
    # the filename carries no tenant data.
    return StarletteResponse(
        content=b"\xef\xbb\xbf" + body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": 'attachment; filename="opspilot-audit-export.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )
