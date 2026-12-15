"""Incident Management API contract tests (MVP 2B)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_incidents_store,
    get_optional_principal,
)
from opspilot_api.incidents_store import (
    IncidentActivityRecord,
    IncidentEventRecord,
    IncidentPage,
    IncidentRecord,
    IncidentsConflict,
    IncidentsNotFound,
    IncidentsValidationError,
)
from opspilot_api.main import app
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


def incident_record(organisation_id: UUID, **overrides) -> IncidentRecord:
    values = {
        "id": uuid4(),
        "organisation_id": organisation_id,
        "reference": "INC-000001",
        "title": "Payments API unavailable",
        "description": "Synthetic outage",
        "severity": "critical",
        "status": "open",
        "service_id": uuid4(),
        "service_identifier": "payments-api",
        "service_name": "Payments API",
        "site_id": None,
        "site_name": None,
        "asset_id": None,
        "asset_name": None,
        "source": "manual",
        "triggering_event_id": None,
        "creator_member_id": uuid4(),
        "creator_label": "Synthetic Member",
        "assignee_member_id": None,
        "assignee_label": None,
        "acknowledged_at": None,
        "resolved_at": None,
        "resolution_summary": None,
        "closed_at": None,
        "created_at": NOW,
        "updated_at": NOW,
        "event_count": 0,
    }
    values.update(overrides)
    return IncidentRecord(**values)


class FakeIncidentsStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None
        self.created = True

    def _record(self, name: str, kwargs: dict) -> None:
        self.calls.append((name, kwargs))
        if self.error is not None:
            raise self.error

    def _record_for(self, name: str, kwargs: dict) -> IncidentRecord:
        self._record(name, kwargs)
        return incident_record(kwargs["organisation_id"])

    def list_incidents(self, **kwargs):
        self._record("list_incidents", kwargs)
        record = incident_record(kwargs["organisation_id"])
        return IncidentPage(
            items=[record], total=1, active_total=1, high_total=1, unassigned_total=1
        )

    def get_incident(self, **kwargs):
        return self._record_for("get_incident", kwargs)

    def list_activity(self, **kwargs):
        self._record("list_activity", kwargs)
        return [
            IncidentActivityRecord(
                id=uuid4(),
                incident_id=kwargs["incident_id"],
                actor_member_id=uuid4(),
                actor_label="Synthetic Member",
                action="created",
                note="Incident created manually.",
                from_status=None,
                to_status="open",
                from_severity=None,
                to_severity="critical",
                related_event_id=None,
                created_at=NOW,
            )
        ]

    def list_incident_events(self, **kwargs):
        self._record("list_incident_events", kwargs)
        return [
            IncidentEventRecord(
                event_id=uuid4(),
                source_event_id="evt-1",
                event_type="alert",
                severity="critical",
                message="down",
                occurred_at=NOW,
                received_at=NOW,
                associated_at=NOW,
            )
        ]

    def create_incident(self, **kwargs):
        return self._record_for("create_incident", kwargs)

    def create_incident_from_event(self, **kwargs):
        record = self._record_for("create_incident_from_event", kwargs)
        return record, self.created

    def acknowledge(self, **kwargs):
        return self._record_for("acknowledge", kwargs)

    def start_investigation(self, **kwargs):
        return self._record_for("start_investigation", kwargs)

    def assign(self, **kwargs):
        return self._record_for("assign", kwargs)

    def set_severity(self, **kwargs):
        return self._record_for("set_severity", kwargs)

    def resolve(self, **kwargs):
        return self._record_for("resolve", kwargs)

    def reopen(self, **kwargs):
        return self._record_for("reopen", kwargs)

    def close(self, **kwargs):
        return self._record_for("close", kwargs)

    def add_note(self, **kwargs):
        self._record("add_note", kwargs)
        return IncidentActivityRecord(
            id=uuid4(),
            incident_id=kwargs["incident_id"],
            actor_member_id=uuid4(),
            actor_label="Synthetic Member",
            action="investigation_note",
            note=kwargs["note"],
            from_status=None,
            to_status=None,
            from_severity=None,
            to_severity=None,
            related_event_id=None,
            created_at=NOW,
        )


@pytest.fixture
def client():
    yield TestClient(app, base_url=ORIGIN)
    app.dependency_overrides.clear()


def install(store, *, authenticated: bool = True):
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_incidents_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def unsafe_headers() -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": CSRF}


def create_payload(service_id: UUID) -> dict:
    return {
        "title": "Payments API unavailable",
        "description": "Synthetic outage",
        "severity": "critical",
        "service_id": str(service_id),
    }


def test_incident_routes_require_authentication(client) -> None:
    org = uuid4()
    install(FakeIncidentsStore(), authenticated=False)
    assert client.get(f"/api/v1/organisations/{org}/incidents").status_code == 401


def test_list_incidents_returns_summary_shape(client) -> None:
    install(FakeIncidentsStore())
    response = client.get(f"/api/v1/organisations/{uuid4()}/incidents")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["active_total"] == 1
    assert body["high_total"] == 1
    assert body["unassigned_total"] == 1
    assert body["items"][0]["reference"] == "INC-000001"
    assert body["items"][0]["status"] == "open"
    assert response.headers["cache-control"] == "no-store"


def test_create_incident_requires_csrf(client) -> None:
    install(FakeIncidentsStore())
    org = uuid4()
    payload = create_payload(uuid4())
    missing = client.post(f"/api/v1/organisations/{org}/incidents", json=payload)
    assert missing.status_code == 403
    ok = client.post(
        f"/api/v1/organisations/{org}/incidents", json=payload, headers=unsafe_headers()
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["severity"] == "critical"


def test_create_incident_validation_and_conflict_mapping(client) -> None:
    store = FakeIncidentsStore()
    store.error = IncidentsValidationError("invalid_service")
    install(store)
    response = client.post(
        f"/api/v1/organisations/{uuid4()}/incidents",
        json=create_payload(uuid4()),
        headers=unsafe_headers(),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_SERVICE"

    store.error = IncidentsConflict("invalid_transition")
    response = client.post(
        f"/api/v1/organisations/{uuid4()}/incidents",
        json=create_payload(uuid4()),
        headers=unsafe_headers(),
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "INVALID_TRANSITION"


def test_get_incident_missing_maps_to_not_found(client) -> None:
    store = FakeIncidentsStore()
    store.error = IncidentsNotFound("incident_not_found")
    install(store)
    response = client.get(f"/api/v1/organisations/{uuid4()}/incidents/{uuid4()}")
    assert response.status_code == 404


def test_forbidden_permission_maps_to_forbidden(client) -> None:
    store = FakeIncidentsStore()
    store.error = TenantAuthorizationError("permission_denied")
    install(store)
    response = client.get(f"/api/v1/organisations/{uuid4()}/incidents")
    assert response.status_code == 403


def test_create_from_event_idempotent_status_codes(client) -> None:
    store = FakeIncidentsStore()
    install(store)
    org, service_id, event_id = uuid4(), uuid4(), uuid4()
    url = (
        f"/api/v1/organisations/{org}/services/{service_id}"
        f"/monitoring-events/{event_id}/incidents"
    )
    created = client.post(url, headers=unsafe_headers())
    assert created.status_code == 201, created.text
    store.created = False
    existing = client.post(url, headers=unsafe_headers())
    assert existing.status_code == 200, existing.text


def test_lifecycle_actions_and_note(client) -> None:
    install(FakeIncidentsStore())
    org, incident_id = uuid4(), uuid4()
    base = f"/api/v1/organisations/{org}/incidents/{incident_id}"
    for suffix, payload in (
        ("acknowledge", None),
        ("start-investigation", None),
        ("assign", {"assignee_member_id": str(uuid4())}),
        ("severity", {"severity": "high"}),
        ("resolve", {"resolution_summary": "Recovered."}),
        ("reopen", {"reason": "Regressed."}),
        ("close", None),
    ):
        response = client.post(f"{base}/{suffix}", json=payload, headers=unsafe_headers())
        assert response.status_code == 200, (suffix, response.text)
    note = client.post(f"{base}/notes", json={"note": "Investigating."}, headers=unsafe_headers())
    assert note.status_code == 201, note.text
    assert note.json()["action"] == "investigation_note"


def test_detail_includes_activity_and_events(client) -> None:
    install(FakeIncidentsStore())
    response = client.get(f"/api/v1/organisations/{uuid4()}/incidents/{uuid4()}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["activity"][0]["action"] == "created"
    assert body["events"][0]["source_event_id"] == "evt-1"


def test_incident_payload_validation(client) -> None:
    install(FakeIncidentsStore())
    org = uuid4()
    bad_severity = client.post(
        f"/api/v1/organisations/{org}/incidents",
        json={"title": "x", "severity": "urgent", "service_id": str(uuid4())},
        headers=unsafe_headers(),
    )
    assert bad_severity.status_code == 422
    blank_title = client.post(
        f"/api/v1/organisations/{org}/incidents",
        json={"title": "  ", "severity": "low", "service_id": str(uuid4())},
        headers=unsafe_headers(),
    )
    assert blank_title.status_code == 422
    blank_summary = client.post(
        f"/api/v1/organisations/{org}/incidents/{uuid4()}/resolve",
        json={"resolution_summary": " "},
        headers=unsafe_headers(),
    )
    assert blank_summary.status_code == 422
