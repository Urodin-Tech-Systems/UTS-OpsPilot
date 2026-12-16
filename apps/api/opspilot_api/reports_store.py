"""Operational reporting (MVP 2C).

Current-state metrics (service counts/health, active incidents) are
computed over live records and labelled as such. Period metrics
(created/resolved in range, trends, resolution duration) use explicit
[from, to) windows. The two are never blended: period counts can
legitimately differ from current totals.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from .authz import authorize_organisation
from .services_store import derive_health

READ = "reports.read"
EXPORT = "reports.export"

SEVERITIES = {"low", "medium", "high", "critical"}
STATUSES = {"open", "acknowledged", "investigating", "resolved", "closed"}
MAX_RANGE = timedelta(days=366)
EXPORT_LIMIT = 1000


class ReportsValidationError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class NameCount:
    name: str | None
    count: int
    avg_resolution_hours: float | None = None


@dataclass(frozen=True)
class ServiceIncidentCount:
    service_id: UUID
    service_name: str | None
    service_identifier: str | None
    count: int


@dataclass(frozen=True)
class TrendPoint:
    day: str
    created: int
    resolved: int


@dataclass(frozen=True)
class HealthDistribution:
    healthy: int = 0
    degraded: int = 0
    unavailable: int = 0
    unknown: int = 0
    stale: int = 0


@dataclass(frozen=True)
class ReportSummary:
    organisation_id: UUID
    period_from: datetime
    period_to: datetime
    # current-state
    services_total: int
    services_monitored: int
    services_unmonitored: int
    health_distribution: HealthDistribution
    incidents_active: int
    incidents_unassigned: int
    incidents_by_status: list[NameCount]
    incidents_by_severity_active: list[NameCount]
    # period
    incidents_created_in_period: int
    incidents_resolved_in_period: int
    avg_resolution_hours: float | None
    incidents_by_service_in_period: list[ServiceIncidentCount]
    trend: list[TrendPoint]


@dataclass(frozen=True)
class ExportRow:
    reference: str
    title: str
    severity: str
    status: str
    service_name: str | None
    service_identifier: str | None
    site_name: str | None
    assignee_label: str | None
    source: str
    created_at: datetime
    resolved_at: datetime | None
    resolution_hours: float | None


def _validate_filters(
    *,
    period_from: datetime | None,
    period_to: datetime | None,
    service_id: UUID | None,
    severity: str | None,
    status: str | None,
    site_id: UUID | None,
) -> tuple[datetime, datetime]:
    now = datetime.now(UTC)
    end = period_to or now
    start = period_from or (end - timedelta(days=30))
    if start.tzinfo is None:
        start = start.replace(tzinfo=UTC)
    if end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    if end <= start:
        raise ReportsValidationError("invalid_range")
    if end - start > MAX_RANGE:
        raise ReportsValidationError("range_too_large")
    if severity is not None and severity not in SEVERITIES:
        raise ReportsValidationError("invalid_severity")
    if status is not None and status not in STATUSES:
        raise ReportsValidationError("invalid_status")
    return start, end


class ReportsStore:
    """Tenant operational reporting after verified-session authorization."""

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

    def _validate_refs(
        self,
        session: Session,
        *,
        org: UUID,
        service_id: UUID | None,
        site_id: UUID | None,
    ) -> None:
        if service_id is not None:
            svc = session.execute(
                text("SELECT id FROM services WHERE organisation_id = :org AND id = :sid"),
                {"org": str(org), "sid": str(service_id)},
            ).first()
            if svc is None:
                raise ReportsValidationError("invalid_service")
        if site_id is not None:
            site = session.execute(
                text("SELECT id FROM sites WHERE organisation_id = :org AND id = :site"),
                {"org": str(org), "site": str(site_id)},
            ).first()
            if site is None:
                raise ReportsValidationError("invalid_site")

    @staticmethod
    def _period_where(
        *,
        org: UUID,
        service_id: UUID | None,
        severity: str | None,
        status: str | None,
        site_id: UUID | None,
    ) -> tuple[str, dict[str, Any]]:
        clauses = ["i.organisation_id = :org"]
        params: dict[str, Any] = {"org": str(org)}
        if service_id is not None:
            clauses.append("i.service_id = :sid")
            params["sid"] = str(service_id)
        if severity is not None:
            clauses.append("i.severity = :sev")
            params["sev"] = severity
        if status is not None:
            clauses.append("i.status = :status")
            params["status"] = status
        if site_id is not None:
            clauses.append("i.site_id = :site")
            params["site"] = str(site_id)
        return " AND ".join(clauses), params

    def summary(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        period_from: datetime | None = None,
        period_to: datetime | None = None,
        service_id: UUID | None = None,
        severity: str | None = None,
        status: str | None = None,
        site_id: UUID | None = None,
    ) -> ReportSummary:
        start, end = _validate_filters(
            period_from=period_from,
            period_to=period_to,
            service_id=service_id,
            severity=severity,
            status=status,
            site_id=site_id,
        )
        with self._factory_for(account_id, organisation_id)() as session:
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            org = context.organisation_id
            self._validate_refs(session, org=org, service_id=service_id, site_id=site_id)
            where, params = self._period_where(
                org=org, service_id=service_id, severity=severity, status=status, site_id=site_id
            )

            # --- current-state services + health (unfiltered by period) ---
            svc_rows = (
                session.execute(
                    text("""
                    SELECT s.id,
                           latest.severity AS last_severity,
                           latest.occurred_at AS last_occurred_at,
                           EXISTS (SELECT 1 FROM monitoring_events me
                                     WHERE me.service_id = s.id
                                       AND me.organisation_id = s.organisation_id) AS monitored
                      FROM services s
                      LEFT JOIN LATERAL (
                           SELECT severity, occurred_at
                             FROM monitoring_events
                            WHERE service_id = s.id AND organisation_id = s.organisation_id
                            ORDER BY occurred_at DESC, received_at DESC, id DESC
                            LIMIT 1
                      ) latest ON true
                     WHERE s.organisation_id = :org AND s.status = 'active'
                """),
                    {"org": str(org)},
                )
                .mappings()
                .all()
            )
            now = datetime.now(UTC)
            dist = {"healthy": 0, "degraded": 0, "unavailable": 0, "unknown": 0, "stale": 0}
            monitored = 0
            for r in svc_rows:
                health = derive_health(
                    last_severity=r["last_severity"],
                    last_occurred_at=r["last_occurred_at"],
                    now=now,
                )
                dist[health] = dist.get(health, 0) + 1
                if r["monitored"]:
                    monitored += 1
            services_total = len(svc_rows)

            # --- current-state incidents ( honour service/severity/status/site filters ) ---
            active_total = session.execute(
                text(
                    f"SELECT count(*) FROM incidents i WHERE {where} AND i.status IN "
                    "('open','acknowledged','investigating')"
                ),
                params,
            ).scalar_one()
            unassigned = session.execute(
                text(
                    f"SELECT count(*) FROM incidents i WHERE {where} AND i.status IN "
                    "('open','acknowledged','investigating') AND i.assignee_member_id IS NULL"
                ),
                params,
            ).scalar_one()
            by_status_rows = (
                session.execute(
                    text(
                        f"SELECT i.status AS name, count(*) AS c FROM incidents i WHERE {where} "
                        "GROUP BY i.status ORDER BY i.status"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
            by_sev_rows = (
                session.execute(
                    text(
                        f"SELECT i.severity AS name, count(*) AS c FROM incidents i WHERE "
                        f"{where} AND i.status IN ('open','acknowledged','investigating') GROUP BY "
                        "i.severity ORDER BY i.severity"
                    ),
                    params,
                )
                .mappings()
                .all()
            )

            # --- period metrics ---
            p = dict(params)
            p["from"] = start
            p["to"] = end
            created_in = session.execute(
                text(
                    f"SELECT count(*) FROM incidents i WHERE {where} AND i.created_at >= :from "
                    "AND i.created_at < :to"
                ),
                p,
            ).scalar_one()
            resolved_in = session.execute(
                text(
                    f"SELECT count(*) FROM incidents i WHERE {where} AND i.resolved_at >= :from "
                    "AND i.resolved_at < :to"
                ),
                p,
            ).scalar_one()
            avg_row = (
                session.execute(
                    text(f"""
                    SELECT avg(EXTRACT(EPOCH FROM (i.resolved_at - i.created_at)) / 3600.0) AS hrs
                      FROM incidents i WHERE {where}
                        AND i.resolved_at >= :from AND i.resolved_at < :to
                """),
                    p,
                )
                .mappings()
                .first()
            )
            avg_hours = avg_row["hrs"] if avg_row and avg_row["hrs"] is not None else None

            by_service_rows = (
                session.execute(
                    text(f"""
                    SELECT i.service_id AS sid, s.name AS sname, s.identifier AS sident, count(*)
                    AS c
                      FROM incidents i
                      LEFT JOIN services s ON s.id = i.service_id AND s.organisation_id =
                      i.organisation_id
                     WHERE {where} AND i.created_at >= :from AND i.created_at < :to
                     GROUP BY i.service_id, s.name, s.identifier
                     ORDER BY c DESC, sname
                """),
                    p,
                )
                .mappings()
                .all()
            )

            trend_rows = (
                session.execute(
                    text(f"""
                    SELECT d::date AS day,
                           (SELECT count(*) FROM incidents i WHERE {where} AND i.created_at >= d
                           AND i.created_at < d + interval '1 day') AS created,
                           (SELECT count(*) FROM incidents i WHERE {where} AND i.resolved_at >= d
                           AND i.resolved_at < d + interval '1 day') AS resolved
                      FROM generate_series(CAST(:from AS timestamptz),
                                           CAST(:to AS timestamptz) - interval '1
                      day', interval '1 day') AS d
                     ORDER BY d
                """),
                    p,
                )
                .mappings()
                .all()
            )

            return ReportSummary(
                organisation_id=org,
                period_from=start,
                period_to=end,
                services_total=services_total,
                services_monitored=int(monitored),
                services_unmonitored=services_total - int(monitored),
                health_distribution=HealthDistribution(
                    healthy=dist.get("healthy", 0),
                    degraded=dist.get("degraded", 0),
                    unavailable=dist.get("unavailable", 0),
                    unknown=dist.get("unknown", 0),
                    stale=dist.get("stale", 0),
                ),
                incidents_active=int(active_total or 0),
                incidents_unassigned=int(unassigned or 0),
                incidents_by_status=[
                    NameCount(name=r["name"], count=int(r["c"])) for r in by_status_rows
                ],
                incidents_by_severity_active=[
                    NameCount(name=r["name"], count=int(r["c"])) for r in by_sev_rows
                ],
                incidents_created_in_period=int(created_in or 0),
                incidents_resolved_in_period=int(resolved_in or 0),
                avg_resolution_hours=float(avg_hours) if avg_hours is not None else None,
                incidents_by_service_in_period=[
                    ServiceIncidentCount(
                        service_id=r["sid"],
                        service_name=r["sname"],
                        service_identifier=r["sident"],
                        count=int(r["c"]),
                    )
                    for r in by_service_rows
                ],
                trend=[
                    TrendPoint(
                        day=str(r["day"]),
                        created=int(r["created"] or 0),
                        resolved=int(r["resolved"] or 0),
                    )
                    for r in trend_rows
                ],
            )

    def export_incidents(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        period_from: datetime | None = None,
        period_to: datetime | None = None,
        service_id: UUID | None = None,
        severity: str | None = None,
        status: str | None = None,
        site_id: UUID | None = None,
    ) -> list[ExportRow]:
        start, end = _validate_filters(
            period_from=period_from,
            period_to=period_to,
            service_id=service_id,
            severity=severity,
            status=status,
            site_id=site_id,
        )
        with self._factory_for(account_id, organisation_id)() as session:
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=EXPORT
            )
            org = context.organisation_id
            self._validate_refs(session, org=org, service_id=service_id, site_id=site_id)
            where, params = self._period_where(
                org=org, service_id=service_id, severity=severity, status=status, site_id=site_id
            )
            params["from"] = start
            params["to"] = end
            params["limit"] = EXPORT_LIMIT
            rows = (
                session.execute(
                    text(f"""
                    SELECT i.reference, i.title, i.severity, i.status,
                           s.name AS service_name, s.identifier AS service_identifier,
                           st.name AS site_name, am.display_name AS assignee_label,
                           i.source, i.created_at, i.resolved_at
                      FROM incidents i
                      LEFT JOIN services s ON s.id = i.service_id AND s.organisation_id =
                      i.organisation_id
                      LEFT JOIN sites st ON st.id = i.site_id AND st.organisation_id =
                      i.organisation_id
                      LEFT JOIN organisation_members am ON am.id = i.assignee_member_id AND
                      am.organisation_id = i.organisation_id
                     WHERE {where} AND i.created_at >= :from AND i.created_at < :to
                     ORDER BY i.created_at DESC, i.id DESC
                     LIMIT :limit
                """),
                    params,
                )
                .mappings()
                .all()
            )
            out: list[ExportRow] = []
            for r in rows:
                hours = None
                if r["resolved_at"] is not None and r["created_at"] is not None:
                    delta = r["resolved_at"] - r["created_at"]
                    hours = round(delta.total_seconds() / 3600.0, 2)
                out.append(
                    ExportRow(
                        reference=r["reference"],
                        title=r["title"],
                        severity=r["severity"],
                        status=r["status"],
                        service_name=r["service_name"],
                        service_identifier=r["service_identifier"],
                        site_name=r["site_name"],
                        assignee_label=r["assignee_label"],
                        source=r["source"],
                        created_at=r["created_at"],
                        resolved_at=r["resolved_at"],
                        resolution_hours=hours,
                    )
                )
            return out


__all__ = [
    "ExportRow",
    "HealthDistribution",
    "NameCount",
    "ReportsStore",
    "ReportsValidationError",
    "ReportSummary",
    "ServiceIncidentCount",
    "TrendPoint",
]
