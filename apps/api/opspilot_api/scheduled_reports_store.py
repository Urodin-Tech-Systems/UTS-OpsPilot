"""Scheduled report administration and worker execution (MVP 3.4).

Schedules are cron-like five-field expressions evaluated in the configured IANA
timezone. Due schedules materialise an idempotent execution row and a
``worker_jobs`` job; the background worker claims jobs with the same lease and
fencing contract as outbound/email delivery, generates a tenant-scoped summary,
and enqueues the report email through the existing email pipeline.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from .authz import authorize_organisation
from .db import set_tenant_context
from .email.adapters import email_address_valid
from .email.store import (
    EmailConflict,
    EmailNotFound,
    EmailStore,
    EmailValidationError,
    compute_backoff_seconds,
)
from .request_context import current_request_id

REPORT_READ = "scheduled_reports.read"
REPORT_MANAGE = "scheduled_reports.manage"
REPORT_TYPES = frozenset({"incident_summary", "service_health", "operational_summary"})
CATEGORIES = frozenset(
    {
        "account_verification",
        "invitation",
        "password_reset",
        "login_security",
        "incident_created",
        "incident_escalation",
        "incident_assigned",
        "incident_status_change",
        "service_health_alert",
        "scheduled_report",
        "admin_notification",
    }
)
_CRON_RANGE = {
    "minute": (0, 59),
    "hour": (0, 23),
    "day": (1, 31),
    "month": (1, 12),
    "weekday": (0, 7),
}


class _LostLease(Exception):
    pass


@dataclass(frozen=True)
class ScheduledReportRecord:
    id: UUID
    organisation_id: UUID
    name: str
    description: str | None
    report_type: str
    report_config: dict[str, Any]
    schedule_cron: str
    schedule_timezone: str
    email_recipients: list[str]
    email_template_category: str | None
    enabled: bool
    last_run_at: datetime | None
    last_run_status: str | None
    last_run_error: str | None
    next_run_at: datetime | None
    created_by_member_id: UUID
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ScheduledReportExecutionRecord:
    id: UUID
    organisation_id: UUID
    scheduled_report_id: UUID
    scheduled_at: datetime
    started_at: datetime
    completed_at: datetime | None
    status: str
    output_path: str | None
    row_count: int | None
    error: str | None
    worker_job_id: UUID | None
    retry_count: int
    result_summary: dict[str, Any]
    email_count: int


@dataclass(frozen=True)
class ClaimedScheduledReport:
    organisation_id: UUID
    job_id: UUID
    execution_id: UUID | None
    report_id: UUID | None
    scheduled_at: datetime | None
    attempts: int
    max_attempts: int
    claim_token: UUID

    @property
    def delivery_id(self) -> UUID:
        return self.job_id


def _load_json(value: Any, default: Any = None) -> Any:
    if value is None:
        return default if default is not None else {}
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default if default is not None else {}


def parse_cron_value(field: str, *, kind: str) -> set[int]:
    low, high = _CRON_RANGE[kind]
    value = field.strip()
    if not value:
        raise EmailValidationError("invalid_schedule_cron")
    result: set[int] = set()
    for part in value.split(","):
        part = part.strip()
        if not part:
            raise EmailValidationError("invalid_schedule_cron")
        step = 1
        if "/" in part:
            base, step_text = part.split("/", 1)
            if not step_text.isdigit() or int(step_text) < 1:
                raise EmailValidationError("invalid_schedule_cron")
            step = int(step_text)
        else:
            base = part
        if base == "*":
            start, end = low, high
        elif "-" in base:
            start_text, end_text = base.split("-", 1)
            if not start_text.isdigit() or not end_text.isdigit():
                raise EmailValidationError("invalid_schedule_cron")
            start, end = int(start_text), int(end_text)
        elif base.isdigit():
            start = end = int(base)
        else:
            raise EmailValidationError("invalid_schedule_cron")
        if start < low or end > high or start > end:
            raise EmailValidationError("invalid_schedule_cron")
        result.update(range(start, end + 1, step))
    if kind == "weekday" and 7 in result:
        result.add(0)
        result.discard(7)
    return result


def parse_cron(expression: str) -> tuple[set[int], set[int], set[int], set[int], set[int]]:
    parts = (expression or "").strip().split()
    if len(parts) != 5:
        raise EmailValidationError("invalid_schedule_cron")
    minute, hour, day, month, weekday = parts
    return (
        parse_cron_value(minute, kind="minute"),
        parse_cron_value(hour, kind="hour"),
        parse_cron_value(day, kind="day"),
        parse_cron_value(month, kind="month"),
        parse_cron_value(weekday, kind="weekday"),
    )


def validate_timezone(name: str) -> str:
    value = (name or "").strip()
    if not value or len(value) > 64:
        raise EmailValidationError("invalid_schedule_timezone")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise EmailValidationError("invalid_schedule_timezone") from None
    if value != "UTC" and "/" not in value:
        raise EmailValidationError("invalid_schedule_timezone")
    return value


def next_run_after(expression: str, timezone: str, after: datetime) -> datetime:
    minutes, hours, days, months, weekdays = parse_cron(expression)
    zone = ZoneInfo(validate_timezone(timezone))
    candidate = after.astimezone(UTC).replace(second=0, microsecond=0) + timedelta(minutes=1)
    limit = 366 * 24 * 60
    for _ in range(limit):
        local = candidate.astimezone(zone)
        dom_restricted = set(range(1, 32)) != days
        dow_restricted = set(range(7)) != weekdays
        dom_ok = local.day in days
        dow_ok = (local.weekday() + 1) % 7 in weekdays
        day_ok = (
            (dom_ok or dow_ok)
            if dom_restricted and dow_restricted
            else (dom_ok and dow_ok)
        )
        if (
            local.minute in minutes
            and local.hour in hours
            and local.month in months
            and day_ok
        ):
            return candidate
        candidate += timedelta(minutes=1)
    raise EmailValidationError("schedule_never_matches")


def _report_record(row: Any) -> ScheduledReportRecord:
    return ScheduledReportRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        name=row["name"],
        description=row["description"],
        report_type=row["report_type"],
        report_config=_load_json(row["report_config"]),
        schedule_cron=row["schedule_cron"],
        schedule_timezone=row["schedule_timezone"],
        email_recipients=list(_load_json(row["email_recipients"], [])),
        email_template_category=(
            str(row["email_template_category"]) if row["email_template_category"] else None
        ),
        enabled=bool(row["enabled"]),
        last_run_at=row["last_run_at"],
        last_run_status=row["last_run_status"],
        last_run_error=row["last_run_error"],
        next_run_at=row["next_run_at"],
        created_by_member_id=row["created_by_member_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _execution_record(row: Any) -> ScheduledReportExecutionRecord:
    return ScheduledReportExecutionRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        scheduled_report_id=row["scheduled_report_id"],
        scheduled_at=row["scheduled_at"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        status=row["status"],
        output_path=row["output_path"],
        row_count=row["row_count"],
        error=row["error"],
        worker_job_id=row["worker_job_id"],
        retry_count=int(row["retry_count"]),
        result_summary=_load_json(row["result_summary"]),
        email_count=int(row["email_count"]),
    )


class ScheduledReportsStore:
    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        *,
        tenant_resolver: Any | None = None,
        email_store: EmailStore | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._tenant_resolver = tenant_resolver
        self._email_store = email_store or EmailStore(
            session_factory, tenant_resolver=tenant_resolver
        )

    def _factory_for(self, account_id: UUID, organisation_id: UUID):
        if self._tenant_resolver is not None:
            return self._tenant_resolver.session_factory_for(account_id, organisation_id)
        assert self._session_factory is not None
        return self._session_factory

    def _factory_for_organisation(self, organisation_id: UUID):
        resolver = self._tenant_resolver
        if resolver is not None and not getattr(resolver, "is_shared", True):
            return resolver.session_factory_for_organisation(organisation_id)
        assert self._session_factory is not None
        return self._session_factory

    @staticmethod
    def _authorize(
        session: Session,
        *,
        account_id: UUID,
        organisation_id: UUID,
        permission: str,
    ):
        return authorize_organisation(
            session,
            account_id=account_id,
            organisation_id=organisation_id,
            permission=permission,
        )

    @staticmethod
    def _audit(
        session: Session,
        *,
        organisation_id: UUID,
        membership_id: UUID | None,
        action: str,
        entity_type: str,
        entity_id: UUID,
        details: dict[str, Any] | None = None,
    ) -> None:
        session.execute(
            text(
                "INSERT INTO audit_events "
                "  (organisation_id, actor_member_id, action, entity_type, "
                "   entity_id, request_id, details) "
                "VALUES "
                "  (:organisation_id, :actor_member_id, :action, :entity_type, "
                "   :entity_id, :request_id, CAST(:details AS jsonb))"
            ),
            {
                "organisation_id": str(organisation_id),
                "actor_member_id": str(membership_id) if membership_id else None,
                "action": action,
                "entity_type": entity_type,
                "entity_id": str(entity_id),
                "request_id": current_request_id() or uuid4().hex,
                "details": json.dumps(details or {}, separators=(",", ":")),
            },
        )

    @staticmethod
    def _validate_fields(
        *,
        name: str,
        description: str | None,
        report_type: str,
        report_config: dict[str, Any],
        schedule_cron: str,
        schedule_timezone: str,
        email_recipients: list[str],
        email_template_category: str | None,
    ) -> tuple[str, str | None, str, dict[str, Any], str, str, list[str], str | None]:
        clean_name = (name or "").strip()
        if not 1 <= len(clean_name) <= 120:
            raise EmailValidationError("invalid_name")
        clean_description = (description or "").strip() or None
        if clean_description is not None and len(clean_description) > 500:
            raise EmailValidationError("invalid_description")
        if report_type not in REPORT_TYPES:
            raise EmailValidationError("invalid_report_type")
        if not isinstance(report_config, dict):
            raise EmailValidationError("invalid_report_config")
        config_text = json.dumps(report_config, separators=(",", ":"))
        if len(config_text) > 4000:
            raise EmailValidationError("invalid_report_config")
        cron = " ".join((schedule_cron or "").split())
        parse_cron(cron)
        timezone = validate_timezone(schedule_timezone)
        if not isinstance(email_recipients, list) or not 1 <= len(email_recipients) <= 20:
            raise EmailValidationError("invalid_email_recipients")
        cleaned_recipients: list[str] = []
        seen: set[str] = set()
        for recipient in email_recipients:
            value = str(recipient).strip() if isinstance(recipient, str) else ""
            if not email_address_valid(value) or len(value) > 320:
                raise EmailValidationError("invalid_email_recipients")
            lowered = value.lower()
            if lowered not in seen:
                seen.add(lowered)
                cleaned_recipients.append(value)
        category = (email_template_category or "").strip() or None
        if category is not None and category not in CATEGORIES:
            raise EmailValidationError("invalid_email_template_category")
        return (
            clean_name,
            clean_description,
            report_type,
            report_config,
            cron,
            timezone,
            cleaned_recipients,
            category,
        )

    def list_reports(
        self, *, account_id: UUID, organisation_id: UUID
    ) -> list[ScheduledReportRecord]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=REPORT_READ,
            )
            rows = (
                session.execute(
                    text(
                        "SELECT * FROM scheduled_reports WHERE organisation_id = :org "
                        "ORDER BY enabled DESC, name, id"
                    ),
                    {"org": str(context.organisation_id)},
                )
                .mappings()
                .all()
            )
            return [_report_record(row) for row in rows]

    def get_report(
        self, *, account_id: UUID, organisation_id: UUID, report_id: UUID
    ) -> ScheduledReportRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=REPORT_READ,
            )
            return self._require_report(
                session, organisation_id=context.organisation_id, report_id=report_id
            )

    @staticmethod
    def _require_report(
        session: Session, *, organisation_id: UUID, report_id: UUID
    ) -> ScheduledReportRecord:
        row = (
            session.execute(
                text(
                    "SELECT * FROM scheduled_reports WHERE organisation_id = :org AND id = :id"
                ),
                {"org": str(organisation_id), "id": str(report_id)},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise EmailNotFound("scheduled_report_not_found")
        return _report_record(row)

    def create_report(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        name: str,
        description: str | None,
        report_type: str,
        report_config: dict[str, Any],
        schedule_cron: str,
        schedule_timezone: str,
        email_recipients: list[str],
        email_template_category: str | None,
        enabled: bool,
    ) -> ScheduledReportRecord:
        values = self._validate_fields(
            name=name,
            description=description,
            report_type=report_type,
            report_config=report_config,
            schedule_cron=schedule_cron,
            schedule_timezone=schedule_timezone,
            email_recipients=email_recipients,
            email_template_category=email_template_category,
        )
        (
            clean_name,
            clean_description,
            clean_type,
            clean_config,
            clean_cron,
            clean_tz,
            clean_recipients,
            clean_category,
        ) = values
        next_run = next_run_after(clean_cron, clean_tz, datetime.now(UTC)) if enabled else None
        report_id = uuid4()
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=REPORT_MANAGE,
            )
            org = context.organisation_id
            row = (
                session.execute(
                    text(
                        "INSERT INTO scheduled_reports "
                        "  (id, organisation_id, name, description, report_type, "
                        "   report_config, schedule_cron, schedule_timezone, "
                        "   email_recipients, email_template_category, enabled, "
                        "   next_run_at, created_by_member_id) "
                        "VALUES "
                        "  (:id, :org, :name, :description, :report_type, "
                        "   CAST(:report_config AS jsonb), :cron, :tz, "
                        "   CAST(:recipients AS jsonb), "
                        "   CAST(:category AS email_message_category), :enabled, "
                        "   :next_run, :member) "
                        "RETURNING *"
                    ),
                    {
                        "id": str(report_id),
                        "org": str(org),
                        "name": clean_name,
                        "description": clean_description,
                        "report_type": clean_type,
                        "report_config": json.dumps(clean_config, separators=(",", ":")),
                        "cron": clean_cron,
                        "tz": clean_tz,
                        "recipients": json.dumps(clean_recipients, separators=(",", ":")),
                        "category": clean_category,
                        "enabled": enabled,
                        "next_run": next_run,
                        "member": str(context.membership_id),
                    },
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="scheduled_report.created",
                entity_type="scheduled_report",
                entity_id=report_id,
                details={
                    "name": clean_name,
                    "report_type": clean_type,
                    "enabled": enabled,
                },
            )
            return _report_record(row)

    def update_report(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        report_id: UUID,
        name: str | None = None,
        description: str | None = None,
        report_type: str | None = None,
        report_config: dict[str, Any] | None = None,
        schedule_cron: str | None = None,
        schedule_timezone: str | None = None,
        email_recipients: list[str] | None = None,
        email_template_category: str | None = None,
        enabled: bool | None = None,
    ) -> ScheduledReportRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=REPORT_MANAGE,
            )
            org = context.organisation_id
            existing = self._require_report(
                session, organisation_id=org, report_id=report_id
            )
            new_enabled = existing.enabled if enabled is None else bool(enabled)
            values = self._validate_fields(
                name=existing.name if name is None else name,
                description=existing.description if description is None else description,
                report_type=existing.report_type if report_type is None else report_type,
                report_config=existing.report_config if report_config is None else report_config,
                schedule_cron=existing.schedule_cron if schedule_cron is None else schedule_cron,
                schedule_timezone=(
                    existing.schedule_timezone
                    if schedule_timezone is None
                    else schedule_timezone
                ),
                email_recipients=(
                    existing.email_recipients
                    if email_recipients is None
                    else email_recipients
                ),
                email_template_category=(
                    existing.email_template_category
                    if email_template_category is None
                    else email_template_category
                ),
            )
            (
                clean_name,
                clean_description,
                clean_type,
                clean_config,
                clean_cron,
                clean_tz,
                clean_recipients,
                clean_category,
            ) = values
            next_run = (
                next_run_after(clean_cron, clean_tz, datetime.now(UTC))
                if new_enabled
                else None
            )
            row = (
                session.execute(
                    text(
                        "UPDATE scheduled_reports SET "
                        "  name = :name, description = :description, "
                        "  report_type = :report_type, "
                        "  report_config = CAST(:report_config AS jsonb), "
                        "  schedule_cron = :cron, schedule_timezone = :tz, "
                        "  email_recipients = CAST(:recipients AS jsonb), "
                        "  email_template_category = CAST(:category AS email_message_category), "
                        "  enabled = :enabled, next_run_at = :next_run, updated_at = now() "
                        "WHERE organisation_id = :org AND id = :id RETURNING *"
                    ),
                    {
                        "name": clean_name,
                        "description": clean_description,
                        "report_type": clean_type,
                        "report_config": json.dumps(clean_config, separators=(",", ":")),
                        "cron": clean_cron,
                        "tz": clean_tz,
                        "recipients": json.dumps(clean_recipients, separators=(",", ":")),
                        "category": clean_category,
                        "enabled": new_enabled,
                        "next_run": next_run,
                        "org": str(org),
                        "id": str(report_id),
                    },
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="scheduled_report.updated",
                entity_type="scheduled_report",
                entity_id=report_id,
                details={
                    "name": clean_name,
                    "report_type": clean_type,
                    "enabled": new_enabled,
                },
            )
            return _report_record(row)

    def delete_report(
        self, *, account_id: UUID, organisation_id: UUID, report_id: UUID
    ) -> None:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=REPORT_MANAGE,
            )
            org = context.organisation_id
            self._require_report(session, organisation_id=org, report_id=report_id)
            has_runs = session.execute(
                text(
                    "SELECT 1 FROM scheduled_report_executions "
                    "WHERE organisation_id = :org AND scheduled_report_id = :id LIMIT 1"
                ),
                {"org": str(org), "id": str(report_id)},
            ).first()
            if has_runs is not None:
                raise EmailConflict("scheduled_report_has_executions")
            session.execute(
                text(
                    "DELETE FROM scheduled_reports WHERE organisation_id = :org AND id = :id"
                ),
                {"org": str(org), "id": str(report_id)},
            )
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="scheduled_report.deleted",
                entity_type="scheduled_report",
                entity_id=report_id,
                details={},
            )

    def list_executions(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        report_id: UUID | None = None,
        limit: int = 50,
    ) -> list[ScheduledReportExecutionRecord]:
        limit = max(1, min(100, int(limit)))
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=REPORT_READ,
            )
            rows = (
                session.execute(
                    text(
                        "SELECT * FROM scheduled_report_executions "
                        "WHERE organisation_id = :org "
                        "AND (CAST(:report_id AS uuid) IS NULL "
                        "     OR scheduled_report_id = CAST(:report_id AS uuid)) "
                        "ORDER BY started_at DESC, id DESC LIMIT :limit"
                    ),
                    {
                        "org": str(context.organisation_id),
                        "report_id": str(report_id) if report_id else None,
                        "limit": limit,
                    },
                )
                .mappings()
                .all()
            )
            return [_execution_record(row) for row in rows]

    def run_now(
        self, *, account_id: UUID, organisation_id: UUID, report_id: UUID
    ) -> ScheduledReportExecutionRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=REPORT_MANAGE,
            )
            org = context.organisation_id
            self._require_report(session, organisation_id=org, report_id=report_id)
            execution = self._enqueue_execution(
                session,
                organisation_id=org,
                report_id=report_id,
                scheduled_at=datetime.now(UTC),
                trigger="manual",
            )
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="scheduled_report.run_requested",
                entity_type="scheduled_report",
                entity_id=report_id,
                details={"execution_id": str(execution.id)},
            )
            return execution

    @staticmethod
    def _enqueue_execution(
        session: Session,
        *,
        organisation_id: UUID,
        report_id: UUID,
        scheduled_at: datetime,
        trigger: str,
    ) -> ScheduledReportExecutionRecord:
        execution_id = uuid4()
        job_id = uuid4()
        dedupe_key = f"scheduled-report:{report_id}:{scheduled_at.isoformat()}"
        execution_row = (
            session.execute(
                text(
                    "INSERT INTO scheduled_report_executions "
                    "  (id, organisation_id, scheduled_report_id, scheduled_at, "
                    "   status, worker_job_id) "
                    "VALUES (:id, :org, :report, :scheduled_at, 'queued', :job) "
                    "ON CONFLICT (organisation_id, scheduled_report_id, scheduled_at) "
                    "DO NOTHING RETURNING *"
                ),
                {
                    "id": str(execution_id),
                    "org": str(organisation_id),
                    "report": str(report_id),
                    "scheduled_at": scheduled_at,
                    "job": str(job_id),
                },
            )
            .mappings()
            .first()
        )
        if execution_row is None:
            row = (
                session.execute(
                    text(
                        "SELECT * FROM scheduled_report_executions "
                        "WHERE organisation_id = :org AND scheduled_report_id = :report "
                        "AND scheduled_at = :scheduled_at"
                    ),
                    {
                        "org": str(organisation_id),
                        "report": str(report_id),
                        "scheduled_at": scheduled_at,
                    },
                )
                .mappings()
                .one()
            )
            return _execution_record(row)
        payload = {
            "execution_id": str(execution_id),
            "report_id": str(report_id),
            "scheduled_at": scheduled_at.isoformat(),
            "trigger": trigger,
        }
        inserted_job = session.execute(
            text(
                "INSERT INTO worker_jobs "
                "  (id, organisation_id, job_type, payload, dedupe_key) "
                "VALUES "
                "  (:id, :org, 'generate_report', CAST(:payload AS jsonb), :dedupe) "
                "ON CONFLICT (organisation_id, dedupe_key) "
                "  WHERE dedupe_key IS NOT NULL DO NOTHING RETURNING id"
            ),
            {
                "id": str(job_id),
                "org": str(organisation_id),
                "payload": json.dumps(payload, separators=(",", ":")),
                "dedupe": dedupe_key,
            },
        ).first()
        if inserted_job is None:
            existing_job = session.execute(
                text(
                    "SELECT id FROM worker_jobs "
                    "WHERE organisation_id = :org AND dedupe_key = :dedupe"
                ),
                {"org": str(organisation_id), "dedupe": dedupe_key},
            ).scalar_one()
            job_id = UUID(str(existing_job))
            session.execute(
                text(
                    "UPDATE scheduled_report_executions SET worker_job_id = :job "
                    "WHERE organisation_id = :org AND id = :id"
                ),
                {"job": str(job_id), "org": str(organisation_id), "id": str(execution_id)},
            )
            execution_row = (
                session.execute(
                    text(
                        "SELECT * FROM scheduled_report_executions "
                        "WHERE organisation_id = :org AND id = :id"
                    ),
                    {"org": str(organisation_id), "id": str(execution_id)},
                )
                .mappings()
                .one()
            )
        return _execution_record(execution_row)

    # ----------------------------------------------------------- worker API
    def record_worker_heartbeat(self, **_: Any) -> None:
        return None

    def claim_due_deliveries(
        self,
        *,
        organisation_id: UUID,
        worker_id: str,
        lease_seconds: int = 60,
        limit: int = 20,
    ) -> list[ClaimedScheduledReport]:
        org = organisation_id
        now = datetime.now(UTC)
        with self._factory_for_organisation(org)() as session, session.begin():
            set_tenant_context(session, org)
            expired = (
                session.execute(
                    text(
                        "SELECT id, payload FROM worker_jobs "
                        "WHERE organisation_id = :org AND job_type = 'generate_report' "
                        "AND status = 'processing' AND lease_expires_at <= now() "
                        "AND attempts >= max_attempts "
                        "FOR UPDATE SKIP LOCKED"
                    ),
                    {"org": str(org)},
                )
                .mappings()
                .all()
            )
            for row in expired:
                session.execute(
                    text(
                        "UPDATE worker_jobs SET status = 'dead', claimed_by = NULL, "
                        "  claim_token = NULL, lease_expires_at = NULL, "
                        "  last_error = COALESCE(last_error, 'lease_expired'), "
                        "  completed_at = now(), updated_at = now() "
                        "WHERE organisation_id = :org AND id = :id"
                    ),
                    {"org": str(org), "id": str(row["id"])},
                )
                payload = _load_json(row["payload"])
                execution_id = payload.get("execution_id")
                if execution_id:
                    session.execute(
                        text(
                            "UPDATE scheduled_report_executions SET status = 'failed', "
                            "  completed_at = now(), "
                            "  error = COALESCE(error, 'worker_lease_expired') "
                            "WHERE organisation_id = :org AND id = :id "
                            "AND status IN ('queued','running')"
                        ),
                        {"org": str(org), "id": str(execution_id)},
                    )

            due_schedules = (
                session.execute(
                    text(
                        "SELECT * FROM scheduled_reports "
                        "WHERE organisation_id = :org AND enabled "
                        "  AND next_run_at IS NOT NULL AND next_run_at <= now() "
                        "ORDER BY next_run_at, id LIMIT :limit FOR UPDATE SKIP LOCKED"
                    ),
                    {"org": str(org), "limit": max(1, min(50, int(limit)))},
                )
                .mappings()
                .all()
            )
            for schedule in due_schedules:
                scheduled_at = schedule["next_run_at"] or now
                try:
                    next_run = next_run_after(
                        schedule["schedule_cron"], schedule["schedule_timezone"], now
                    )
                except EmailValidationError:
                    next_run = None
                session.execute(
                    text(
                        "UPDATE scheduled_reports SET next_run_at = :next_run, "
                        "  updated_at = now() WHERE organisation_id = :org AND id = :id"
                    ),
                    {
                        "next_run": next_run,
                        "org": str(org),
                        "id": str(schedule["id"]),
                    },
                )
                self._enqueue_execution(
                    session,
                    organisation_id=org,
                    report_id=schedule["id"],
                    scheduled_at=scheduled_at,
                    trigger="schedule",
                )

            rows = (
                session.execute(
                    text(
                        "WITH due AS ("
                        "  SELECT id FROM worker_jobs "
                        "   WHERE organisation_id = :org "
                        "     AND job_type = 'generate_report' "
                        "     AND attempts < max_attempts "
                        "     AND ((status IN ('pending','failed') "
                        "           AND next_attempt_at <= now() "
                        "           AND (lease_expires_at IS NULL "
                        "                OR lease_expires_at <= now())) "
                        "          OR (status = 'processing' "
                        "              AND lease_expires_at <= now())) "
                        "   ORDER BY next_attempt_at, created_at, id "
                        "   LIMIT :limit FOR UPDATE SKIP LOCKED"
                        ") "
                        "UPDATE worker_jobs j SET status = 'processing', "
                        "  attempts = j.attempts + 1, claimed_by = :worker, "
                        "  claim_token = gen_random_uuid(), "
                        "  lease_expires_at = now() + (:lease || ' seconds')::interval, "
                        "  updated_at = now() "
                        "FROM due WHERE j.id = due.id AND j.organisation_id = :org "
                        "RETURNING j.*"
                    ),
                    {
                        "org": str(org),
                        "worker": worker_id[:128],
                        "lease": str(max(1, int(lease_seconds))),
                        "limit": max(1, int(limit)),
                    },
                )
                .mappings()
                .all()
            )
            claims: list[ClaimedScheduledReport] = []
            for row in rows:
                payload = _load_json(row["payload"])
                execution_id = payload.get("execution_id")
                report_id = payload.get("report_id")
                scheduled_at_raw = payload.get("scheduled_at")
                scheduled_at = None
                if isinstance(scheduled_at_raw, str):
                    try:
                        scheduled_at = datetime.fromisoformat(scheduled_at_raw)
                    except ValueError:
                        scheduled_at = None
                if execution_id:
                    session.execute(
                    text(
                        "UPDATE scheduled_report_executions SET status = 'running', "
                        "  started_at = now(), completed_at = NULL "
                        "WHERE organisation_id = :org AND id = :id "
                        "AND status IN ('queued','failed')"
                    ),
                        {"org": str(org), "id": str(execution_id)},
                    )
                claims.append(
                    ClaimedScheduledReport(
                        organisation_id=org,
                        job_id=row["id"],
                        execution_id=UUID(str(execution_id)) if execution_id else None,
                        report_id=UUID(str(report_id)) if report_id else None,
                        scheduled_at=scheduled_at,
                        attempts=int(row["attempts"]),
                        max_attempts=int(row["max_attempts"]),
                        claim_token=row["claim_token"],
                    )
                )
        return claims

    def _summary_metrics(
        self, session: Session, *, organisation_id: UUID, report_type: str
    ) -> tuple[dict[str, Any], str]:
        metrics: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
        messages: list[str] = []
        if report_type in ("incident_summary", "operational_summary"):
            totals = (
                session.execute(
                    text(
                        "SELECT count(*) AS total, "
                        "  count(*) FILTER (WHERE status NOT IN ('resolved','closed')) AS active, "
                        "  count(*) FILTER (WHERE status = 'resolved' "
                        "    AND resolved_at >= now() - interval '24 hours') AS resolved_24h "
                        "FROM incidents WHERE organisation_id = :org"
                    ),
                    {"org": str(organisation_id)},
                )
                .mappings()
                .one()
            )
            by_status = {
                row[0]: int(row[1])
                for row in session.execute(
                    text(
                        "SELECT status, count(*) FROM incidents WHERE organisation_id = :org "
                        "GROUP BY status ORDER BY status"
                    ),
                    {"org": str(organisation_id)},
                ).all()
            }
            by_severity = {
                row[0]: int(row[1])
                for row in session.execute(
                    text(
                        "SELECT severity, count(*) FROM incidents WHERE organisation_id = :org "
                        "GROUP BY severity ORDER BY severity"
                    ),
                    {"org": str(organisation_id)},
                ).all()
            }
            metrics["incidents_total"] = int(totals["total"] or 0)
            metrics["incidents_active"] = int(totals["active"] or 0)
            metrics["incidents_resolved_24h"] = int(totals["resolved_24h"] or 0)
            metrics["incidents_by_status"] = by_status
            metrics["incidents_by_severity"] = by_severity
            messages.append(
                f"{metrics['incidents_active']} active of {metrics['incidents_total']} incidents "
                f"({metrics['incidents_resolved_24h']} resolved in the last 24 hours)."
            )
        if report_type in ("service_health", "operational_summary"):
            totals = (
                session.execute(
                    text(
                        "SELECT count(DISTINCT s.id) AS total, "
                        "  count(DISTINCT s.id) FILTER (WHERE s.status = 'active') AS active, "
                        "  count(DISTINCT e.service_id) AS monitored "
                        "FROM services s LEFT JOIN monitoring_events e "
                        "  ON e.organisation_id = s.organisation_id AND e.service_id = s.id "
                        " AND e.received_at >= now() - interval '24 hours' "
                        "WHERE s.organisation_id = :org"
                    ),
                    {"org": str(organisation_id)},
                )
                .mappings()
                .one()
            )
            events = int(
                session.execute(
                    text(
                        "SELECT count(*) FROM monitoring_events "
                        "WHERE organisation_id = :org "
                        "AND received_at >= now() - interval '24 hours'"
                    ),
                    {"org": str(organisation_id)},
                ).scalar_one()
                or 0
            )
            metrics["services_total"] = int(totals["total"] or 0)
            metrics["services_active"] = int(totals["active"] or 0)
            metrics["services_monitored_24h"] = int(totals["monitored"] or 0)
            metrics["monitoring_events_24h"] = events
            messages.append(
                f"{metrics['services_active']} active services; "
                f"{metrics['services_monitored_24h']} reported monitoring events "
                f"in the last 24 hours ({events} events)."
            )
        if not messages:
            messages.append("Scheduled report generated.")
        return metrics, " ".join(messages)

    def attempt_claimed(self, claimed: ClaimedScheduledReport) -> str:
        org = claimed.organisation_id
        try:
            with self._factory_for_organisation(org)() as session, session.begin():
                set_tenant_context(session, org)
                if claimed.execution_id is None or claimed.report_id is None:
                    raise EmailNotFound("scheduled_report_not_found")
                execution_row = (
                    session.execute(
                        text(
                            "SELECT * FROM scheduled_report_executions "
                            "WHERE organisation_id = :org AND id = :id FOR UPDATE"
                        ),
                        {"org": str(org), "id": str(claimed.execution_id)},
                    )
                    .mappings()
                    .first()
                )
                if execution_row is None:
                    raise EmailNotFound("scheduled_report_execution_not_found")
                report_row = (
                    session.execute(
                        text(
                            "SELECT * FROM scheduled_reports "
                            "WHERE organisation_id = :org AND id = :id"
                        ),
                        {"org": str(org), "id": str(claimed.report_id)},
                    )
                    .mappings()
                    .first()
                )
                if report_row is None:
                    raise EmailNotFound("scheduled_report_not_found")
                report = _report_record(report_row)
                metrics, message = self._summary_metrics(
                    session, organisation_id=org, report_type=report.report_type
                )
                queued = 0
                recipient_failures = 0
                for recipient in report.email_recipients:
                    result = self._email_store.enqueue_internal(
                        session,
                        organisation_id=org,
                        category=report.email_template_category or "scheduled_report",
                        recipient_email=recipient,
                        variables={
                            "title": report.name,
                            "message": message,
                            "event_type": "scheduled_report",
                        },
                        dedupe_key=(
                            f"scheduled-report:{report.id}:"
                            f"{claim_scheduled_at(claimed).isoformat()}:{recipient.lower()}"
                        ),
                    )
                    if result is None:
                        recipient_failures += 1
                    else:
                        queued += 1
                if queued == len(report.email_recipients):
                    status_value = "success"
                    error = None
                else:
                    status_value = "partial"
                    error = "email_provider_unavailable"
                    if recipient_failures == 0:
                        error = "email_not_queued"
                summary = {**metrics, "queued_emails": queued, "message": message}
                fence = session.execute(
                    text(
                        "UPDATE worker_jobs SET status = 'completed', completed_at = now(), "
                        "  claimed_by = NULL, claim_token = NULL, lease_expires_at = NULL, "
                        "  last_error = NULL, updated_at = now() "
                        "WHERE organisation_id = :org AND id = :id "
                        "  AND status = 'processing' AND claim_token = :token"
                    ),
                    {
                        "org": str(org),
                        "id": str(claimed.job_id),
                        "token": str(claimed.claim_token),
                    },
                )
                if int(fence.rowcount or 0) == 0:
                    raise _LostLease()
                session.execute(
                    text(
                        "UPDATE scheduled_report_executions SET status = :status, "
                        "  completed_at = now(), error = :error, "
                        "  result_summary = CAST(:summary AS jsonb), "
                        "  row_count = :row_count, email_count = :email_count, "
                        "  retry_count = :retry_count "
                        "WHERE organisation_id = :org AND id = :id"
                    ),
                    {
                        "status": status_value,
                        "error": error,
                        "summary": json.dumps(summary, separators=(",", ":")),
                        "row_count": int(metrics.get("incidents_total", 0) or 0),
                        "email_count": queued,
                        "retry_count": max(0, claimed.attempts - 1),
                        "org": str(org),
                        "id": str(claimed.execution_id),
                    },
                )
                session.execute(
                    text(
                        "UPDATE scheduled_reports SET last_run_at = now(), "
                        "  last_run_status = :status, last_run_error = :error, "
                        "  updated_at = now() "
                        "WHERE organisation_id = :org AND id = :id"
                    ),
                    {
                        "status": status_value,
                        "error": error,
                        "org": str(org),
                        "id": str(report.id),
                    },
                )
            return "delivered"
        except _LostLease:
            return "lost_lease"
        except Exception:
            return self._fail_claimed(claimed)

    def _fail_claimed(self, claimed: ClaimedScheduledReport, error: Exception) -> str:
        org = claimed.organisation_id
        permanent = isinstance(error, (EmailNotFound, EmailValidationError))
        dead = claimed.attempts >= claimed.max_attempts or permanent
        new_status = "dead" if dead else "failed"
        delay = max(1, compute_backoff_seconds(claimed.attempts))
        error_code = (
            "scheduled_report_configuration_error"
            if permanent
            else "scheduled_report_generation_failed"
        )
        try:
            with self._factory_for_organisation(org)() as session, session.begin():
                set_tenant_context(session, org)
                fence = session.execute(
                    text(
                        "UPDATE worker_jobs SET status = :status, "
                        "  claimed_by = NULL, claim_token = NULL, lease_expires_at = NULL, "
                        "  next_attempt_at = now() + (:delay || ' seconds')::interval, "
                        "  last_error = :error, "
                        "  completed_at = CASE WHEN :dead THEN now() ELSE NULL END, "
                        "  updated_at = now() "
                        "WHERE organisation_id = :org AND id = :id "
                        "  AND status = 'processing' AND claim_token = :token"
                    ),
                    {
                        "status": new_status,
                        "delay": str(delay),
                        "error": error_code,
                        "dead": dead,
                        "org": str(org),
                        "id": str(claimed.job_id),
                        "token": str(claimed.claim_token),
                    },
                )
                if int(fence.rowcount or 0) == 0:
                    return "lost_lease"
                if claimed.execution_id is not None:
                    session.execute(
                        text(
                            "UPDATE scheduled_report_executions SET status = 'failed', "
                            "  completed_at = now(), error = :error, "
                            "  retry_count = :retry_count "
                            "WHERE organisation_id = :org AND id = :id"
                        ),
                        {
                            "error": error_code,
                            "retry_count": max(0, claimed.attempts - 1),
                            "org": str(org),
                            "id": str(claimed.execution_id),
                        },
                    )
                if claimed.report_id is not None:
                    session.execute(
                        text(
                            "UPDATE scheduled_reports SET last_run_at = now(), "
                            "  last_run_status = 'failed', last_run_error = :error, "
                            "  updated_at = now() "
                            "WHERE organisation_id = :org AND id = :id"
                        ),
                        {
                            "error": error_code,
                            "org": str(org),
                            "id": str(claimed.report_id),
                        },
                    )
            return new_status
        except Exception:
            return "failed"

    def release_claimed(
        self, claimed: ClaimedScheduledReport, *, defer_seconds: int = 0
    ) -> bool:
        org = claimed.organisation_id
        with self._factory_for_organisation(org)() as session, session.begin():
            set_tenant_context(session, org)
            result = session.execute(
                text(
                    "UPDATE worker_jobs SET "
                    "  status = CASE WHEN attempts <= 1 THEN 'pending' ELSE 'failed' END, "
                    "  attempts = GREATEST(attempts - 1, 0), "
                    "  claimed_by = NULL, claim_token = NULL, lease_expires_at = NULL, "
                    "  next_attempt_at = now() + (:delay || ' seconds')::interval, "
                    "  updated_at = now() "
                    "WHERE organisation_id = :org AND id = :id "
                    "  AND status = 'processing' AND claim_token = :token"
                ),
                {
                    "delay": str(max(0, int(defer_seconds))),
                    "org": str(org),
                    "id": str(claimed.job_id),
                    "token": str(claimed.claim_token),
                },
            )
            if int(result.rowcount or 0) != 1:
                return False
            if claimed.execution_id is not None:
                session.execute(
                    text(
                        "UPDATE scheduled_report_executions SET status = 'queued', "
                        "  started_at = now(), completed_at = NULL "
                        "WHERE organisation_id = :org AND id = :id "
                        "AND status IN ('queued','running')"
                    ),
                    {"org": str(org), "id": str(claimed.execution_id)},
                )
            return True


def claim_scheduled_at(claimed: ClaimedScheduledReport) -> datetime:
    return claimed.scheduled_at or datetime.now(UTC)


__all__ = [
    "ClaimedScheduledReport",
    "REPORT_MANAGE",
    "REPORT_READ",
    "REPORT_TYPES",
    "ScheduledReportExecutionRecord",
    "ScheduledReportRecord",
    "ScheduledReportsStore",
    "next_run_after",
    "parse_cron",
    "validate_timezone",
]
