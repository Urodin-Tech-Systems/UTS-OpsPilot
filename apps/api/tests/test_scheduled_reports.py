"""Scheduled report API and cron helpers (MVP 3.4) contract tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.authz import permissions_for_role
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_optional_principal,
    get_scheduled_reports_store,
)
from opspilot_api.email.store import EmailValidationError
from opspilot_api.main import app
from opspilot_api.scheduled_reports_store import (
    ScheduledReportExecutionRecord,
    ScheduledReportRecord,
    next_run_after,
    parse_cron,
    validate_timezone,
)
from opspilot_api.security import derive_csrf_token

ORIGIN = "http://localhost:3000"
CSRF_SECRET = "csrf-secret-at-least-32-bytes-long"
SESSION_TOKEN = b"f" * 32
CSRF = derive_csrf_token(CSRF_SECRET, SESSION_TOKEN)
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
ACCOUNT_ID = uuid4()


def make_settings(**overrides) -> Settings:
    values = dict(
        app_env="development",
        session_csrf_secret=CSRF_SECRET,
        public_web_origin=ORIGIN,
        session_cookie_secure=False,
        _env_file=None,
    )
    values.update(overrides)
    return Settings(**values)


def principal() -> SessionPrincipal:
    return SessionPrincipal(
        account_id=ACCOUNT_ID,
        session_id=uuid4(),
        idle_expires_at=NOW + timedelta(minutes=30),
        absolute_expires_at=NOW + timedelta(hours=12),
        session_token=SESSION_TOKEN,
        csrf_token=CSRF,
    )


def report_record(organisation_id, **overrides) -> ScheduledReportRecord:
    values = dict(
        id=uuid4(),
        organisation_id=organisation_id,
        name="Daily operations",
        description="Summary",
        report_type="operational_summary",
        report_config={},
        schedule_cron="0 8 * * *",
        schedule_timezone="UTC",
        email_recipients=["ops@example.com"],
        email_template_category=None,
        enabled=True,
        last_run_at=None,
        last_run_status=None,
        last_run_error=None,
        next_run_at=NOW,
        created_by_member_id=uuid4(),
        created_at=NOW,
        updated_at=NOW,
    )
    values.update(overrides)
    return ScheduledReportRecord(**values)


def execution_record(organisation_id, report_id, **overrides) -> ScheduledReportExecutionRecord:
    values = dict(
        id=uuid4(),
        organisation_id=organisation_id,
        scheduled_report_id=report_id,
        scheduled_at=NOW,
        started_at=NOW,
        completed_at=None,
        status="queued",
        output_path=None,
        row_count=None,
        error=None,
        worker_job_id=uuid4(),
        retry_count=0,
        result_summary={},
        email_count=0,
    )
    values.update(overrides)
    return ScheduledReportExecutionRecord(**values)


class FakeScheduledStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None

    def _maybe_raise(self) -> None:
        if self.error is not None:
            raise self.error

    def list_reports(self, **kwargs):
        self.calls.append(("list_reports", kwargs))
        self._maybe_raise()
        return [report_record(kwargs["organisation_id"])]

    def create_report(self, **kwargs):
        self.calls.append(("create_report", kwargs))
        self._maybe_raise()
        return report_record(kwargs["organisation_id"], name=kwargs["name"])

    def get_report(self, **kwargs):
        self.calls.append(("get_report", kwargs))
        self._maybe_raise()
        return report_record(kwargs["organisation_id"])

    def update_report(self, **kwargs):
        self.calls.append(("update_report", kwargs))
        self._maybe_raise()
        return report_record(kwargs["organisation_id"], name=kwargs["name"] or "Daily operations")

    def delete_report(self, **kwargs):
        self.calls.append(("delete_report", kwargs))
        self._maybe_raise()

    def list_executions(self, **kwargs):
        self.calls.append(("list_executions", kwargs))
        self._maybe_raise()
        report_id = kwargs.get("report_id") or uuid4()
        return [execution_record(kwargs["organisation_id"], report_id)]

    def run_now(self, **kwargs):
        self.calls.append(("run_now", kwargs))
        self._maybe_raise()
        return execution_record(kwargs["organisation_id"], kwargs["report_id"])


@pytest.fixture
def client():
    yield TestClient(app, base_url=ORIGIN)
    app.dependency_overrides.clear()


def install(store, *, authenticated: bool = True):
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_scheduled_reports_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def unsafe_headers() -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": CSRF}


def test_scheduled_report_permissions_are_admin_only() -> None:
    for role in ("owner", "admin"):
        assert "scheduled_reports.read" in permissions_for_role(role)
        assert "scheduled_reports.manage" in permissions_for_role(role)
        assert "worker.read" in permissions_for_role(role)
        assert "email.history.read" in permissions_for_role(role)
        assert "email.retry" in permissions_for_role(role)
    for role in ("member", "viewer", "unknown"):
        assert "scheduled_reports.read" not in permissions_for_role(role)
        assert "scheduled_reports.manage" not in permissions_for_role(role)
        assert "worker.read" not in permissions_for_role(role)


def test_cron_parser_accepts_ranges_lists_and_steps() -> None:
    assert parse_cron("0 8 * * *") == (
        {0},
        {8},
        set(range(1, 32)),
        set(range(1, 13)),
        set(range(7)),
    )
    minute, hour, _, _, weekday = parse_cron("*/15 9-17 * * 1-5")
    assert minute == {0, 15, 30, 45}
    assert hour == set(range(9, 18))
    assert weekday == {1, 2, 3, 4, 5}
    assert parse_cron("0 0 * * 7")[4] == {0}
    for invalid in ("", "* * * *", "60 * * * *", "* 24 * * *", "* * 0 * *", "*/0 * * * *"):
        with pytest.raises(EmailValidationError):
            parse_cron(invalid)


def test_timezone_validation_and_next_run() -> None:
    assert validate_timezone("UTC") == "UTC"
    assert validate_timezone("Europe/London") == "Europe/London"
    for invalid in ("", "Local", "Mars/Olympus"):
        with pytest.raises(EmailValidationError):
            validate_timezone(invalid)
    nxt = next_run_after("0 8 * * *", "UTC", datetime(2026, 12, 16, 7, 30, tzinfo=UTC))
    assert nxt == datetime(2026, 12, 16, 8, 0, tzinfo=UTC)
    nxt = next_run_after("0 8 * * *", "UTC", datetime(2026, 12, 16, 8, 0, tzinfo=UTC))
    assert nxt == datetime(2026, 12, 17, 8, 0, tzinfo=UTC)


def test_scheduled_report_routes_enforce_auth_csrf_and_cache(client) -> None:
    store = FakeScheduledStore()
    install(store, authenticated=False)
    org = uuid4()
    assert client.get(f"/api/v1/organisations/{org}/scheduled-reports").status_code == 401
    install(store)
    payload = {
        "name": "Daily operations",
        "report_type": "operational_summary",
        "schedule_cron": "0 8 * * *",
        "schedule_timezone": "UTC",
        "email_recipients": ["ops@example.com"],
    }
    assert client.post(
        f"/api/v1/organisations/{org}/scheduled-reports", json=payload
    ).status_code == 403
    listed = client.get(f"/api/v1/organisations/{org}/scheduled-reports")
    assert listed.status_code == 200
    assert listed.json()["items"][0]["next_run_at"] is not None
    assert listed.headers["cache-control"] == "no-store"
    created = client.post(
        f"/api/v1/organisations/{org}/scheduled-reports",
        json=payload,
        headers=unsafe_headers(),
    )
    assert created.status_code == 201
    assert created.json()["name"] == "Daily operations"


def test_scheduled_report_lifecycle_routes(client) -> None:
    store = FakeScheduledStore()
    install(store)
    org = uuid4()
    report_id = uuid4()
    base = f"/api/v1/organisations/{org}/scheduled-reports"
    got = client.get(f"{base}/{report_id}")
    assert got.status_code == 200
    updated = client.patch(
        f"{base}/{report_id}",
        json={"name": "Weekly operations", "enabled": False},
        headers=unsafe_headers(),
    )
    assert updated.status_code == 200
    assert store.calls[-1][1]["enabled"] is False
    ran = client.post(
        f"{base}/{report_id}/run", headers=unsafe_headers()
    )
    assert ran.status_code == 202
    assert ran.json()["status"] == "queued"
    executions = client.get(f"{base}/executions?limit=10")
    assert executions.status_code == 200
    assert len(executions.json()["items"]) == 1
    deleted = client.delete(f"{base}/{report_id}", headers=unsafe_headers())
    assert deleted.status_code == 204
    assert store.calls[-1][0] == "delete_report"


def test_scheduled_report_errors_map_to_contract(client) -> None:
    store = FakeScheduledStore()
    install(store)
    org = uuid4()
    store.error = EmailValidationError("invalid_schedule_cron")
    invalid = client.post(
        f"/api/v1/organisations/{org}/scheduled-reports",
        json={
            "name": "Bad",
            "report_type": "operational_summary",
            "schedule_cron": "bad",
            "email_recipients": ["ops@example.com"],
        },
        headers=unsafe_headers(),
    )
    assert invalid.status_code == 422
    assert invalid.headers["cache-control"] == "no-store"
