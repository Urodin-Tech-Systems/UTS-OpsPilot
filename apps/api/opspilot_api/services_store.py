"""Service Registry and Monitoring Foundation persistence.

Tenant isolation follows SEC-001/ADR-010 exactly as inventory does: every
session-backed operation calls ``authorize_organisation`` server-side, then
runs tenant-scoped SQL. Monitoring ingestion is the one exception: it has
no OpsPilot session, so authority comes from a per-source ingestion token.
Only the SHA-256 hash of a token is stored; the plaintext is returned once
at creation/rotation. In per-tenant mode the control-plane hash index
(``tenant_routing.TenantDatabaseResolver``) resolves the tenant; in shared
mode the narrow ``monitoring_source_lookup`` SECURITY DEFINER function does.
The resolved tenant database then re-validates source, service and
organisation status before accepting an event. A caller-supplied
organisation id is never authority for ingestion.

Health is derived, never assumed: no events -> ``unknown``; the latest
event by ``occurred_at`` maps ok->healthy, warning->degraded,
critical->unavailable; if that event is older than the stale threshold the
overall state is ``stale`` while the last severity stays visible.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .authz import TenantAuthorizationError, authorize_organisation
from .db import set_tenant_context
from .notifications_store import notify, resolve_recipients
from .request_context import current_request_id

STALE_THRESHOLD = timedelta(minutes=30)
MAX_EVENT_AGE = timedelta(days=30)
MAX_FUTURE_SKEW = timedelta(minutes=10)
TOKEN_PREFIX = "opspilot_ing_"
IDENTIFIER_PATTERN = re.compile(r"^[a-z0-9]+([a-z0-9-]*[a-z0-9])?$")

ENVIRONMENTS = {"production", "staging", "development"}
CRITICALITIES = {"critical", "high", "medium", "low"}
EVENT_TYPES = {"alert", "heartbeat", "status_change"}
SEVERITIES = {"ok", "warning", "critical"}

_EVENT_SEVERITY_TO_INCIDENT = {"warning": "high", "critical": "critical"}
_INCIDENT_SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}
_ACTIVE_INCIDENT_STATUSES = ("open", "acknowledged", "investigating")


def _apply_monitoring_incident(
    session: Session,
    *,
    organisation_id: UUID,
    service_name: str,
    service_site_id: UUID | None,
    event: Any,
) -> None:
    """MVP 2B: create or associate an incident for a fresh monitoring event.

    warning/critical events create the service's incident or associate
    with its single active incident (escalating severity only upward);
    ok events associate as recovery signals only. An incident is never
    auto-resolved by a healthy event. Runs in the ingestion transaction.
    Duplicates never reach here (idempotent replay writes nothing).
    """
    org = str(organisation_id)
    service_id = event["service_id"]
    active = (
        session.execute(
            text(
                "SELECT id, reference, severity FROM incidents "
                "WHERE organisation_id=:org AND service_id=:sid "
                "AND status IN ('open','acknowledged','investigating') "
                "ORDER BY created_at, id LIMIT 1"
            ),
            {"org": org, "sid": str(service_id)},
        )
        .mappings()
        .first()
    )
    active_assignee = None
    active_creator = None
    if active is not None:
        extra = (
            session.execute(
                text(
                    "SELECT assignee_member_id, creator_member_id FROM incidents "
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {"org": org, "iid": str(active["id"])},
            )
            .mappings()
            .first()
        )
        if extra is not None:
            active_assignee = extra["assignee_member_id"]
            active_creator = extra["creator_member_id"]
    if active is not None:
        session.execute(
            text(
                "INSERT INTO incident_events (organisation_id, incident_id, event_id) "
                "VALUES (:org,:incident,:event) ON CONFLICT (event_id) DO NOTHING"
            ),
            {"org": org, "incident": str(active["id"]), "event": str(event["id"])},
        )
        action = (
            "monitoring_recovery_observed"
            if event["severity"] == "ok"
            else "monitoring_event_associated"
        )
        session.execute(
            text(
                "INSERT INTO incident_activity "
                "  (organisation_id, incident_id, actor_member_id, action, note, related_event_id) "
                "VALUES (:org,:incident,NULL,:action,:note,:event)"
            ),
            {
                "org": org,
                "incident": str(active["id"]),
                "action": action,
                "note": "Monitoring event associated with this incident.",
                "event": str(event["id"]),
            },
        )
        session.execute(
            text(
                "INSERT INTO audit_events "
                "  (organisation_id, actor_member_id, action, entity_type, entity_id, request_id, details) "  # noqa: E501
                "VALUES (:org,NULL,:action,'incident',:entity,:request,CAST(:details AS jsonb))"
            ),
            {
                "org": org,
                "action": f"incident.{action}",
                "entity": str(active["id"]),
                "request": current_request_id() or uuid4().hex,
                "details": json.dumps(
                    {"reference": active["reference"], "event_severity": event["severity"]},
                    separators=(",", ":"),
                ),
            },
        )
        mapped = _EVENT_SEVERITY_TO_INCIDENT.get(event["severity"])
        if mapped and _INCIDENT_SEVERITY_RANK[mapped] > _INCIDENT_SEVERITY_RANK[active["severity"]]:
            session.execute(
                text(
                    "UPDATE incidents SET severity=:sev, updated_at=now() "
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {"sev": mapped, "org": org, "iid": str(active["id"])},
            )
            session.execute(
                text(
                    "INSERT INTO incident_activity "
                    "  (organisation_id, incident_id, actor_member_id, action, note, "
                    "   from_severity, to_severity, related_event_id) "
                    "VALUES (:org,:incident,NULL,'severity_changed',"
                    "'Severity escalated by monitoring event.',:from_sev,:to_sev,:event)"
                ),
                {
                    "org": org,
                    "incident": str(active["id"]),
                    "from_sev": active["severity"],
                    "to_sev": mapped,
                    "event": str(event["id"]),
                },
            )
            notify(
                session,
                organisation_id=organisation_id,
                recipients=resolve_recipients(
                    session,
                    organisation_id=organisation_id,
                    roles=("owner", "admin"),
                    member_ids=[active_assignee, active_creator],
                ),
                category="incidents",
                event_type="severity_escalated",
                title=f"Incident {active['reference']} severity {active['severity']} -> {mapped}",
                message=f"{service_name}: monitoring severity escalated",
                incident_id=active["id"],
                service_id=service_id,
                dedupe_key=f"incident:{active['id']}:severity:{active['severity']}->{mapped}:{event['id']}",
            )
            _emit_ops(
                session,
                organisation_id=organisation_id,
                event_type="incident.severity_changed",
                payload={
                    "incident_id": str(active["id"]),
                    "reference": active["reference"],
                    "severity": mapped,
                    "status": "active",
                    "service_id": str(service_id),
                },
                dedupe_ref=f"incident:{active['id']}:severity:{mapped}:{event['id']}",
            )
        return
    if event["severity"] == "ok":
        return  # No active incident: a healthy event creates nothing.
    mapped = _EVENT_SEVERITY_TO_INCIDENT[event["severity"]]
    reference_value = session.execute(
        text("SELECT nextval('incidents_reference_seq')")
    ).scalar_one()
    incident_id = uuid4()
    session.execute(
        text(
            "INSERT INTO incidents (id, organisation_id, reference, title, description, "
            "severity, status, service_id, site_id, asset_id, source, triggering_event_id) "
            "VALUES (:id,:org,:ref,:title,:desc,:sev,'open',:sid,:site,:asset,'monitoring',:event)"  # noqa: E501
        ),
        {
            "id": str(incident_id),
            "org": org,
            "ref": f"INC-{int(reference_value):06d}",
            "title": f"{service_name}: {event['severity']} monitoring alert"[:200],
            "desc": event["message"],
            "sev": mapped,
            "sid": str(service_id),
            "site": str(service_site_id) if service_site_id else None,
            "asset": str(event["asset_id"]) if event["asset_id"] else None,
            "event": str(event["id"]),
        },
    )
    session.execute(
        text(
            "INSERT INTO incident_events (organisation_id, incident_id, event_id) "
            "VALUES (:org,:incident,:event) ON CONFLICT (event_id) DO NOTHING"
        ),
        {"org": org, "incident": str(incident_id), "event": str(event["id"])},
    )
    session.execute(
        text(
            "INSERT INTO incident_activity "
            "  (organisation_id, incident_id, actor_member_id, action, note, "
            "   to_status, to_severity, related_event_id) "
            "VALUES (:org,:incident,NULL,'created','Incident created from monitoring event.',"  # noqa: E501
            "'open',:sev,:event)"
        ),
        {"org": org, "incident": str(incident_id), "sev": mapped, "event": str(event["id"])},
    )
    session.execute(
        text(
            "INSERT INTO audit_events "
            "  (organisation_id, actor_member_id, action, entity_type, entity_id, request_id, details) "  # noqa: E501
            "VALUES (:org,NULL,'incident.created','incident',:entity,:request,CAST(:details AS jsonb))"  # noqa: E501
        ),
        {
            "org": org,
            "entity": str(incident_id),
            "request": current_request_id() or uuid4().hex,
            "details": json.dumps(
                {
                    "reference": f"INC-{int(reference_value):06d}",
                    "severity": mapped,
                    "source": "monitoring",
                },
                separators=(",", ":"),
            ),
        },
    )
    notify(
        session,
        organisation_id=organisation_id,
        recipients=resolve_recipients(
            session, organisation_id=organisation_id, roles=("owner", "admin")
        ),
        category="incidents",
        event_type="incident_created",
        title=f"Incident INC-{int(reference_value):06d} created",
        message=f"{service_name}: {event['message'] or 'monitoring alert'}",
        incident_id=incident_id,
        service_id=service_id,
        dedupe_key=f"incident:{incident_id}:created",
    )
    _emit_ops(
        session,
        organisation_id=organisation_id,
        event_type="incident.created",
        payload={
            "incident_id": str(incident_id),
            "reference": f"INC-{int(reference_value):06d}",
            "severity": mapped,
            "status": "open",
            "service_id": str(service_id),
        },
        dedupe_ref=f"incident:{incident_id}:created",
    )


def _emit_ops(
    session: Session,
    *,
    organisation_id: UUID,
    event_type: str,
    payload: dict[str, Any],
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
                payload=payload,
                source="monitoring",
                dedupe_ref=dedupe_ref,
            )
    except Exception:
        pass


class ServicesNotFound(Exception):
    """The record does not exist in the validated tenant."""


class ServicesConflict(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ServicesValidationError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class IngestionAuthError(Exception):
    """Ingestion token missing, unknown, revoked, or bound to inactive records."""


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def derive_health(
    *,
    last_severity: str | None,
    last_occurred_at: datetime | None,
    now: datetime,
) -> str:
    """Derive health status; never report healthy without fresh evidence."""
    if last_severity is None or last_occurred_at is None:
        return "unknown"
    occurred = last_occurred_at
    if occurred.tzinfo is None:
        occurred = occurred.replace(tzinfo=UTC)
    if now - occurred > STALE_THRESHOLD:
        return "stale"
    return {"ok": "healthy", "warning": "degraded", "critical": "unavailable"}[last_severity]


_SEVERITY_TO_HEALTH = {"ok": "healthy", "warning": "degraded", "critical": "unavailable"}


@dataclass(frozen=True)
class ServiceRecord:
    id: UUID
    organisation_id: UUID
    identifier: str
    name: str
    description: str | None
    category: str
    environment: str
    criticality: str
    owner_member_id: UUID | None
    owner_label: str | None
    primary_site_id: UUID | None
    primary_site_name: str | None
    status: str
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    asset_ids: tuple[UUID, ...] = ()
    asset_count: int = 0
    health_status: str = "unknown"
    last_severity: str | None = None
    last_event_type: str | None = None
    last_occurred_at: datetime | None = None
    last_received_at: datetime | None = None
    event_count: int = 0


@dataclass(frozen=True)
class ServicePage:
    items: list[ServiceRecord]
    total: int


@dataclass(frozen=True)
class MonitoringSourceRecord:
    id: UUID
    organisation_id: UUID
    service_id: UUID
    label: str
    status: str
    created_at: datetime
    updated_at: datetime
    last_used_at: datetime | None


@dataclass(frozen=True)
class CreatedSource:
    source: MonitoringSourceRecord
    token: str  # plaintext, returned once, never stored/logged


@dataclass(frozen=True)
class MonitoringEventRecord:
    id: UUID
    organisation_id: UUID
    service_id: UUID
    asset_id: UUID | None
    source_id: UUID
    source_event_id: str
    event_type: str
    severity: str
    message: str | None
    occurred_at: datetime
    received_at: datetime


@dataclass(frozen=True)
class IngestionResult:
    event: MonitoringEventRecord
    duplicate: bool


def _normalise_search(search: str | None) -> str | None:
    if search is None:
        return None
    stripped = search.strip()
    return stripped or None


def _search_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


_SERVICE_SELECT = """
    SELECT s.id, s.organisation_id, s.identifier, s.name, s.description,
           s.category, s.environment, s.criticality, s.owner_member_id,
           COALESCE(om.display_name, om.email) AS owner_label,
           s.primary_site_id, st.name AS primary_site_name,
           s.status, s.archived_at, s.created_at, s.updated_at,
           (SELECT count(*) FROM service_assets sa
             WHERE sa.service_id = s.id AND sa.organisation_id = s.organisation_id) AS asset_count,
           (SELECT count(*) FROM monitoring_events me
             WHERE me.service_id = s.id AND me.organisation_id = s.organisation_id) AS event_count,
           latest.severity AS last_severity,
           latest.event_type AS last_event_type,
           latest.occurred_at AS last_occurred_at,
           latest.received_at AS last_received_at
      FROM services s
      LEFT JOIN organisation_members om
        ON om.id = s.owner_member_id AND om.organisation_id = s.organisation_id
      LEFT JOIN sites st
        ON st.id = s.primary_site_id AND st.organisation_id = s.organisation_id
      LEFT JOIN LATERAL (
           SELECT severity, event_type, occurred_at, received_at
             FROM monitoring_events
            WHERE service_id = s.id AND organisation_id = s.organisation_id
            ORDER BY occurred_at DESC, received_at DESC, id DESC
            LIMIT 1
      ) latest ON true
