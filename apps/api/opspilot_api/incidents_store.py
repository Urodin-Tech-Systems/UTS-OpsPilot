"""Incident Management persistence (MVP 2B).

Lifecycle (deliberately small)::

    open -> acknowledged -> investigating -> resolved -> closed
                     ^            |
                     +-- reopen --+        (resolved -> investigating)

Acknowledge / start-investigation / assign / note / resolve / reopen
require ``incidents.write``; severity changes and closure additionally
require ``incidents.manage`` (owner/admin). Invalid transitions raise
``IncidentsConflict("invalid_transition")`` (409); payload problems
raise ``IncidentsValidationError`` (422).

Monitoring integration: a warning/critical event creates an incident
for its service, or associates with the service's single active
incident (open/acknowledged/investigating) instead of duplicating it,
escalating severity only upward. An ok event is associated as a
recovery signal but NEVER auto-resolves: recovery is a human decision
recorded by resolving the incident. Every meaningful change appends
to ``incident_activity`` and ``audit_events`` in the same transaction.
System (monitoring) activity rows have a NULL actor; manual rows carry
the acting membership id.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .authz import authorize_organisation
from .notifications_store import notify, resolve_recipients
from .request_context import current_request_id

SEVERITIES = {"low", "medium", "high", "critical"}
STATUSES = {"open", "acknowledged", "investigating", "resolved", "closed"}
ACTIVE_STATUSES = ("open", "acknowledged", "investigating")
SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}
# Monitoring event severity -> incident severity on creation/escalation.
EVENT_SEVERITY_TO_INCIDENT = {"warning": "high", "critical": "critical"}

READ = "incidents.read"
WRITE = "incidents.write"
MANAGE = "incidents.manage"


class IncidentsNotFound(Exception):
    """The incident (or referenced record) does not exist in this tenant."""


class IncidentsConflict(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class IncidentsValidationError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class IncidentRecord:
    id: UUID
    organisation_id: UUID
    reference: str
    title: str
    description: str | None
    severity: str
    status: str
    service_id: UUID
    service_identifier: str | None
    service_name: str | None
    site_id: UUID | None
    site_name: str | None
    asset_id: UUID | None
    asset_name: str | None
    source: str
    triggering_event_id: UUID | None
    creator_member_id: UUID | None
    creator_label: str | None
    assignee_member_id: UUID | None
    assignee_label: str | None
    acknowledged_at: datetime | None
    resolved_at: datetime | None
    resolution_summary: str | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    event_count: int = 0


@dataclass(frozen=True)
class IncidentActivityRecord:
    id: UUID
    incident_id: UUID
    actor_member_id: UUID | None
    actor_label: str | None
    action: str
    note: str | None
    from_status: str | None
    to_status: str | None
    from_severity: str | None
    to_severity: str | None
    related_event_id: UUID | None
    created_at: datetime


@dataclass(frozen=True)
class IncidentEventRecord:
    event_id: UUID
    source_event_id: str
    event_type: str
    severity: str
    message: str | None
    occurred_at: datetime
    received_at: datetime
    associated_at: datetime


@dataclass(frozen=True)
class IncidentPage:
    items: list[IncidentRecord]
    total: int
    active_total: int
    high_total: int
    unassigned_total: int


def _translate(exc: IntegrityError) -> Exception:
    sqlstate = getattr(exc.orig, "sqlstate", None)
    if sqlstate == "23505":
        return IncidentsConflict("duplicate_reference")
    if sqlstate == "23503":
        return IncidentsValidationError("invalid_reference")
    if sqlstate == "23514":
        return IncidentsValidationError("constraint_violation")
    return IncidentsValidationError("constraint_violation")


_SELECT = """
    SELECT i.id, i.organisation_id, i.reference, i.title, i.description,
           i.severity, i.status, i.service_id, svc.identifier AS service_identifier,
           svc.name AS service_name, i.site_id, st.name AS site_name,
           i.asset_id, a.name AS asset_name, i.source, i.triggering_event_id,
           i.creator_member_id, cm.display_name AS creator_label,
           i.assignee_member_id, am.display_name AS assignee_label,
           i.acknowledged_at, i.resolved_at, i.resolution_summary, i.closed_at,
           i.created_at, i.updated_at,
           (SELECT count(*) FROM incident_events ie
             WHERE ie.incident_id = i.id AND ie.organisation_id = i.organisation_id)
             AS event_count
      FROM incidents i
      JOIN services svc
        ON svc.id = i.service_id AND svc.organisation_id = i.organisation_id
      LEFT JOIN sites st
        ON st.id = i.site_id AND st.organisation_id = i.organisation_id
      LEFT JOIN assets a
        ON a.id = i.asset_id AND a.organisation_id = i.organisation_id
      LEFT JOIN organisation_members cm
        ON cm.id = i.creator_member_id AND cm.organisation_id = i.organisation_id
      LEFT JOIN organisation_members am
        ON am.id = i.assignee_member_id AND am.organisation_id = i.organisation_id
