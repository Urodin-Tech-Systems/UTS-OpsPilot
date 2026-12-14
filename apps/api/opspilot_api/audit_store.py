"""Organisation-scoped read access to the tenant audit trail.

Audit rows are written by the inventory, members and transfers stores in
the same transaction as the mutation they describe. This store only reads
``audit_events``: it authorizes with the named ``audit.read`` permission
(owner/admin), sets tenant context under forced RLS, and never inserts,
updates or deletes. Filters are validated here on the server and always
run against ``context.organisation_id`` — the validated tenant, never the
request-supplied selector. Sensitive detail keys are stripped before
anything reaches the API or the CSV export.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from .authz import authorize_organisation

READ_PERMISSION = "audit.read"
EXPORT_LIMIT = 1000
MAX_FILTER_LENGTH = 120

_SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "credential",
    "session",
    "authorization",
    "cookie",
    "private_key",
    "api_key",
    "client_secret",
)


class AuditValidationError(Exception):
    """A filter or pagination value is outside the audit-read contract."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def sanitize_details(details: Any) -> dict[str, Any]:
    """Return a details copy with credential-like keys removed recursively."""
    if not isinstance(details, dict):
        return {}
    clean: dict[str, Any] = {}
    for key, value in details.items():
        lowered = str(key).lower()
        if any(part in lowered for part in _SENSITIVE_KEY_PARTS):
            continue
        if isinstance(value, dict):
            clean[str(key)] = sanitize_details(value)
        elif isinstance(value, list):
            clean[str(key)] = [
                sanitize_details(item) if isinstance(item, dict) else item for item in value
            ]
        else:
            clean[str(key)] = value
    return clean


@dataclass(frozen=True)
class AuditEventRecord:
    id: UUID
    organisation_id: UUID
    actor_member_id: UUID | None
    actor_label: str | None
    action: str
    entity_type: str
    entity_id: UUID | None
    request_id: str | None
    details: dict[str, Any]
    occurred_at: datetime


@dataclass(frozen=True)
class AuditSummary:
    total_events: int
    events_last_24_hours: int
    events_last_7_days: int
    events_last_30_days: int
    distinct_actions: int
    first_event_at: datetime | None
    last_event_at: datetime | None
    by_action: tuple[tuple[str, int], ...]
    by_entity_type: tuple[tuple[str, int], ...]
    by_actor: tuple[tuple[UUID | None, str | None, int], ...]


@dataclass(frozen=True)
class AuditPage:
    items: list[AuditEventRecord]
    total: int


def _validate_filters(
    *,
    action: str | None,
    entity_type: str | None,
    occurred_from: datetime | None,
    occurred_to: datetime | None,
) -> None:
    for value in (action, entity_type):
        if value is not None and (not value.strip() or len(value) > MAX_FILTER_LENGTH):
            raise AuditValidationError("invalid_filter")
    if occurred_from is not None and occurred_to is not None and occurred_from > occurred_to:
        raise AuditValidationError("invalid_date_range")


def _where_clause(prefix: str = "") -> str:
    p = f"{prefix}." if prefix else ""
    return (
        f"WHERE {p}organisation_id = :organisation_id "
        f"  AND (CAST(:action AS text) IS NULL OR {p}action = :action) "
        f"  AND (CAST(:entity_type AS text) IS NULL OR {p}entity_type = :entity_type) "
        f"  AND (CAST(:entity_id AS uuid) IS NULL OR {p}entity_id = CAST(:entity_id AS uuid)) "
        "  AND (CAST(:actor_member_id AS uuid) IS NULL "
        f"       OR {p}actor_member_id = CAST(:actor_member_id AS uuid)) "
        "  AND (CAST(:occurred_from AS timestamptz) IS NULL "
        f"       OR {p}occurred_at >= :occurred_from) "
        "  AND (CAST(:occurred_to AS timestamptz) IS NULL "
        f"       OR {p}occurred_at <= :occurred_to)"
    )