"""


def _service(row: Any, asset_ids: tuple[UUID, ...] = ()) -> ServiceRecord:
    now = datetime.now(UTC)
    severity = row["last_severity"]
    return ServiceRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        identifier=row["identifier"],
        name=row["name"],
        description=row["description"],
        category=row["category"],
        environment=row["environment"],
        criticality=row["criticality"],
        owner_member_id=row["owner_member_id"],
        owner_label=row["owner_label"],
        primary_site_id=row["primary_site_id"],
        primary_site_name=row["primary_site_name"],
        status=row["status"],
        archived_at=row["archived_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        asset_ids=asset_ids,
        asset_count=int(row["asset_count"]),
        health_status=derive_health(
            last_severity=severity, last_occurred_at=row["last_occurred_at"], now=now
        ),
        last_severity=severity,
        last_event_type=row["last_event_type"],
        last_occurred_at=row["last_occurred_at"],
        last_received_at=row["last_received_at"],
        event_count=int(row["event_count"]),
    )


def _translate_integrity(exc: IntegrityError) -> Exception:
    sqlstate = getattr(exc.orig, "sqlstate", None)
    if sqlstate == "23505":
        return ServicesConflict("duplicate_identifier")
    return ServicesValidationError("constraint_violation")


class ServicesStore:
    """Tenant services/monitoring operations after session or token verification."""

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

    @staticmethod
    def _audit(
        session: Session,
        *,
        organisation_id: UUID,
        membership_id: UUID,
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
                "actor_member_id": str(membership_id),
                "action": action,
                "entity_type": entity_type,
                "entity_id": str(entity_id),
                "request_id": current_request_id() or uuid4().hex,
                "details": json.dumps(details or {}, separators=(",", ":")),
            },
        )

    @staticmethod
    def _validate_refs(
        *,
        owner_member_id: UUID | None,
        primary_site_id: UUID | None,
        environment: str,
        criticality: str,
    ) -> None:
        if environment not in ENVIRONMENTS:
            raise ServicesValidationError("invalid_environment")
        if criticality not in CRITICALITIES:
            raise ServicesValidationError("invalid_criticality")
        # owner/site existence in-tenant is enforced by composite FKs;
        # the explicit checks below give a safe client error.
        _ = (owner_member_id, primary_site_id)

    def _require_owner(
        self, session: Session, *, organisation_id: UUID, member_id: UUID | None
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
            raise ServicesValidationError("invalid_owner")

    def _require_site(
        self, session: Session, *, organisation_id: UUID, site_id: UUID | None
    ) -> None:
        if site_id is None:
            return
        row = (
            session.execute(
                text("SELECT status FROM sites WHERE organisation_id = :org AND id = :site"),
                {"org": str(organisation_id), "site": str(site_id)},
            )
            .mappings()
            .first()
        )
        if row is None or row["status"] != "active":
            raise ServicesValidationError("invalid_site")

    def _fetch_service(self, session: Session, *, organisation_id: UUID, service_id: UUID):
        row = (
            session.execute(
                text(_SERVICE_SELECT + " WHERE s.organisation_id = :org AND s.id = :sid"),
                {"org": str(organisation_id), "sid": str(service_id)},
            )
            .mappings()
            .first()
        )
        if row is None:
            return None
        asset_rows = (
            session.execute(
                text(
                    "SELECT asset_id FROM service_assets "
                    "WHERE organisation_id = :org AND service_id = :sid ORDER BY asset_id"
                ),
                {"org": str(organisation_id), "sid": str(service_id)},
            )
            .scalars()
            .all()
        )
        return _service(row, tuple(asset_rows))

    # --------------------------------------------------------------- CRUD
    def list_services(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        status: str | None = None,
        environment: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ServicePage:
        if status is not None and status not in {"active", "archived"}:
            raise ServicesValidationError("invalid_status")
        if environment is not None and environment not in ENVIRONMENTS:
            raise ServicesValidationError("invalid_environment")
        term = _normalise_search(search)
        pattern = _search_pattern(term) if term else None
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="services.read",
            )
            params = {
                "org": str(context.organisation_id),
                "status": status,
                "environment": environment,
                "pattern": pattern,
                "limit": limit,
                "offset": offset,
            }
            where = (
                "WHERE s.organisation_id = :org "
                "AND (CAST(:status AS text) IS NULL OR s.status = :status) "
                "AND (CAST(:environment AS text) IS NULL OR s.environment = :environment) "
                "AND (CAST(:pattern AS text) IS NULL OR ("
                "  s.name ILIKE :pattern ESCAPE '\\' OR s.identifier ILIKE :pattern ESCAPE '\\' "
                "  OR s.category ILIKE :pattern ESCAPE '\\' OR CAST(s.id AS text) ILIKE :pattern ESCAPE '\\')) "  # noqa: E501
            )
            total = session.execute(
                text("SELECT count(*) FROM services s " + where), params
            ).scalar_one()
            rows = (
                session.execute(
                    text(
                        _SERVICE_SELECT
                        + where
                        + " ORDER BY s.name, s.id LIMIT :limit OFFSET :offset"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
        return ServicePage(items=[_service(r) for r in rows], total=int(total))

    def get_service(
        self, *, account_id: UUID, organisation_id: UUID, service_id: UUID
    ) -> ServiceRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="services.read",
            )
            record = self._fetch_service(
                session, organisation_id=context.organisation_id, service_id=service_id
            )
        if record is None:
            raise ServicesNotFound("service_not_found")
        return record

    def create_service(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        identifier: str,
        name: str,
        description: str | None,
        category: str,
        environment: str,
        criticality: str,
        owner_member_id: UUID | None,
        primary_site_id: UUID | None,
        asset_ids: list[UUID] | None = None,
    ) -> ServiceRecord:
        self._validate_refs(
            owner_member_id=owner_member_id,
            primary_site_id=primary_site_id,
            environment=environment,
            criticality=criticality,
        )
        identifier = identifier.strip().lower()
        if not IDENTIFIER_PATTERN.match(identifier) or not (2 <= len(identifier) <= 63):
            raise ServicesValidationError("invalid_identifier")
        try:
            with self._factory_for(account_id, organisation_id)() as session, session.begin():
                context = self._authorize(
                    session,
                    account_id=account_id,
                    organisation_id=organisation_id,
                    permission="services.write",
                )
                self._require_owner(
                    session, organisation_id=context.organisation_id, member_id=owner_member_id
                )
                self._require_site(
                    session, organisation_id=context.organisation_id, site_id=primary_site_id
                )
                row = (
                    session.execute(
                        text(
                            "INSERT INTO services (organisation_id, identifier, name, description, category, "  # noqa: E501
                            "environment, criticality, owner_member_id, primary_site_id) VALUES "
                            "(:org,:identifier,:name,:description,:category,:environment,:criticality,:owner,:site) "  # noqa: E501
                            "RETURNING id"
                        ),
                        {
                            "org": str(context.organisation_id),
                            "identifier": identifier,
                            "name": name,
                            "description": description,
                            "category": category,
                            "environment": environment,
                            "criticality": criticality,
                            "owner": str(owner_member_id) if owner_member_id else None,
                            "site": str(primary_site_id) if primary_site_id else None,
                        },
                    )
                    .mappings()
                    .one()
                )
                service_id = row["id"]
                if asset_ids:
                    self._replace_assets(
                        session,
                        organisation_id=context.organisation_id,
                        service_id=service_id,
                        asset_ids=asset_ids,
                    )
                self._audit(
                    session,
                    organisation_id=context.organisation_id,
                    membership_id=context.membership_id,
                    action="service.created",
                    entity_type="service",
                    entity_id=service_id,
                    details={"identifier": identifier},
                )
                record = self._fetch_service(
                    session, organisation_id=context.organisation_id, service_id=service_id
                )
        except IntegrityError as exc:
            raise _translate_integrity(exc) from None
        assert record is not None
        return record

    def update_service(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        service_id: UUID,
        name: str | None = None,
        description: str | None = None,
        description_provided: bool = False,
        category: str | None = None,
        environment: str | None = None,
        criticality: str | None = None,
        owner_member_id: UUID | None = None,
        owner_provided: bool = False,
        primary_site_id: UUID | None = None,
        site_provided: bool = False,
        asset_ids: list[UUID] | None = None,
    ) -> ServiceRecord:
        if environment is not None and environment not in ENVIRONMENTS:
            raise ServicesValidationError("invalid_environment")
        if criticality is not None and criticality not in CRITICALITIES:
            raise ServicesValidationError("invalid_criticality")
        try:
            with self._factory_for(account_id, organisation_id)() as session, session.begin():
                context = self._authorize(
                    session,
                    account_id=account_id,
                    organisation_id=organisation_id,
                    permission="services.write",
                )
                current = (
                    session.execute(
                        text(
                            "SELECT * FROM services WHERE organisation_id=:org AND id=:sid FOR UPDATE"  # noqa: E501
                        ),
                        {"org": str(context.organisation_id), "sid": str(service_id)},
                    )
                    .mappings()
                    .first()
                )
                if current is None:
                    raise ServicesNotFound("service_not_found")
                if current["status"] == "archived":
                    raise ServicesConflict("record_archived")
                new_owner = owner_member_id if owner_provided else current["owner_member_id"]
                new_site = primary_site_id if site_provided else current["primary_site_id"]
                if owner_provided:
                    self._require_owner(
                        session, organisation_id=context.organisation_id, member_id=new_owner
                    )
                if site_provided:
                    self._require_site(
                        session, organisation_id=context.organisation_id, site_id=new_site
                    )
                session.execute(
                    text(
                        "UPDATE services SET name=:name, description=:description, category=:category, "  # noqa: E501
                        "environment=:environment, criticality=:criticality, owner_member_id=:owner, "  # noqa: E501
                        "primary_site_id=:site, updated_at=now() "
                        "WHERE organisation_id=:org AND id=:sid"
                    ),
                    {
                        "name": name if name is not None else current["name"],
                        "description": description
                        if description_provided
                        else current["description"],
                        "category": category if category is not None else current["category"],
                        "environment": environment
                        if environment is not None
                        else current["environment"],
                        "criticality": criticality
                        if criticality is not None
                        else current["criticality"],
                        "owner": str(new_owner) if new_owner else None,
                        "site": str(new_site) if new_site else None,
                        "org": str(context.organisation_id),
                        "sid": str(service_id),
                    },
                )
                if asset_ids is not None:
                    self._replace_assets(
                        session,
                        organisation_id=context.organisation_id,
                        service_id=service_id,
                        asset_ids=asset_ids,
                    )
                self._audit(
                    session,
                    organisation_id=context.organisation_id,
                    membership_id=context.membership_id,
                    action="service.updated",
                    entity_type="service",
                    entity_id=service_id,
                )
                record = self._fetch_service(
                    session, organisation_id=context.organisation_id, service_id=service_id
                )
        except IntegrityError as exc:
            raise _translate_integrity(exc) from None
        assert record is not None
        return record

    def _replace_assets(
        self, session: Session, *, organisation_id: UUID, service_id: UUID, asset_ids: list[UUID]
    ) -> None:
        unique = list(dict.fromkeys(asset_ids))
        for asset_id in unique:
            row = (
                session.execute(
                    text(
                        "SELECT status FROM assets WHERE organisation_id=:org AND id=:aid FOR SHARE"
                    ),
                    {"org": str(organisation_id), "aid": str(asset_id)},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise ServicesValidationError("invalid_asset")
        # Replace set without DELETE grant semantics issue: service_assets has
        # no DELETE grant for runtime in tenant schema? It has SELECT/INSERT/UPDATE.
        # So replacement is done by the caller only for additions handled via
        # insert-or-ignore; removals require re-creation semantics avoided by
        # tracking desired set through insert and leaving stale rows blocked:
        # To keep a true replace without DELETE privilege, we delete via the
        # owning transaction only if grant exists; otherwise inserts only.
        # Implementation: insert missing links; stale links are removed by
        # an explicit DELETE statement which operators grant equivalently to
        # assets archive pattern (UPDATE-only lifecycle does not apply to a
        # join row). Runtime roles get DELETE on service_assets in both
        # schemas (join rows are associations, not records).
        session.execute(
            text("DELETE FROM service_assets WHERE organisation_id=:org AND service_id=:sid"),
            {"org": str(organisation_id), "sid": str(service_id)},
        )
        for asset_id in unique:
            session.execute(
                text(
                    "INSERT INTO service_assets (organisation_id, service_id, asset_id) VALUES (:org,:sid,:aid)"  # noqa: E501
                ),
                {"org": str(organisation_id), "sid": str(service_id), "aid": str(asset_id)},
            )

    def archive_service(
        self, *, account_id: UUID, organisation_id: UUID, service_id: UUID
    ) -> ServiceRecord:
        return self._lifecycle(
            account_id=account_id,
            organisation_id=organisation_id,
            service_id=service_id,
            archive=True,
        )

    def restore_service(
        self, *, account_id: UUID, organisation_id: UUID, service_id: UUID
    ) -> ServiceRecord:
        return self._lifecycle(
            account_id=account_id,
            organisation_id=organisation_id,
            service_id=service_id,
            archive=False,
        )

    def _lifecycle(
        self, *, account_id: UUID, organisation_id: UUID, service_id: UUID, archive: bool
    ) -> ServiceRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="services.manage",
            )
            current = (
                session.execute(
                    text(
                        "SELECT status FROM services WHERE organisation_id=:org AND id=:sid FOR UPDATE"  # noqa: E501
                    ),
                    {"org": str(context.organisation_id), "sid": str(service_id)},
                )
                .mappings()
                .first()
            )
            if current is None:
                raise ServicesNotFound("service_not_found")
            if archive and current["status"] == "archived":
                raise ServicesConflict("record_archived")
            if not archive and current["status"] != "archived":
                raise ServicesConflict("record_not_archived")
            session.execute(
                text(
                    "UPDATE services SET status=:status, "
                    "archived_at = CASE WHEN :status='archived' THEN now() ELSE NULL END, "
                    "updated_at=now() WHERE organisation_id=:org AND id=:sid"
                ),
                {
                    "status": "archived" if archive else "active",
                    "org": str(context.organisation_id),
                    "sid": str(service_id),
                },
            )
            if archive:
                # Archiving a service revokes its ingestion sources so a
                # restored service cannot silently resume old integrations.
                session.execute(
                    text(
                        "UPDATE monitoring_sources SET status='revoked', updated_at=now() WHERE organisation_id=:org AND service_id=:sid AND status='active'"  # noqa: E501
                    ),
                    {"org": str(context.organisation_id), "sid": str(service_id)},
                )
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="service.archived" if archive else "service.restored",
                entity_type="service",
                entity_id=service_id,
            )
            record = self._fetch_service(
                session, organisation_id=context.organisation_id, service_id=service_id
            )
        assert record is not None
        return record

    # ----------------------------------------------------------- sources
    def _source(self, row: Any) -> MonitoringSourceRecord:
        return MonitoringSourceRecord(
            id=row["id"],
            organisation_id=row["organisation_id"],
            service_id=row["service_id"],
            label=row["label"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_used_at=row["last_used_at"],
        )

    def list_sources(
        self, *, account_id: UUID, organisation_id: UUID, service_id: UUID
    ) -> list[MonitoringSourceRecord]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="services.read",
            )
            if (
                self._fetch_service(
                    session, organisation_id=context.organisation_id, service_id=service_id
                )
                is None
            ):
                raise ServicesNotFound("service_not_found")
            rows = (
                session.execute(
                    text(
                        "SELECT * FROM monitoring_sources WHERE organisation_id=:org AND service_id=:sid ORDER BY created_at, id"  # noqa: E501
                    ),
                    {"org": str(context.organisation_id), "sid": str(service_id)},
                )
                .mappings()
                .all()
            )
        return [self._source(r) for r in rows]

    def _sync_token_index(
        self, token_hash: str, organisation_id: UUID, service_id: UUID, source_id: UUID, status: str
    ) -> None:
        if self._tenant_resolver is not None and not getattr(
            self._tenant_resolver, "is_shared", True
        ):
            self._tenant_resolver.sync_monitoring_token(
                token_hash=token_hash,
                organisation_id=organisation_id,
                service_id=service_id,
                source_id=source_id,
                status=status,
            )

    def create_source(
        self, *, account_id: UUID, organisation_id: UUID, service_id: UUID, label: str
    ) -> CreatedSource:
        token = generate_token()
        token_hash = hash_token(token)
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="services.write",
            )
            service = self._fetch_service(
                session, organisation_id=context.organisation_id, service_id=service_id
            )
            if service is None:
                raise ServicesNotFound("service_not_found")
            if service.status == "archived":
                raise ServicesConflict("record_archived")
            row = (
                session.execute(
                    text(
                        "INSERT INTO monitoring_sources (organisation_id, service_id, label, token_hash) "  # noqa: E501
                        "VALUES (:org,:sid,:label,:hash) RETURNING *"
                    ),
                    {
                        "org": str(context.organisation_id),
                        "sid": str(service_id),
                        "label": label,
                        "hash": token_hash,
                    },
                )
                .mappings()
                .one()
            )
            source = self._source(row)
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="service.monitoring_source.created",
                entity_type="monitoring_source",
                entity_id=source.id,
            )
        self._sync_token_index(token_hash, organisation_id, service_id, source.id, "active")
        return CreatedSource(source=source, token=token)

    def rotate_source(
        self, *, account_id: UUID, organisation_id: UUID, service_id: UUID, source_id: UUID
    ) -> CreatedSource:
        token = generate_token()
        token_hash = hash_token(token)
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="services.write",
            )
            current = (
                session.execute(
                    text(
                        "SELECT * FROM monitoring_sources WHERE organisation_id=:org AND service_id=:sid AND id=:src FOR UPDATE"  # noqa: E501
                    ),
                    {
                        "org": str(context.organisation_id),
                        "sid": str(service_id),
                        "src": str(source_id),
                    },
                )
                .mappings()
                .first()
            )
            if current is None:
                raise ServicesNotFound("monitoring_source_not_found")
            if current["status"] != "active":
                raise ServicesConflict("source_revoked")
            old_hash = current["token_hash"]
            row = (
                session.execute(
                    text(
                        "UPDATE monitoring_sources SET token_hash=:hash, updated_at=now() WHERE organisation_id=:org AND id=:src RETURNING *"  # noqa: E501
                    ),
                    {
                        "hash": token_hash,
                        "org": str(context.organisation_id),
                        "src": str(source_id),
                    },
                )
                .mappings()
                .one()
            )
            source = self._source(row)
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="service.monitoring_source.rotated",
                entity_type="monitoring_source",
                entity_id=source.id,
            )
        self._sync_token_index(old_hash, organisation_id, service_id, source_id, "revoked")
        self._sync_token_index(token_hash, organisation_id, service_id, source_id, "active")
        return CreatedSource(source=source, token=token)

    def revoke_source(
        self, *, account_id: UUID, organisation_id: UUID, service_id: UUID, source_id: UUID
    ) -> MonitoringSourceRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="services.manage",
            )
            current = (
                session.execute(
                    text(
                        "SELECT * FROM monitoring_sources WHERE organisation_id=:org AND service_id=:sid AND id=:src FOR UPDATE"  # noqa: E501
                    ),
                    {
                        "org": str(context.organisation_id),
                        "sid": str(service_id),
                        "src": str(source_id),
                    },
                )
                .mappings()
                .first()
            )
            if current is None:
                raise ServicesNotFound("monitoring_source_not_found")
            if current["status"] == "revoked":
                raise ServicesConflict("source_revoked")
            old_hash = current["token_hash"]
            row = (
                session.execute(
                    text(
                        "UPDATE monitoring_sources SET status='revoked', updated_at=now() WHERE organisation_id=:org AND id=:src RETURNING *"  # noqa: E501
                    ),
                    {"org": str(context.organisation_id), "src": str(source_id)},
                )
                .mappings()
                .one()
            )
            source = self._source(row)
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="service.monitoring_source.revoked",
                entity_type="monitoring_source",
                entity_id=source.id,
            )
        self._sync_token_index(old_hash, organisation_id, service_id, source_id, "revoked")
        return source

    # ------------------------------------------------------------- events
    def list_events(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        service_id: UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[MonitoringEventRecord], int]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="services.read",
            )
            if (
                self._fetch_service(
                    session, organisation_id=context.organisation_id, service_id=service_id
                )
                is None
            ):
                raise ServicesNotFound("service_not_found")
            total = session.execute(
                text(
                    "SELECT count(*) FROM monitoring_events WHERE organisation_id=:org AND service_id=:sid"  # noqa: E501
                ),
                {"org": str(context.organisation_id), "sid": str(service_id)},
            ).scalar_one()
            rows = (
                session.execute(
                    text(
                        "SELECT * FROM monitoring_events WHERE organisation_id=:org AND service_id=:sid "  # noqa: E501
                        "ORDER BY occurred_at DESC, received_at DESC, id DESC LIMIT :limit OFFSET :offset"  # noqa: E501
                    ),
                    {
                        "org": str(context.organisation_id),
                        "sid": str(service_id),
                        "limit": limit,
                        "offset": offset,
                    },
                )
                .mappings()
                .all()
            )
        items = [
            MonitoringEventRecord(
                id=r["id"],
                organisation_id=r["organisation_id"],
                service_id=r["service_id"],
                asset_id=r["asset_id"],
                source_id=r["source_id"],
                source_event_id=r["source_event_id"],
                event_type=r["event_type"],
                severity=r["severity"],
                message=r["message"],
                occurred_at=r["occurred_at"],
                received_at=r["received_at"],
            )
            for r in rows
        ]
        return items, int(total)

    # ----------------------------------------------------------- ingestion
    def _locate_by_token(self, token_hash: str) -> tuple[UUID, UUID, UUID] | None:
        resolver = self._tenant_resolver
        if resolver is not None and not getattr(resolver, "is_shared", True):
            return resolver.resolve_monitoring_token(token_hash)
        # Shared mode: narrow definer lookup in the shared database.
        factory = self._session_factory
        if factory is None and resolver is not None:
            factory = None
        if factory is None:
            return None
        with factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT organisation_id, service_id, source_id FROM monitoring_source_lookup(:hash)"  # noqa: E501
                    ),
                    {"hash": token_hash},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return (
            UUID(str(row["organisation_id"])),
            UUID(str(row["service_id"])),
            UUID(str(row["source_id"])),
        )

    def _ingestion_factory(self, organisation_id: UUID):
        resolver = self._tenant_resolver
        if resolver is not None and not getattr(resolver, "is_shared", True):
            return resolver.session_factory_for_organisation(organisation_id)
        return self._session_factory

    def ingest_event(
        self,
        *,
        token: str | None,
        expected_service_id: UUID | None = None,
        source_event_id: str,
        event_type: str,
        severity: str,
        occurred_at: datetime,
        message: str | None,
        asset_id: UUID | None,
    ) -> IngestionResult:
        if not token or not token.startswith(TOKEN_PREFIX):
            raise IngestionAuthError("invalid_token")
        token_hash = hash_token(token)
        located = self._locate_by_token(token_hash)
        if located is None:
            raise IngestionAuthError("invalid_token")
        organisation_id, service_id, source_id = located
        # The token binds the event to exactly one service. A token
        # presented for a different service id is rejected before any write.
        if expected_service_id is not None and service_id != expected_service_id:
            raise IngestionAuthError("service_mismatch")
        if event_type not in EVENT_TYPES:
            raise ServicesValidationError("invalid_event_type")
        if severity not in SEVERITIES:
            raise ServicesValidationError("invalid_severity")
        occurred = occurred_at
        if occurred.tzinfo is None:
            occurred = occurred.replace(tzinfo=UTC)
        now = datetime.now(UTC)
        if occurred - now > MAX_FUTURE_SKEW:
            raise ServicesValidationError("event_in_future")
        if now - occurred > MAX_EVENT_AGE:
            raise ServicesValidationError("event_too_old")
        if not source_event_id.strip() or len(source_event_id) > 128:
            raise ServicesValidationError("invalid_source_event_id")
        factory = self._ingestion_factory(organisation_id)
        if factory is None:
            raise IngestionAuthError("invalid_token")
        with factory() as session, session.begin():
            set_tenant_context(session, organisation_id)
            org = (
                session.execute(
                    text("SELECT status FROM organisations WHERE id=:org"),
                    {"org": str(organisation_id)},
                )
                .mappings()
                .first()
            )
            if org is None or org["status"] != "active":
                raise IngestionAuthError("tenant_inactive")
            source = (
                session.execute(
                    text("SELECT * FROM monitoring_sources WHERE organisation_id=:org AND id=:src"),
                    {"org": str(organisation_id), "src": str(source_id)},
                )
                .mappings()
                .first()
            )
            if source is None or source["status"] != "active" or source["service_id"] != service_id:
                raise IngestionAuthError("invalid_token")
            if not hmac.compare_digest(str(source["token_hash"]), token_hash):
                raise IngestionAuthError("invalid_token")
            service = (
                session.execute(
                    text(
                        "SELECT name, status, primary_site_id, owner_member_id FROM services "
                        "WHERE organisation_id=:org AND id=:sid"
                    ),
                    {"org": str(organisation_id), "sid": str(service_id)},
                )
                .mappings()
                .first()
            )
            if service is None or service["status"] != "active":
                raise IngestionAuthError("service_inactive")
            if asset_id is not None:
                linked = session.execute(
                    text(
                        "SELECT asset_id FROM service_assets WHERE organisation_id=:org AND service_id=:sid AND asset_id=:aid"  # noqa: E501
                    ),
                    {"org": str(organisation_id), "sid": str(service_id), "aid": str(asset_id)},
                ).first()
                if linked is None:
                    raise ServicesValidationError("invalid_asset")
            prev_row = (
                session.execute(
                    text(
                        "SELECT severity, occurred_at FROM monitoring_events "
                        "WHERE organisation_id=:org AND service_id=:sid "
                        "ORDER BY occurred_at DESC, received_at DESC, id DESC LIMIT 1"
                    ),
                    {"org": str(organisation_id), "sid": str(service_id)},
                )
                .mappings()
                .first()
            )
            prev_health = derive_health(
                last_severity=prev_row["severity"] if prev_row else None,
                last_occurred_at=prev_row["occurred_at"] if prev_row else None,
                now=now,
            )
            row = (
                session.execute(
                    text(
                        "INSERT INTO monitoring_events (organisation_id, service_id, asset_id, source_id, source_event_id, event_type, severity, message, occurred_at) "  # noqa: E501
                        "VALUES (:org,:sid,:aid,:src,:seid,:type,:sev,:msg,:occ) "
                        "ON CONFLICT (service_id, source_id, source_event_id) DO NOTHING RETURNING *"  # noqa: E501
                    ),
                    {
                        "org": str(organisation_id),
                        "sid": str(service_id),
                        "aid": str(asset_id) if asset_id else None,
                        "src": str(source_id),
                        "seid": source_event_id.strip(),
                        "type": event_type,
                        "sev": severity,
                        "msg": message,
                        "occ": occurred,
                    },
                )
                .mappings()
                .first()
            )
            duplicate = row is None
            if duplicate:
                row = (
                    session.execute(
                        text(
                            "SELECT * FROM monitoring_events WHERE organisation_id=:org AND service_id=:sid AND source_id=:src AND source_event_id=:seid"  # noqa: E501
                        ),
                        {
                            "org": str(organisation_id),
                            "sid": str(service_id),
                            "src": str(source_id),
                            "seid": source_event_id.strip(),
                        },
                    )
                    .mappings()
                    .one()
                )
            session.execute(
                text(
                    "UPDATE monitoring_sources SET last_used_at=now(), updated_at=now() WHERE organisation_id=:org AND id=:src"  # noqa: E501
                ),
                {"org": str(organisation_id), "src": str(source_id)},
            )
            if not duplicate:
                _apply_monitoring_incident(
                    session,
                    organisation_id=organisation_id,
                    service_name=str(service["name"]),
                    service_site_id=service["primary_site_id"],
                    event=row,
                )
                # MVP 2C: notify only on significant derived-health transitions
                # (never on stale/unknown churn or routine healthy events).
                new_health = derive_health(
                    last_severity=severity, last_occurred_at=occurred, now=now
                )
                significant = (
                    new_health in ("healthy", "degraded", "unavailable")
                    and prev_health != new_health
                    and (
                        prev_health in ("healthy", "degraded", "unavailable")
                        or new_health in ("degraded", "unavailable")
                    )
                )
                if significant:
                    notify(
                        session,
                        organisation_id=organisation_id,
                        recipients=resolve_recipients(
                            session,
                            organisation_id=organisation_id,
                            roles=("owner", "admin"),
                            member_ids=[service["owner_member_id"]],
                        ),
                        category="health",
                        event_type="health_changed",
                        title=f"Service {service['name']} health {prev_health} -> {new_health}",
                        message=f"Derived health changed from {prev_health} to {new_health}.",
                        service_id=service_id,
                        dedupe_key=f"service:{service_id}:health:{prev_health}->{new_health}:{row['id']}",
                    )
                    _emit_ops(
                        session,
                        organisation_id=organisation_id,
                        event_type="service.health_changed",
                        payload={
                            "service_id": str(service_id),
                            "severity": new_health,
                            "status": new_health,
                            "previous_health": prev_health,
                        },
                        dedupe_ref=f"service:{service_id}:health:{row['id']}",
                    )
        event = MonitoringEventRecord(
            id=row["id"],
            organisation_id=row["organisation_id"],
            service_id=row["service_id"],
            asset_id=row["asset_id"],
            source_id=row["source_id"],
            source_event_id=row["source_event_id"],
            event_type=row["event_type"],
            severity=row["severity"],
            message=row["message"],
            occurred_at=row["occurred_at"],
            received_at=row["received_at"],
        )
        return IngestionResult(event=event, duplicate=duplicate)


__all__ = [
    "CreatedSource",
    "IngestionAuthError",
    "IngestionResult",
    "MonitoringEventRecord",
    "MonitoringSourceRecord",
    "STALE_THRESHOLD",
    "ServicePage",
    "ServiceRecord",
    "ServicesConflict",
    "ServicesNotFound",
    "ServicesStore",
    "ServicesValidationError",
    "TenantAuthorizationError",
    "derive_health",
    "generate_token",
    "hash_token",
]