"""


def _record(row: Any) -> IncidentRecord:
    return IncidentRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        reference=row["reference"],
        title=row["title"],
        description=row["description"],
        severity=row["severity"],
        status=row["status"],
        service_id=row["service_id"],
        service_identifier=row["service_identifier"],
        service_name=row["service_name"],
        site_id=row["site_id"],
        site_name=row["site_name"],
        asset_id=row["asset_id"],
        asset_name=row["asset_name"],
        source=row["source"],
        triggering_event_id=row["triggering_event_id"],
        creator_member_id=row["creator_member_id"],
        creator_label=row["creator_label"],
        assignee_member_id=row["assignee_member_id"],
        assignee_label=row["assignee_label"],
        acknowledged_at=row["acknowledged_at"],
        resolved_at=row["resolved_at"],
        resolution_summary=row["resolution_summary"],
        closed_at=row["closed_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        event_count=int(row["event_count"] or 0),
    )


def _search_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class IncidentsStore:
    """Tenant incident operations after verified-session authorization."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        *,
        tenant_resolver: Any | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._tenant_resolver = tenant_resolver

    def _factory_for(self, account_id: UUID, organisation_id: UUID):
        if self._tenant_resolver is not None:
            return self._tenant_resolver.session_factory_for(account_id, organisation_id)
        return self._session_factory

    @staticmethod
    def _authorize(session: Session, *, account_id: UUID, organisation_id: UUID, permission: str):
        return authorize_organisation(
            session, account_id=account_id, organisation_id=organisation_id, permission=permission
        )

    # ---------------------------------------------------------- helpers
    @staticmethod
    def _audit(
        session: Session,
        *,
        organisation_id: UUID,
        actor_member_id: UUID | None,
        action: str,
        incident_id: UUID,
        details: dict[str, Any] | None = None,
    ) -> None:
        session.execute(
            text(
                "INSERT INTO audit_events "
                "  (organisation_id, actor_member_id, action, entity_type, "
                "   entity_id, request_id, details) "
                "VALUES "
                "  (:organisation_id, :actor_member_id, :action, 'incident', "
                "   :entity_id, :request_id, CAST(:details AS jsonb))"
            ),
            {
                "organisation_id": str(organisation_id),
                "actor_member_id": str(actor_member_id) if actor_member_id else None,
                "action": action,
                "entity_id": str(incident_id),
                "request_id": current_request_id() or uuid4().hex,
                "details": json.dumps(details or {}, separators=(",", ":")),
            },
        )

    @staticmethod
    def _incident_recipients(
        session: Session,
        *,
        organisation_id: UUID,
        record: IncidentRecord,
        actor_member_id: UUID | None,
        roles: tuple[str, ...] = (),
        include_assignee: bool = True,
        include_creator: bool = True,
    ) -> list[UUID]:
        ids: list[Any] = []
        if include_assignee and record.assignee_member_id:
            ids.append(record.assignee_member_id)
        if include_creator and record.creator_member_id:
            ids.append(record.creator_member_id)
        return resolve_recipients(
            session,
            organisation_id=organisation_id,
            roles=roles,
            member_ids=ids,
            exclude_member_id=actor_member_id,
        )


    @staticmethod
    def _emit_ops(
        session: Session,
        *,
        organisation_id: UUID,
        event_type: str,
        incident_id: UUID,
        reference: str,
        severity: str,
        status: str,
        service_id: UUID,
        dedupe_ref: str,
    ) -> None:
        """MVP 2D: fan out to outbound webhooks/automation (best effort)."""
        try:
            from .integrations_store import emit_ops_event

            with session.begin_nested():
                emit_ops_event(
                    session,
                    organisation_id=organisation_id,
                    event_type=event_type,
                    payload={
                        "incident_id": str(incident_id),
                        "reference": reference,
                        "severity": severity,
                        "status": status,
                        "service_id": str(service_id),
                    },
                    source="user",
                    dedupe_ref=dedupe_ref,
                )
        except Exception:
            pass

    @staticmethod
    def _activity(
        session: Session,
        *,
        organisation_id: UUID,
        incident_id: UUID,
        actor_member_id: UUID | None,
        action: str,
        note: str | None = None,
        from_status: str | None = None,
        to_status: str | None = None,
        from_severity: str | None = None,
        to_severity: str | None = None,
        related_event_id: UUID | None = None,
    ) -> None:
        session.execute(
            text(
                "INSERT INTO incident_activity "
                "  (organisation_id, incident_id, actor_member_id, action, note, "
                "   from_status, to_status, from_severity, to_severity, related_event_id) "
                "VALUES (:org,:incident,:actor,:action,:note,:fs,:ts,:fsev,:tsev,:event)"
            ),
            {
                "org": str(organisation_id),
                "incident": str(incident_id),
                "actor": str(actor_member_id) if actor_member_id else None,
                "action": action,
                "note": note,
                "fs": from_status,
                "ts": to_status,
                "fsev": from_severity,
                "tsev": to_severity,
                "event": str(related_event_id) if related_event_id else None,
            },
        )

    def _fetch(
        self, session: Session, *, organisation_id: UUID, incident_id: UUID
    ) -> IncidentRecord | None:
        row = (
            session.execute(
                text(_SELECT + " WHERE i.organisation_id = :org AND i.id = :iid"),
                {"org": str(organisation_id), "iid": str(incident_id)},
            )
            .mappings()
            .first()
        )
        return _record(row) if row else None

    def _require(
        self, session: Session, *, organisation_id: UUID, incident_id: UUID
    ) -> IncidentRecord:
        record = self._fetch(session, organisation_id=organisation_id, incident_id=incident_id)
        if record is None:
            raise IncidentsNotFound("incident_not_found")
        return record

    @staticmethod
    def _require_active_member(
        session: Session, *, organisation_id: UUID, member_id: UUID | None, code: str
    ) -> None:
        if member_id is None:
            return
        row = (
            session.execute(
                text(
                    "SELECT status FROM organisation_members "
                    "WHERE organisation_id = :org AND id = :member"
                ),
                {"org": str(organisation_id), "member": str(member_id)},
            )
            .mappings()
            .first()
        )
        if row is None or row["status"] != "active":
            raise IncidentsValidationError(code)

    @staticmethod
    def _next_reference(session: Session) -> str:
        value = session.execute(text("SELECT nextval('incidents_reference_seq')")).scalar_one()
        return f"INC-{int(value):06d}"

    # ---------------------------------------------------------- listing
    def list_incidents(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        status: str | None = None,
        severity: str | None = None,
        service_id: UUID | None = None,
        assignee_member_id: UUID | None = None,
        unassigned: bool = False,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> IncidentPage:
        if status is not None and status not in STATUSES:
            raise IncidentsValidationError("invalid_status")
        if severity is not None and severity not in SEVERITIES:
            raise IncidentsValidationError("invalid_severity")
        term = search.strip() if search and search.strip() else None
        pattern = _search_pattern(term) if term else None
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            params: dict[str, Any] = {
                "org": str(context.organisation_id),
                "status": status,
                "severity": severity,
                "service_id": str(service_id) if service_id else None,
                "assignee": str(assignee_member_id) if assignee_member_id else None,
                "unassigned": unassigned,
                "pattern": pattern,
                "limit": limit,
                "offset": offset,
            }
            where = (
                "WHERE i.organisation_id = :org "
                "AND (CAST(:status AS text) IS NULL OR i.status = :status) "
                "AND (CAST(:severity AS text) IS NULL OR i.severity = :severity) "
                "AND (CAST(:service_id AS text) IS NULL OR i.service_id = CAST(:service_id AS uuid)) "  # noqa: E501
                "AND (CAST(:assignee AS text) IS NULL OR i.assignee_member_id = CAST(:assignee AS uuid)) "  # noqa: E501
                "AND (CAST(:unassigned AS boolean) = false OR i.assignee_member_id IS NULL) "
                "AND (CAST(:pattern AS text) IS NULL OR ("
                "  i.title ILIKE :pattern ESCAPE '\\' "
                "  OR i.reference ILIKE :pattern ESCAPE '\\' "
                "  OR COALESCE(i.description,'') ILIKE :pattern ESCAPE '\\')) "
            )
            total = session.execute(text("SELECT count(*) FROM incidents i " + where), params).scalar_one()  # noqa: E501
            rows = (
                session.execute(
                    text(
                        _SELECT
                        + where
                        + " ORDER BY CASE i.severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
                        "WHEN 'medium' THEN 2 ELSE 3 END, i.created_at DESC, i.id "
                        "LIMIT :limit OFFSET :offset"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
            summary = (
                session.execute(
                    text(
                        "SELECT count(*) FILTER (WHERE status IN ('open','acknowledged','investigating')) AS active_total, "  # noqa: E501
                        "count(*) FILTER (WHERE severity IN ('critical','high') AND status IN ('open','acknowledged','investigating')) AS high_total, "  # noqa: E501
                        "count(*) FILTER (WHERE assignee_member_id IS NULL AND status IN ('open','acknowledged','investigating')) AS unassigned_total "  # noqa: E501
                        "FROM incidents WHERE organisation_id = :org"
                    ),
                    {"org": str(context.organisation_id)},
                )
                .mappings()
                .first()
            )
        return IncidentPage(
            items=[_record(r) for r in rows],
            total=int(total),
            active_total=int(summary["active_total"] or 0),
            high_total=int(summary["high_total"] or 0),
            unassigned_total=int(summary["unassigned_total"] or 0),
        )

    def get_incident(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID
    ) -> IncidentRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            return self._require(
                session, organisation_id=context.organisation_id, incident_id=incident_id
            )

    def list_activity(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID
    ) -> list[IncidentActivityRecord]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            self._require(session, organisation_id=context.organisation_id, incident_id=incident_id)
            rows = (
                session.execute(
                    text(
                        "SELECT a.id, a.incident_id, a.actor_member_id, "
                        "COALESCE(m.display_name, m.email) AS actor_label, a.action, a.note, "
                        "a.from_status, a.to_status, a.from_severity, a.to_severity, "
                        "a.related_event_id, a.created_at "
                        "FROM incident_activity a "
                        "LEFT JOIN organisation_members m "
                        "  ON m.id = a.actor_member_id AND m.organisation_id = a.organisation_id "
                        "WHERE a.organisation_id = :org AND a.incident_id = :iid "
                        "ORDER BY a.created_at, a.id"
                    ),
                    {"org": str(context.organisation_id), "iid": str(incident_id)},
                )
                .mappings()
                .all()
            )
        return [
            IncidentActivityRecord(
                id=r["id"],
                incident_id=r["incident_id"],
                actor_member_id=r["actor_member_id"],
                actor_label=r["actor_label"],
                action=r["action"],
                note=r["note"],
                from_status=r["from_status"],
                to_status=r["to_status"],
                from_severity=r["from_severity"],
                to_severity=r["to_severity"],
                related_event_id=r["related_event_id"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def list_incident_events(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID
    ) -> list[IncidentEventRecord]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            self._require(session, organisation_id=context.organisation_id, incident_id=incident_id)
            rows = (
                session.execute(
                    text(
                        "SELECT e.id AS event_id, e.source_event_id, e.event_type, e.severity, "
                        "e.message, e.occurred_at, e.received_at, ie.associated_at "
                        "FROM incident_events ie "
                        "JOIN monitoring_events e "
                        "  ON e.id = ie.event_id AND e.organisation_id = ie.organisation_id "
                        "WHERE ie.organisation_id = :org AND ie.incident_id = :iid "
                        "ORDER BY e.occurred_at, e.received_at, e.id"
                    ),
                    {"org": str(context.organisation_id), "iid": str(incident_id)},
                )
                .mappings()
                .all()
            )
        return [
            IncidentEventRecord(
                event_id=r["event_id"],
                source_event_id=r["source_event_id"],
                event_type=r["event_type"],
                severity=r["severity"],
                message=r["message"],
                occurred_at=r["occurred_at"],
                received_at=r["received_at"],
                associated_at=r["associated_at"],
            )
            for r in rows
        ]

    # ---------------------------------------------------------- creation
    def _insert_incident(
        self,
        session: Session,
        *,
        organisation_id: UUID,
        title: str,
        description: str | None,
        severity: str,
        service_id: UUID,
        site_id: UUID | None,
        asset_id: UUID | None,
        source: str,
        triggering_event_id: UUID | None,
        creator_member_id: UUID | None,
        assignee_member_id: UUID | None,
    ) -> IncidentRecord:
        reference = self._next_reference(session)
        incident_id = uuid4()
        try:
            session.execute(
                text(
                    "INSERT INTO incidents (id, organisation_id, reference, title, description, "
                    "severity, status, service_id, site_id, asset_id, source, "
                    "triggering_event_id, creator_member_id, assignee_member_id) "
                    "VALUES (:id,:org,:ref,:title,:desc,:sev,'open',:sid,:site,:asset,"
                    ":source,:trig,:creator,:assignee)"
                ),
                {
                    "id": str(incident_id),
                    "org": str(organisation_id),
                    "ref": reference,
                    "title": title,
                    "desc": description,
                    "sev": severity,
                    "sid": str(service_id),
                    "site": str(site_id) if site_id else None,
                    "asset": str(asset_id) if asset_id else None,
                    "source": source,
                    "trig": str(triggering_event_id) if triggering_event_id else None,
                    "creator": str(creator_member_id) if creator_member_id else None,
                    "assignee": str(assignee_member_id) if assignee_member_id else None,
                },
            )
        except IntegrityError as exc:
            raise _translate(exc) from None
        if triggering_event_id is not None:
            session.execute(
                text(
                    "INSERT INTO incident_events (organisation_id, incident_id, event_id) "
                    "VALUES (:org,:incident,:event) ON CONFLICT (event_id) DO NOTHING"
                ),
                {
                    "org": str(organisation_id),
                    "incident": str(incident_id),
                    "event": str(triggering_event_id),
                },
            )
        return self._require(session, organisation_id=organisation_id, incident_id=incident_id)

    def create_incident(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        title: str,
        description: str | None,
        severity: str,
        service_id: UUID,
        site_id: UUID | None,
        asset_id: UUID | None,
        assignee_member_id: UUID | None,
    ) -> IncidentRecord:
        if severity not in SEVERITIES:
            raise IncidentsValidationError("invalid_severity")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            service = (
                session.execute(
                    text("SELECT status, primary_site_id FROM services WHERE organisation_id=:org AND id=:sid"),  # noqa: E501
                    {"org": str(org), "sid": str(service_id)},
                )
                .mappings()
                .first()
            )
            if service is None or service["status"] != "active":
                raise IncidentsValidationError("invalid_service")
            effective_site = site_id if site_id is not None else service["primary_site_id"]
            if effective_site is not None:
                site = (
                    session.execute(
                        text("SELECT status FROM sites WHERE organisation_id=:org AND id=:site"),
                        {"org": str(org), "site": str(effective_site)},
                    )
                    .mappings()
                    .first()
                )
                if site is None or site["status"] != "active":
                    raise IncidentsValidationError("invalid_site")
            if asset_id is not None:
                linked = session.execute(
                    text(
                        "SELECT asset_id FROM service_assets "
                        "WHERE organisation_id=:org AND service_id=:sid AND asset_id=:aid"
                    ),
                    {"org": str(org), "sid": str(service_id), "aid": str(asset_id)},
                ).first()
                if linked is None:
                    raise IncidentsValidationError("invalid_asset")
            self._require_active_member(
                session, organisation_id=org, member_id=assignee_member_id, code="invalid_assignee"
            )
            record = self._insert_incident(
                session,
                organisation_id=org,
                title=title.strip(),
                description=description,
                severity=severity,
                service_id=service_id,
                site_id=effective_site,
                asset_id=asset_id,
                source="manual",
                triggering_event_id=None,
                creator_member_id=context.membership_id,
                assignee_member_id=assignee_member_id,
            )
            self._activity(
                session,
                organisation_id=org,
                incident_id=record.id,
                actor_member_id=context.membership_id,
                action="created",
                note="Incident created manually.",
                to_status="open",
                to_severity=severity,
            )
            self._audit(
                session,
                organisation_id=org,
                actor_member_id=context.membership_id,
                action="incident.created",
                incident_id=record.id,
                details={"reference": record.reference, "severity": severity, "source": "manual"},
            )
            notify(
                session,
                organisation_id=org,
                recipients=self._incident_recipients(
                    session, organisation_id=org, record=record,
                    actor_member_id=context.membership_id,
                    roles=("owner", "admin"), include_creator=False,
                ),
                category="incidents", event_type="incident_created",
                title=f"Incident {record.reference} created",
                message=f"{record.service_name or 'Service'}: {record.title}",
                incident_id=record.id, service_id=record.service_id,
                dedupe_key=f"incident:{record.id}:created",
            )
            self._emit_ops(
                session, organisation_id=org,
                event_type="incident.created",
                incident_id=record.id,
                reference=record.reference,
                severity=severity,
                status="open",
                service_id=record.service_id,
                dedupe_ref=f"incident:{record.id}:created",
            )
        return record

    def create_incident_from_event(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        service_id: UUID,
        event_id: UUID,
    ) -> tuple[IncidentRecord, bool]:
        """Create (or reuse) the incident for a monitoring event.

        Returns ``(record, created)``. Idempotent: an event already
        associated with an incident returns that incident; a service
        with an active incident associates the event there instead of
        opening a duplicate.
        """
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            event = (
                session.execute(
                    text(
                        "SELECT id, severity, message, asset_id FROM monitoring_events "
                        "WHERE organisation_id=:org AND id=:eid AND service_id=:sid"
                    ),
                    {"org": str(org), "eid": str(event_id), "sid": str(service_id)},
                )
                .mappings()
                .first()
            )
            if event is None:
                raise IncidentsNotFound("monitoring_event_not_found")
            if event["severity"] not in EVENT_SEVERITY_TO_INCIDENT:
                raise IncidentsValidationError("event_not_incidentable")
            existing = session.execute(
                text("SELECT incident_id FROM incident_events WHERE organisation_id=:org AND event_id=:eid"),  # noqa: E501
                {"org": str(org), "eid": str(event_id)},
            ).first()
            if existing is not None:
                return (
                    self._require(session, organisation_id=org, incident_id=existing[0]),
                    False,
                )
            service = (
                session.execute(
                    text("SELECT name, status, primary_site_id FROM services WHERE organisation_id=:org AND id=:sid"),  # noqa: E501
                    {"org": str(org), "sid": str(service_id)},
                )
                .mappings()
                .first()
            )
            if service is None or service["status"] != "active":
                raise IncidentsValidationError("invalid_service")
            target_severity = EVENT_SEVERITY_TO_INCIDENT[event["severity"]]
            active = self._active_incident_for_service(
                session, organisation_id=org, service_id=service_id
            )
            if active is not None:
                self._associate_event(
                    session,
                    organisation_id=org,
                    incident=active,
                    event_id=event_id,
                    event_severity=event["severity"],
                    actor_member_id=context.membership_id,
                )
                return (
                    self._require(session, organisation_id=org, incident_id=active.id),
                    False,
                )
            record = self._insert_incident(
                session,
                organisation_id=org,
                title=f"{service['name']}: {event['severity']} monitoring alert"[:200],
                description=event["message"],
                severity=target_severity,
                service_id=service_id,
                site_id=service["primary_site_id"],
                asset_id=event["asset_id"],
                source="monitoring",
                triggering_event_id=event_id,
                creator_member_id=None,
                assignee_member_id=None,
            )
            self._activity(
                session,
                organisation_id=org,
                incident_id=record.id,
                actor_member_id=context.membership_id,
                action="created",
                note="Incident created from monitoring event.",
                to_status="open",
                to_severity=target_severity,
                related_event_id=event_id,
            )
            self._audit(
                session,
                organisation_id=org,
                actor_member_id=context.membership_id,
                action="incident.created",
                incident_id=record.id,
                details={
                    "reference": record.reference,
                    "severity": target_severity,
                    "source": "monitoring",
                },
            )
            notify(
                session,
                organisation_id=org,
                recipients=self._incident_recipients(
                    session, organisation_id=org, record=record,
                    actor_member_id=context.membership_id,
                    roles=("owner", "admin"), include_assignee=False, include_creator=False,
                ),
                category="incidents", event_type="incident_created",
                title=f"Incident {record.reference} created",
                message=f"{service['name']}: {record.title}",
                incident_id=record.id, service_id=record.service_id,
                dedupe_key=f"incident:{record.id}:created",
            )
            self._emit_ops(
                session, organisation_id=org,
                event_type="incident.created",
                incident_id=record.id,
                reference=record.reference,
                severity=target_severity,
                status="open",
                service_id=record.service_id,
                dedupe_ref=f"incident:{record.id}:created",
            )
        return record, True

    @staticmethod
    def _active_incident_for_service(
        session: Session, *, organisation_id: UUID, service_id: UUID
    ) -> IncidentRecord | None:
        row = (
            session.execute(
                text(
                    _SELECT
                    + " WHERE i.organisation_id = :org AND i.service_id = :sid "
                    "AND i.status IN ('open','acknowledged','investigating') "
                    "ORDER BY i.created_at, i.id LIMIT 1"
                ),
                {"org": str(organisation_id), "sid": str(service_id)},
            )
            .mappings()
            .first()
        )
        return _record(row) if row else None

    def _associate_event(
        self,
        session: Session,
        *,
        organisation_id: UUID,
        incident: IncidentRecord,
        event_id: UUID,
        event_severity: str,
        actor_member_id: UUID | None,
    ) -> None:
        session.execute(
            text(
                "INSERT INTO incident_events (organisation_id, incident_id, event_id) "
                "VALUES (:org,:incident,:event) ON CONFLICT (event_id) DO NOTHING"
            ),
            {
                "org": str(organisation_id),
                "incident": str(incident.id),
                "event": str(event_id),
            },
        )
        action = (
            "monitoring_recovery_observed"
            if event_severity == "ok"
            else "monitoring_event_associated"
        )
        self._activity(
            session,
            organisation_id=organisation_id,
            incident_id=incident.id,
            actor_member_id=actor_member_id,
            action=action,
            note="Monitoring event associated with this incident.",
            related_event_id=event_id,
        )
        self._audit(
            session,
            organisation_id=organisation_id,
            actor_member_id=actor_member_id,
            action=f"incident.{action}",
            incident_id=incident.id,
            details={"reference": incident.reference, "event_severity": event_severity},
        )
        mapped = EVENT_SEVERITY_TO_INCIDENT.get(event_severity)
        if mapped and SEVERITY_RANK[mapped] > SEVERITY_RANK[incident.severity]:
            session.execute(
                text(
                    "UPDATE incidents SET severity=:sev, updated_at=now() "
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {"sev": mapped, "org": str(organisation_id), "iid": str(incident.id)},
            )
            self._activity(
                session,
                organisation_id=organisation_id,
                incident_id=incident.id,
                actor_member_id=actor_member_id,
                action="severity_changed",
                note="Severity escalated by monitoring event.",
                from_severity=incident.severity,
                to_severity=mapped,
                related_event_id=event_id,
            )
            self._audit(
                session,
                organisation_id=organisation_id,
                actor_member_id=actor_member_id,
                action="incident.severity_changed",
                incident_id=incident.id,
                details={
                    "reference": incident.reference,
                    "from_severity": incident.severity,
                    "to_severity": mapped,
                },
            )
            notify(
                session,
                organisation_id=organisation_id,
                recipients=self._incident_recipients(
                    session, organisation_id=organisation_id, record=incident,
                    actor_member_id=actor_member_id, roles=("owner", "admin"),
                ),
                category="incidents", event_type="severity_escalated",
                title=f"Incident {incident.reference} severity {incident.severity} -> {mapped}",
                message=incident.title,
                incident_id=incident.id, service_id=incident.service_id,
                dedupe_key=f"incident:{incident.id}:severity:{incident.severity}->{mapped}:{event_id}",
            )
            self._emit_ops(
                session, organisation_id=organisation_id,
                event_type="incident.severity_changed",
                incident_id=incident.id,
                reference=incident.reference,
                severity=mapped,
                status=incident.status,
                service_id=incident.service_id,
                dedupe_ref=f"incident:{incident.id}:severity:{mapped}:{event_id}",
            )

    # ---------------------------------------------------------- lifecycle
    def _transition(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        incident_id: UUID,
        permission: str,
        allowed_from: tuple[str, ...],
        apply,
    ) -> IncidentRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=permission  # noqa: E501
            )
            org = context.organisation_id
            record = self._require(session, organisation_id=org, incident_id=incident_id)
            if record.status not in allowed_from:
                raise IncidentsConflict("invalid_transition")
            apply(session, org, context.membership_id, record)
            return self._require(session, organisation_id=org, incident_id=incident_id)

    def acknowledge(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID
    ) -> IncidentRecord:
        def apply(session, org, actor, record):
            session.execute(
                text(
                    "UPDATE incidents SET status='acknowledged', acknowledged_at=now(), "
                    "acknowledged_by_member_id=:actor, updated_at=now() "
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {"actor": str(actor), "org": str(org), "iid": str(record.id)},
            )
            self._activity(
                session, organisation_id=org, incident_id=record.id, actor_member_id=actor,
                action="acknowledged", from_status=record.status, to_status="acknowledged",
            )
            self._audit(
                session, organisation_id=org, actor_member_id=actor,
                action="incident.acknowledged", incident_id=record.id,
                details={"reference": record.reference, "from_status": record.status},
            )
            notify(
                session, organisation_id=org,
                recipients=self._incident_recipients(
                    session, organisation_id=org, record=record, actor_member_id=actor,
                ),
                category="incidents", event_type="incident_acknowledged",
                title=f"Incident {record.reference} acknowledged",
                message=record.title, incident_id=record.id, service_id=record.service_id,
                dedupe_key=f"incident:{record.id}:acknowledged:{record.updated_at.isoformat()}",
            )
            self._emit_ops(
                session, organisation_id=org,
                event_type="incident.acknowledged",
                incident_id=record.id,
                reference=record.reference,
                severity=record.severity,
                status="acknowledged",
                service_id=record.service_id,
                dedupe_ref=f"incident:{record.id}:acknowledged:{record.updated_at.isoformat()}",
            )

        return self._transition(
            account_id=account_id, organisation_id=organisation_id, incident_id=incident_id,
            permission=WRITE, allowed_from=("open",), apply=apply,
        )

    def start_investigation(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID
    ) -> IncidentRecord:
        def apply(session, org, actor, record):
            # Acknowledging implicitly: investigation implies acknowledged.
            session.execute(
                text(
                    "UPDATE incidents SET status='investigating', "
                    "acknowledged_at=COALESCE(acknowledged_at, now()), "
                    "acknowledged_by_member_id=COALESCE(acknowledged_by_member_id, :actor), "
                    "updated_at=now() WHERE organisation_id=:org AND id=:iid"
                ),
                {"actor": str(actor), "org": str(org), "iid": str(record.id)},
            )
            self._activity(
                session, organisation_id=org, incident_id=record.id, actor_member_id=actor,
                action="investigation_started", from_status=record.status,
                to_status="investigating",
            )
            self._audit(
                session, organisation_id=org, actor_member_id=actor,
                action="incident.investigation_started", incident_id=record.id,
                details={"reference": record.reference, "from_status": record.status},
            )

        return self._transition(
            account_id=account_id, organisation_id=organisation_id, incident_id=incident_id,
            permission=WRITE, allowed_from=("open", "acknowledged"), apply=apply,
        )

    def resolve(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID, summary: str
    ) -> IncidentRecord:
        cleaned = summary.strip() if summary else ""
        if not cleaned or len(cleaned) > 2000:
            raise IncidentsValidationError("invalid_resolution_summary")

        def apply(session, org, actor, record):
            session.execute(
                text(
                    "UPDATE incidents SET status='resolved', resolved_at=now(), "
                    "acknowledged_at=COALESCE(acknowledged_at, now()), "
                    "acknowledged_by_member_id=COALESCE(acknowledged_by_member_id, :actor), "
                    "resolved_by_member_id=:actor, resolution_summary=:summary, updated_at=now() "  # noqa: E501
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {
                    "actor": str(actor),
                    "summary": cleaned,
                    "org": str(org),
                    "iid": str(record.id),
                },
            )
            self._activity(
                session, organisation_id=org, incident_id=record.id, actor_member_id=actor,
                action="resolved", note=cleaned, from_status=record.status, to_status="resolved",
            )
            self._audit(
                session, organisation_id=org, actor_member_id=actor,
                action="incident.resolved", incident_id=record.id,
                details={"reference": record.reference, "from_status": record.status},
            )
            notify(
                session, organisation_id=org,
                recipients=self._incident_recipients(
                    session, organisation_id=org, record=record, actor_member_id=actor,
                ),
                category="incidents", event_type="incident_resolved",
                title=f"Incident {record.reference} resolved",
                message=cleaned, incident_id=record.id, service_id=record.service_id,
                dedupe_key=f"incident:{record.id}:resolved:{record.updated_at.isoformat()}",
            )
            self._emit_ops(
                session, organisation_id=org,
                event_type="incident.resolved",
                incident_id=record.id,
                reference=record.reference,
                severity=record.severity,
                status="resolved",
                service_id=record.service_id,
                dedupe_ref=f"incident:{record.id}:resolved:{record.updated_at.isoformat()}",
            )

        return self._transition(
            account_id=account_id, organisation_id=organisation_id, incident_id=incident_id,
            permission=WRITE, allowed_from=ACTIVE_STATUSES, apply=apply,
        )

    def reopen(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID, reason: str | None = None  # noqa: E501
    ) -> IncidentRecord:
        def apply(session, org, actor, record):
            note = (reason.strip() if reason and reason.strip() else None)
            if note and len(note) > 2000:
                raise IncidentsValidationError("invalid_reason")
            prior_summary = record.resolution_summary
            session.execute(
                text(
                    "UPDATE incidents SET status='investigating', resolved_at=NULL, "
                    "resolved_by_member_id=NULL, resolution_summary=NULL, updated_at=now() "
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {"org": str(org), "iid": str(record.id)},
            )
            activity_note = note
            if prior_summary:
                activity_note = (
                    f"Prior resolution: {prior_summary}" + (f". {note}" if note else "")
                )[:2000]
            self._activity(
                session, organisation_id=org, incident_id=record.id, actor_member_id=actor,
                action="reopened", note=activity_note, from_status="resolved",
                to_status="investigating",
            )
            self._audit(
                session, organisation_id=org, actor_member_id=actor,
                action="incident.reopened", incident_id=record.id,
                details={"reference": record.reference},
            )
            notify(
                session, organisation_id=org,
                recipients=self._incident_recipients(
                    session, organisation_id=org, record=record, actor_member_id=actor,
                ),
                category="incidents", event_type="incident_reopened",
                title=f"Incident {record.reference} reopened",
                message=record.title, incident_id=record.id, service_id=record.service_id,
                dedupe_key=f"incident:{record.id}:reopened:{record.updated_at.isoformat()}",
            )
            self._emit_ops(
                session, organisation_id=org,
                event_type="incident.reopened",
                incident_id=record.id,
                reference=record.reference,
                severity=record.severity,
                status="investigating",
                service_id=record.service_id,
                dedupe_ref=f"incident:{record.id}:reopened:{record.updated_at.isoformat()}",
            )

        return self._transition(
            account_id=account_id, organisation_id=organisation_id, incident_id=incident_id,
            permission=WRITE, allowed_from=("resolved",), apply=apply,
        )

    def close(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID
    ) -> IncidentRecord:
        def apply(session, org, actor, record):
            session.execute(
                text(
                    "UPDATE incidents SET status='closed', closed_at=now(), "
                    "closed_by_member_id=:actor, updated_at=now() "
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {"actor": str(actor), "org": str(org), "iid": str(record.id)},
            )
            self._activity(
                session, organisation_id=org, incident_id=record.id, actor_member_id=actor,
                action="closed", from_status="resolved", to_status="closed",
            )
            self._audit(
                session, organisation_id=org, actor_member_id=actor,
                action="incident.closed", incident_id=record.id,
                details={"reference": record.reference},
            )
            notify(
                session, organisation_id=org,
                recipients=self._incident_recipients(
                    session, organisation_id=org, record=record, actor_member_id=actor,
                ),
                category="incidents", event_type="incident_closed",
                title=f"Incident {record.reference} closed",
                message=record.title, incident_id=record.id, service_id=record.service_id,
                dedupe_key=f"incident:{record.id}:closed:{record.updated_at.isoformat()}",
            )
            self._emit_ops(
                session, organisation_id=org,
                event_type="incident.closed",
                incident_id=record.id,
                reference=record.reference,
                severity=record.severity,
                status="closed",
                service_id=record.service_id,
                dedupe_ref=f"incident:{record.id}:closed:{record.updated_at.isoformat()}",
            )

        return self._transition(
            account_id=account_id, organisation_id=organisation_id, incident_id=incident_id,
            permission=MANAGE, allowed_from=("resolved",), apply=apply,
        )

    # ---------------------------------------------------------- updates
    def assign(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID,
        assignee_member_id: UUID | None,
    ) -> IncidentRecord:
        def apply(session, org, actor, record):
            if record.status == "closed":
                raise IncidentsConflict("invalid_transition")
            self._require_active_member(
                session, organisation_id=org, member_id=assignee_member_id, code="invalid_assignee"
            )
            session.execute(
                text(
                    "UPDATE incidents SET assignee_member_id=:assignee, updated_at=now() "
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {
                    "assignee": str(assignee_member_id) if assignee_member_id else None,
                    "org": str(org),
                    "iid": str(record.id),
                },
            )
            self._activity(
                session, organisation_id=org, incident_id=record.id, actor_member_id=actor,
                action="assignment_changed",
                note=(
                    "Incident unassigned."
                    if assignee_member_id is None
                    else "Incident assigned."
                ),
            )
            self._audit(
                session, organisation_id=org, actor_member_id=actor,
                action="incident.assignment_changed", incident_id=record.id,
                details={
                    "reference": record.reference,
                    "from_assignee_member_id": str(record.assignee_member_id) if record.assignee_member_id else None,  # noqa: E501
                    "to_assignee_member_id": str(assignee_member_id)
                    if assignee_member_id
                    else None,
                },
            )
            if assignee_member_id is not None and assignee_member_id != record.assignee_member_id:
                notify(
                    session, organisation_id=org,
                    recipients=resolve_recipients(
                        session, organisation_id=org,
                        member_ids=[assignee_member_id], exclude_member_id=actor,
                    ),
                    category="assignments", event_type="incident_assigned",
                    title=f"Incident {record.reference} assigned to you",
                    message=record.title, incident_id=record.id, service_id=record.service_id,
                    dedupe_key=f"incident:{record.id}:assigned:{assignee_member_id}:{record.updated_at.isoformat()}",
                )
                self._emit_ops(
                    session, organisation_id=org,
                    event_type="incident.assigned",
                    incident_id=record.id,
                    reference=record.reference,
                    severity=record.severity,
                    status=record.status,
                    service_id=record.service_id,
                    dedupe_ref=f"incident:{record.id}:assigned:{assignee_member_id}:{record.updated_at.isoformat()}",
                )

        return self._transition(
            account_id=account_id, organisation_id=organisation_id, incident_id=incident_id,
            permission=WRITE, allowed_from=("open", "acknowledged", "investigating", "resolved"),  # noqa: E501
            apply=apply,
        )

    def set_severity(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID, severity: str
    ) -> IncidentRecord:
        if severity not in SEVERITIES:
            raise IncidentsValidationError("invalid_severity")

        def apply(session, org, actor, record):
            session.execute(
                text(
                    "UPDATE incidents SET severity=:sev, updated_at=now() "
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {"sev": severity, "org": str(org), "iid": str(record.id)},
            )
            self._activity(
                session, organisation_id=org, incident_id=record.id, actor_member_id=actor,
                action="severity_changed", from_severity=record.severity, to_severity=severity,
            )
            self._audit(
                session, organisation_id=org, actor_member_id=actor,
                action="incident.severity_changed", incident_id=record.id,
                details={
                    "reference": record.reference,
                    "from_severity": record.severity,
                    "to_severity": severity,
                },
            )
            if SEVERITY_RANK[severity] > SEVERITY_RANK[record.severity]:
                notify(
                    session, organisation_id=org,
                    recipients=self._incident_recipients(
                        session, organisation_id=org, record=record, actor_member_id=actor,
                        roles=("owner", "admin"),
                    ),
                    category="incidents", event_type="severity_escalated",
                    title=f"Incident {record.reference} severity {record.severity} -> {severity}",
                    message=record.title, incident_id=record.id, service_id=record.service_id,
                    dedupe_key=f"incident:{record.id}:severity:{record.severity}->{severity}:{record.updated_at.isoformat()}",
                )
                self._emit_ops(
                    session, organisation_id=org,
                    event_type="incident.severity_changed",
                    incident_id=record.id,
                    reference=record.reference,
                    severity=severity,
                    status=record.status,
                    service_id=record.service_id,
                    dedupe_ref=f"incident:{record.id}:severity:{severity}:{record.updated_at.isoformat()}",
                )

        return self._transition(
            account_id=account_id, organisation_id=organisation_id, incident_id=incident_id,
            permission=MANAGE, allowed_from=("open", "acknowledged", "investigating", "resolved"),  # noqa: E501
            apply=apply,
        )

    def add_note(
        self, *, account_id: UUID, organisation_id: UUID, incident_id: UUID, note: str
    ) -> IncidentActivityRecord:
        cleaned = note.strip() if note else ""
        if not cleaned or len(cleaned) > 2000:
            raise IncidentsValidationError("invalid_note")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            record = self._require(session, organisation_id=org, incident_id=incident_id)
            if record.status not in ACTIVE_STATUSES:
                raise IncidentsConflict("invalid_transition")
            self._activity(
                session, organisation_id=org, incident_id=record.id,
                actor_member_id=context.membership_id, action="investigation_note", note=cleaned,
            )
            self._audit(
                session, organisation_id=org, actor_member_id=context.membership_id,
                action="incident.investigation_note", incident_id=record.id,
                details={"reference": record.reference},
            )
            row = (
                session.execute(
                    text(
                        "SELECT id, incident_id, actor_member_id, action, note, from_status, "
                        "to_status, from_severity, to_severity, related_event_id, created_at "
                        "FROM incident_activity WHERE organisation_id=:org AND incident_id=:iid "
                        "ORDER BY created_at DESC, id DESC LIMIT 1"
                    ),
                    {"org": str(org), "iid": str(record.id)},
                )
                .mappings()
                .one()
            )
        return IncidentActivityRecord(
            id=row["id"], incident_id=row["incident_id"],
            actor_member_id=row["actor_member_id"], actor_label=None,
            action=row["action"], note=row["note"], from_status=row["from_status"],
            to_status=row["to_status"], from_severity=row["from_severity"],
            to_severity=row["to_severity"], related_event_id=row["related_event_id"],
            created_at=row["created_at"],
        )


__all__ = [
    "ACTIVE_STATUSES",
    "EVENT_SEVERITY_TO_INCIDENT",
    "IncidentActivityRecord",
    "IncidentEventRecord",
    "IncidentPage",
    "IncidentRecord",
    "IncidentsConflict",
    "IncidentsNotFound",
    "IncidentsStore",
    "IncidentsValidationError",
    "SEVERITIES",
    "STATUSES",
]
