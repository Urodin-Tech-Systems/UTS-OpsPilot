"""Notifications API contract tests (MVP 2C)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_notifications_store,
    get_optional_principal,
)
from opspilot_api.main import app
from opspilot_api.notifications_store import (
    NotificationPage,
    NotificationRecord,
    NotificationsNotFound,
    NotificationsStore,
    NotificationsValidationError,
    PreferenceRecord,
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


def notification_record(organisation_id: UUID, **overrides) -> NotificationRecord:
    values = {
        "id": uuid4(),
        "organisation_id": organisation_id,
        "recipient_member_id": uuid4(),
        "recipient_label": "Synthetic Member",
        "category": "incidents",
        "event_type": "incident_created",
        "title": "Incident INC-000001 created",
        "message": "Payments API unavailable",
        "incident_id": uuid4(),
        "incident_reference": "INC-000001",
        "service_id": uuid4(),
        "service_identifier": "payments-api",
        "service_name": "Payments API",
        "read_at": None,
        "created_at": NOW,
    }
    values.update(overrides)
    return NotificationRecord(**values)


def preference_record(organisation_id: UUID) -> PreferenceRecord:
    return PreferenceRecord(
        organisation_id=organisation_id,
        member_id=uuid4(),
        member_label="Synthetic Member",
        incidents_enabled=True,
        assignments_enabled=True,
        health_enabled=False,
        updated_at=NOW,
    )


class FakeNotificationsStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None

    def _record(self, name: str, kwargs: dict) -> None:
        self.calls.append((name, kwargs))
        if self.error is not None:
            raise self.error

    def list_notifications(self, **kwargs):
        self._record("list_notifications", kwargs)
        return NotificationPage(
            items=[notification_record(kwargs["organisation_id"])],
            total=1,
            unread_total=1,
        )

    def mark_read(self, **kwargs):
        self._record("mark_read", kwargs)
        return notification_record(kwargs["organisation_id"], read_at=NOW)

    def mark_all_read(self, **kwargs):
        self._record("mark_all_read", kwargs)
        return 3

    def get_preferences(self, **kwargs):
        self._record("get_preferences", kwargs)
        return preference_record(kwargs["organisation_id"])

    def update_preferences(self, **kwargs):
        self._record("update_preferences", kwargs)
        record = preference_record(kwargs["organisation_id"])
        return PreferenceRecord(
            organisation_id=record.organisation_id,
            member_id=record.member_id,
            member_label=record.member_label,
            incidents_enabled=kwargs.get("incidents_enabled")
            if kwargs.get("incidents_enabled") is not None
            else record.incidents_enabled,
            assignments_enabled=record.assignments_enabled,
            health_enabled=record.health_enabled,
            updated_at=NOW,
        )


@pytest.fixture
def client():
    yield TestClient(app, base_url=ORIGIN)
    app.dependency_overrides.clear()


def install(store, *, authenticated: bool = True):
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_notifications_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def unsafe_headers() -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": CSRF}


def test_notification_routes_require_authentication(client) -> None:
    install(FakeNotificationsStore(), authenticated=False)
    assert client.get(f"/api/v1/organisations/{uuid4()}/notifications").status_code == 401


def test_list_notifications_shape_and_unread_total(client) -> None:
    store = FakeNotificationsStore()
    install(store)
    response = client.get(f"/api/v1/organisations/{uuid4()}/notifications?unread_only=true")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["unread_total"] == 1
    assert body["items"][0]["incident_reference"] == "INC-000001"
    assert body["items"][0]["read_at"] is None
    assert response.headers["cache-control"] == "no-store"
    assert store.calls[0][1]["unread_only"] is True


def test_mark_read_requires_csrf(client) -> None:
    install(FakeNotificationsStore())
    org, nid = uuid4(), uuid4()
    missing = client.post(f"/api/v1/organisations/{org}/notifications/{nid}/read")
    assert missing.status_code == 403
    ok = client.post(
        f"/api/v1/organisations/{org}/notifications/{nid}/read", headers=unsafe_headers()
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["read_at"] is not None


def test_mark_all_read_and_preferences(client) -> None:
    install(FakeNotificationsStore())
    org = uuid4()
    response = client.post(
        f"/api/v1/organisations/{org}/notifications/read-all", headers=unsafe_headers()
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"updated": 3}

    prefs = client.get(f"/api/v1/organisations/{org}/notifications/preferences")
    assert prefs.status_code == 200, prefs.text
    assert prefs.json()["health_enabled"] is False

    updated = client.put(
        f"/api/v1/organisations/{org}/notifications/preferences",
        json={"incidents_enabled": False},
        headers=unsafe_headers(),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["incidents_enabled"] is False

    missing_csrf = client.put(
        f"/api/v1/organisations/{org}/notifications/preferences",
        json={"incidents_enabled": True},
    )
    assert missing_csrf.status_code == 403


def test_notification_error_mapping(client) -> None:
    store = FakeNotificationsStore()
    install(store)
    org, nid = uuid4(), uuid4()
    store.error = NotificationsNotFound("notification_not_found")
    assert (
        client.post(
            f"/api/v1/organisations/{org}/notifications/{nid}/read", headers=unsafe_headers()
        ).status_code
        == 404
    )

    store.error = NotificationsValidationError("invalid_category")
    assert client.get(f"/api/v1/organisations/{org}/notifications").status_code == 422

    store.error = TenantAuthorizationError("permission_denied")
    assert client.get(f"/api/v1/organisations/{org}/notifications").status_code == 403


def test_store_type_exported() -> None:
    assert NotificationsStore is not None