class AuditStore:
    """Read-only tenant audit queries after ``audit.read`` authorization."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        *,
        tenant_resolver: Any | None = None,
    ) -> None:
        # SEC-001: when a tenant resolver is supplied, every operation opens
        # its session on the verified tenant database (tenant_routing.py);
        # the legacy factory path remains for shared-mode tests/demo.
        self._session_factory = session_factory
        self._tenant_resolver = tenant_resolver

    def _factory_for(self, account_id: UUID, organisation_id: UUID):
        if self._tenant_resolver is not None:
            return self._tenant_resolver.session_factory_for(account_id, organisation_id)
        return self._session_factory

    @staticmethod
    def _authorize(session: Session, *, account_id: UUID, organisation_id: UUID):
        return authorize_organisation(
            session,
            account_id=account_id,
            organisation_id=organisation_id,
            permission=READ_PERMISSION,
        )

    def list_events(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        action: str | None = None,
        entity_type: str | None = None,
        entity_id: UUID | None = None,
        actor_member_id: UUID | None = None,
        occurred_from: datetime | None = None,
        occurred_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> AuditPage:
        _validate_filters(
            action=action,
            entity_type=entity_type,
            occurred_from=occurred_from,
            occurred_to=occurred_to,
        )
        params = {
            "action": action,
            "entity_type": entity_type,
            "entity_id": str(entity_id) if entity_id is not None else None,
            "actor_member_id": str(actor_member_id) if actor_member_id is not None else None,
            "occurred_from": occurred_from,
            "occurred_to": occurred_to,
            "limit": limit,
            "offset": offset,
        }
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id
            )
            params["organisation_id"] = str(context.organisation_id)
            total_row = (
                session.execute(
                    text(f"SELECT count(*) AS total FROM audit_events {_where_clause()}"),
                    params,
                )
                .mappings()
                .first()
            )
            rows = (
                session.execute(
                    text(
                        "SELECT e.id, e.organisation_id, e.actor_member_id, "
                        "       COALESCE(m.display_name, m.email) AS actor_label, "
                        "       e.action, e.entity_type, e.entity_id, e.request_id, "
                        "       e.details, e.occurred_at "
                        "  FROM audit_events AS e "
                        "  LEFT JOIN organisation_members AS m "
                        "    ON m.id = e.actor_member_id "
                        "   AND m.organisation_id = e.organisation_id "
                        f"{_where_clause('e')}" + " ORDER BY e.occurred_at DESC, e.id DESC "
                        " LIMIT :limit OFFSET :offset"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
        return AuditPage(
            items=[
                AuditEventRecord(
                    id=row["id"],
                    organisation_id=row["organisation_id"],
                    actor_member_id=row["actor_member_id"],
                    actor_label=row["actor_label"],
                    action=row["action"],
                    entity_type=row["entity_type"],
                    entity_id=row["entity_id"],
                    request_id=row["request_id"],
                    details=sanitize_details(row["details"] or {}),
                    occurred_at=row["occurred_at"],
                )
                for row in rows
            ],
            total=int(total_row["total"]) if total_row is not None else 0,
        )

    def export_events(self, **filters: Any) -> list[AuditEventRecord]:
        """Bounded export set (same filters, no offset) for CSV generation."""
        return self.list_events(
            account_id=filters.pop("account_id"),
            organisation_id=filters.pop("organisation_id"),
            limit=min(int(filters.pop("limit", EXPORT_LIMIT)), EXPORT_LIMIT),
            offset=0,
            **filters,
        ).items

    def get_summary(self, *, account_id: UUID, organisation_id: UUID) -> AuditSummary:
        now = datetime.now(UTC)
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id
            )
            params = {
                "organisation_id": str(context.organisation_id),
                "since_24h": now - timedelta(hours=24),
                "since_7d": now - timedelta(days=7),
                "since_30d": now - timedelta(days=30),
            }
            totals = (
                session.execute(
                    text(
                        "SELECT count(*) AS total, "
                        " count(*) FILTER (WHERE occurred_at >= :since_24h) AS last_24h, "
                        " count(*) FILTER (WHERE occurred_at >= :since_7d) AS last_7d, "
                        " count(*) FILTER (WHERE occurred_at >= :since_30d) AS last_30d, "
                        " count(DISTINCT action) AS distinct_actions, "
                        " min(occurred_at) AS first_at, max(occurred_at) AS last_at "
                        "  FROM audit_events WHERE organisation_id = :organisation_id"
                    ),
                    params,
                )
                .mappings()
                .first()
            )
            actions = (
                session.execute(
                    text(
                        "SELECT action, count(*) AS n FROM audit_events "
                        "WHERE organisation_id = :organisation_id "
                        "GROUP BY action ORDER BY n DESC, action LIMIT 10"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
            entities = (
                session.execute(
                    text(
                        "SELECT entity_type, count(*) AS n FROM audit_events "
                        "WHERE organisation_id = :organisation_id "
                        "GROUP BY entity_type ORDER BY n DESC, entity_type LIMIT 10"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
            actors = (
                session.execute(
                    text(
                        "SELECT e.actor_member_id, "
                        "       COALESCE(m.display_name, m.email) AS actor_label, "
                        "       count(*) AS n "
                        "  FROM audit_events AS e "
                        "  LEFT JOIN organisation_members AS m "
                        "    ON m.id = e.actor_member_id "
                        "   AND m.organisation_id = e.organisation_id "
                        "WHERE e.organisation_id = :organisation_id "
                        "GROUP BY e.actor_member_id, actor_label "
                        "ORDER BY n DESC, actor_label LIMIT 10"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
        assert totals is not None
        return AuditSummary(
            total_events=int(totals["total"]),
            events_last_24_hours=int(totals["last_24h"]),
            events_last_7_days=int(totals["last_7d"]),
            events_last_30_days=int(totals["last_30d"]),
            distinct_actions=int(totals["distinct_actions"]),
            first_event_at=totals["first_at"],
            last_event_at=totals["last_at"],
            by_action=tuple((str(r["action"]), int(r["n"])) for r in actions),
            by_entity_type=tuple((str(r["entity_type"]), int(r["n"])) for r in entities),
            by_actor=tuple((r["actor_member_id"], r["actor_label"], int(r["n"])) for r in actors),
        )


__all__ = [
    "EXPORT_LIMIT",
    "AuditEventRecord",
    "AuditPage",
    "AuditStore",
    "AuditSummary",
    "AuditValidationError",
    "sanitize_details",
]
