"""Operational reporting API contract tests (MVP 2C)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_optional_principal,
    get_reports_store,
)
from opspilot_api.main import app
from opspilot_api.reports import incidents_to_csv
from opspilot_api.reports_store import (
    ExportRow,
    HealthDistribution,
    NameCount,
    ReportsStore,
    ReportSummary,
    ReportsValidationError,
    ServiceIncidentCount,
    TrendPoint,
)
from opspilot_api.security import derive_csrf_token

ORIGIN = "http://localhost:3000"
CSRF_SECRET = "csrf-secret-at-least-32-bytes-long"
SESSION_TOKEN = b"s" * 32
CSRF = derive_csrf_token(CSRF_SECRET, SESSION_TOKEN)
NOW = datetime.now(UTC)


def make_settings(**overrides) -> Settings:
    values = {
        "app_env": "development",
        "session_csrf_secret": CSRF_SECRET,
        "public_web_origin": ORIGIN,
        "session_cookie_secure": False,
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


def principal() -> SessionPrincipal:
    return SessionPrincipal(
        account_id=uuid4(),
        session_id=uuid4(),
        idle_expires_at=NOW + timedelta(minutes=30),
        absolute_expires_at=NOW + timedelta(hours=12),
        session_token=SESSION_TOKEN,
        csrf_token=CSRF,
    )


def summary(organisation_id: UUID) -> ReportSummary:
    return ReportSummary(
        organisation_id=organisation_id,
        period_from=NOW - timedelta(days=30),
        period_to=NOW,
        services_total=3,
        services_monitored=2,
        services_unmonitored=1,
        health_distribution=HealthDistribution(
            healthy=1, degraded=1, unavailable=0, unknown=1, stale=0
        ),
        incidents_active=2,
        incidents_unassigned=1,
        incidents_by_status=[NameCount(name="open", count=2)],
        incidents_by_severity_active=[NameCount(name="critical", count=1)],
        incidents_created_in_period=4,
        incidents_resolved_in_period=2,
        avg_resolution_hours=5.5,
        incidents_by_service_in_period=[
            ServiceIncidentCount(
                service_id=uuid4(),
                service_name="Payments API",
                service_identifier="payments-api",
                count=4,
            )
        ],
        trend=[TrendPoint(day="2026-01-01", created=1, resolved=0)],
    )


def export_row(**overrides) -> ExportRow:
    values = {
        "reference": "INC-000001",
        "title": "Payments API unavailable",
        "severity": "critical",
        "status": "open",
        "service_name": "Payments API",
        "service_identifier": "payments-api",
        "site_name": None,
        "assignee_label": None,
        "source": "manual",
        "created_at": NOW,
        "resolved_at": None,
        "resolution_hours": None,
    }
    values.update(overrides)
    return ExportRow(**values)


class FakeReportsStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None

    def _record(self, name: str, kwargs: dict) -> None:
        self.calls.append((name, kwargs))
        if self.error is not None:
            raise self.error

    def summary(self, **kwargs):
        self._record("summary", kwargs)
        return summary(kwargs["organisation_id"])

    def export_incidents(self, **kwargs):
        self._record("export_incidents", kwargs)
        return [export_row()]


@pytest.fixture
def client():
    yield TestClient(app, base_url=ORIGIN)
    app.dependency_overrides.clear()


def install(store, *, authenticated: bool = True):
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_reports_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def test_report_routes_require_authentication(client) -> None:
    install(FakeReportsStore(), authenticated=False)
    assert client.get(f"/api/v1/organisations/{uuid4()}/reports/summary").status_code == 401
    assert client.get(f"/api/v1/organisations/{uuid4()}/reports/incidents.csv").status_code == 401


def test_summary_shape_and_filters_forwarded(client) -> None:
    store = FakeReportsStore()
    install(store)
    org = uuid4()
    response = client.get(
        f"/api/v1/organisations/{org}/reports/summary?severity=critical&status=open"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["services_total"] == 3
    assert body["services_monitored"] == 2
    assert body["health_distribution"]["degraded"] == 1
    assert body["incidents_active"] == 2
    assert body["incidents_created_in_period"] == 4
    assert body["avg_resolution_hours"] == 5.5
    assert body["trend"][0]["created"] == 1
    assert response.headers["cache-control"] == "no-store"
    kwargs = store.calls[0][1]
    assert kwargs["severity"] == "critical"
    assert kwargs["status"] == "open"


def test_csv_export_headers_and_attachment(client) -> None:
    install(FakeReportsStore())
    response = client.get(f"/api/v1/organisations/{uuid4()}/reports/incidents.csv")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert "incidents-export.csv" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"
    lines = response.text.strip().splitlines()
    assert lines[0].startswith("reference,title,severity")
    assert "INC-000001" in lines[1]


def test_csv_formula_injection_neutralised() -> None:
    row = export_row(title="=cmd|evil", service_name="+formula", reference="@INC")
    body = incidents_to_csv([row])
    assert "'=cmd|evil" in body
    assert "'+formula" in body
    assert "'@INC" in body


def test_report_error_mapping(client) -> None:
    store = FakeReportsStore()
    install(store)
    org = uuid4()
    store.error = ReportsValidationError("invalid_range")
    response = client.get(f"/api/v1/organisations/{org}/reports/summary")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_RANGE"

    store.error = TenantAuthorizationError("permission_denied")
    assert client.get(f"/api/v1/organisations/{org}/reports/incidents.csv").status_code == 403


def test_store_type_exported() -> None:
    assert ReportsStore is not None
