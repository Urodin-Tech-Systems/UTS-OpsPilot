"""Service Registry & Monitoring API contract tests (MVP 2A)."""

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
    get_services_store,
)
from opspilot_api.main import app
from opspilot_api.security import derive_csrf_token
from opspilot_api.services_store import (
    CreatedSource,
    IngestionAuthError,
    IngestionResult,
    MonitoringEventRecord,
    MonitoringSourceRecord,
    ServicePage,
    ServiceRecord,
    ServicesConflict,
    ServicesNotFound,
    ServicesValidationError,
    derive_health,
    generate_token,
    hash_token,
)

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


def service_record(organisation_id: UUID, **overrides) -> ServiceRecord:
    values = {
        "id": uuid4(),
        "organisation_id": organisation_id,
        "identifier": "payments-api",
        "name": "Payments API",
        "description": None,
        "category": "payments",
        "environment": "production",
        "criticality": "high",
        "owner_member_id": None,
        "owner_label": None,
        "primary_site_id": None,
        "primary_site_name": None,
        "status": "active",
        "archived_at": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return ServiceRecord(**values)


def source_record(organisation_id: UUID, service_id: UUID) -> MonitoringSourceRecord:
    return MonitoringSourceRecord(
        id=uuid4(),
        organisation_id=organisation_id,
        service_id=service_id,
        label="prometheus",
        status="active",
        created_at=NOW,
        updated_at=NOW,
        last_used_at=None,
    )


class FakeServicesStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None
        self.service: ServiceRecord | None = None
        self.services: list[ServiceRecord] = []
        self.source: MonitoringSourceRecord | None = None
        self.token = "opspilot_ing_synthetic-token-value"
        self.ingestion_error: Exception | None = None

    def _record(self, name: str, kwargs: dict) -> None:
        self.calls.append((name, kwargs))
        if self.error is not None:
            raise self.error

    def list_services(self, **kwargs):
        self._record("list_services", kwargs)
        return ServicePage(items=self.services, total=len(self.services))

    def get_service(self, **kwargs):
        self._record("get_service", kwargs)
        if self.service is None:
            raise ServicesNotFound("service_not_found")
        return self.service

    def create_service(self, **kwargs):
        self._record("create_service", kwargs)
        return self.service

    def update_service(self, **kwargs):
        self._record("update_service", kwargs)
        return self.service

    def archive_service(self, **kwargs):
        self._record("archive_service", kwargs)
        return self.service

    def restore_service(self, **kwargs):
        self._record("restore_service", kwargs)
        return self.service

    def list_events(self, **kwargs):
        self._record("list_events", kwargs)
        return [], 0

    def list_sources(self, **kwargs):
        self._record("list_sources", kwargs)
        return [self.source] if self.source else []

    def create_source(self, **kwargs):
        self._record("create_source", kwargs)
        return CreatedSource(source=self.source, token=self.token)

    def rotate_source(self, **kwargs):
        self._record("rotate_source", kwargs)
        return CreatedSource(source=self.source, token=self.token)

    def revoke_source(self, **kwargs):
        self._record("revoke_source", kwargs)
        return self.source

    def ingest_event(self, **kwargs):
        self._record("ingest_event", kwargs)
        if self.ingestion_error is not None:
            raise self.ingestion_error
        event = MonitoringEventRecord(
            id=uuid4(),
            organisation_id=kwargs["expected_service_id"] and uuid4() or uuid4(),
            service_id=kwargs["expected_service_id"],
            asset_id=kwargs.get("asset_id"),
            source_id=uuid4(),
            source_event_id=kwargs["source_event_id"],
            event_type=kwargs["event_type"],
            severity=kwargs["severity"],
            message=kwargs.get("message"),
            occurred_at=kwargs["occurred_at"],
            received_at=NOW,
        )
        return IngestionResult(event=event, duplicate=False)


@pytest.fixture
def client():
    yield TestClient(app, base_url=ORIGIN)
    app.dependency_overrides.clear()


def install(store, *, authenticated: bool = True):
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_services_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def unsafe_headers(**extra) -> dict[str, str]:
    headers = {"Origin": ORIGIN, "X-CSRF-Token": CSRF}
    headers.update(extra)
    return headers


def payload() -> dict:
    return {
        "identifier": "payments-api",
        "name": "Payments API",
        "category": "payments",
        "environment": "production",
        "criticality": "high",
    }


# ------------------------------------------------------------ unit logic


def test_derive_health_never_assumes_healthy() -> None:
    assert derive_health(last_severity=None, last_occurred_at=None, now=NOW) == "unknown"
    recent = NOW - timedelta(minutes=5)
    assert derive_health(last_severity="ok", last_occurred_at=recent, now=NOW) == "healthy"
    assert derive_health(last_severity="warning", last_occurred_at=recent, now=NOW) == "degraded"
    assert (
        derive_health(last_severity="critical", last_occurred_at=recent, now=NOW) == "unavailable"
    )
    stale = NOW - timedelta(minutes=31)
    assert derive_health(last_severity="ok", last_occurred_at=stale, now=NOW) == "stale"


def test_token_hash_is_sha256_and_token_is_opaque() -> None:
    token = generate_token()
    assert token.startswith("opspilot_ing_")
    digest = hash_token(token)
    assert len(digest) == 64 and token not in digest
    assert digest != hash_token(generate_token())


# ---------------------------------------------------------------- routes


def test_service_routes_require_authentication(client) -> None:
    install(FakeServicesStore(), authenticated=False)
    org = uuid4()
    assert client.get(f"/api/v1/organisations/{org}/services").status_code == 401


def test_create_service_requires_csrf_and_returns_shape(client) -> None:
    org = uuid4()
    store = FakeServicesStore()
    store.service = service_record(org)
    install(store)
    missing = client.post(f"/api/v1/organisations/{org}/services", json=payload())
    assert missing.status_code == 403
    ok = client.post(
        f"/api/v1/organisations/{org}/services", json=payload(), headers=unsafe_headers()
    )
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert body["identifier"] == "payments-api"
    assert body["health_status"] == "unknown"
    assert body["asset_ids"] == []
    assert ok.headers["cache-control"] == "no-store"


def test_create_service_duplicate_identifier_maps_to_conflict(client) -> None:
    store = FakeServicesStore()
    store.error = ServicesConflict("duplicate_identifier")
    install(store)
    response = client.post(
        f"/api/v1/organisations/{uuid4()}/services", json=payload(), headers=unsafe_headers()
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "DUPLICATE_IDENTIFIER"


def test_get_service_missing_and_forbidden(client) -> None:
    install(FakeServicesStore())
    missing = client.get(f"/api/v1/organisations/{uuid4()}/services/{uuid4()}")
    assert missing.status_code == 404
    store = FakeServicesStore()
    store.error = TenantAuthorizationError("permission_denied")
    install(store)
    denied = client.get(f"/api/v1/organisations/{uuid4()}/services/{uuid4()}")
    assert denied.status_code == 403


def test_empty_update_is_validation_error(client) -> None:
    org = uuid4()
    store = FakeServicesStore()
    store.service = service_record(org)
    install(store)
    response = client.patch(
        f"/api/v1/organisations/{org}/services/{uuid4()}",
        json={},
        headers=unsafe_headers(),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "EMPTY_UPDATE"


def test_invalid_environment_is_validation_error(client) -> None:
    install(FakeServicesStore())
    bad = payload()
    bad["environment"] = "qa"
    response = client.post(
        f"/api/v1/organisations/{uuid4()}/services", json=bad, headers=unsafe_headers()
    )
    assert response.status_code == 422


def test_source_create_returns_token_once_and_list_hides_it(client) -> None:
    org, svc = uuid4(), uuid4()
    store = FakeServicesStore()
    store.source = source_record(org, svc)
    install(store)
    created = client.post(
        f"/api/v1/organisations/{org}/services/{svc}/ingestion-sources",
        json={"label": "prometheus"},
        headers=unsafe_headers(),
    )
    assert created.status_code == 201, created.text
    assert created.json()["token"] == store.token
    listed = client.get(f"/api/v1/organisations/{org}/services/{svc}/ingestion-sources")
    assert listed.status_code == 200
    assert "token" not in listed.text
    assert store.token not in listed.text
    assert hash_token(store.token) not in listed.text


# ------------------------------------------------------------- ingestion


def ingestion_body(**overrides) -> dict:
    body = {
        "source_event_id": "evt-1",
        "event_type": "alert",
        "severity": "warning",
        "occurred_at": NOW.isoformat(),
        "message": "synthetic",
    }
    body.update(overrides)
    return body


def test_ingestion_without_token_is_unauthorized(client) -> None:
    store = FakeServicesStore()
    store.ingestion_error = IngestionAuthError("invalid_token")
    install(store, authenticated=False)
    response = client.post(f"/api/v1/services/{uuid4()}/monitoring-events", json=ingestion_body())
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "UNAUTHORIZED"


def test_ingestion_accepts_valid_token_without_session(client) -> None:
    svc = uuid4()
    store = FakeServicesStore()
    install(store, authenticated=False)
    response = client.post(
        f"/api/v1/services/{svc}/monitoring-events",
        json=ingestion_body(),
        headers={"X-OpsPilot-Ingestion-Token": "opspilot_ing_synthetic"},
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["service_id"] == str(svc)
    assert body["severity"] == "warning"
    assert body["duplicate"] is False
    # The service id from the URL is passed as the expected binding.
    assert store.calls[-1][1]["expected_service_id"] == svc


def test_ingestion_rejects_oversized_and_malformed_bodies(client) -> None:
    install(FakeServicesStore(), authenticated=False)
    svc = uuid4()
    big = client.post(
        f"/api/v1/services/{svc}/monitoring-events",
        content=b"x" * 20_000,
        headers={
            "Content-Type": "application/json",
            "X-OpsPilot-Ingestion-Token": "opspilot_ing_synthetic",
        },
    )
    assert big.status_code == 413
    malformed = client.post(
        f"/api/v1/services/{svc}/monitoring-events",
        content=b"{not-json",
        headers={
            "Content-Type": "application/json",
            "X-OpsPilot-Ingestion-Token": "opspilot_ing_synthetic",
        },
    )
    assert malformed.status_code == 422


def test_ingestion_validation_error_from_store_maps_to_422(client) -> None:
    store = FakeServicesStore()
    store.ingestion_error = ServicesValidationError("event_in_future")
    install(store, authenticated=False)
    response = client.post(
        f"/api/v1/services/{uuid4()}/monitoring-events",
        json=ingestion_body(),
        headers={"X-OpsPilot-Ingestion-Token": "opspilot_ing_synthetic"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "EVENT_IN_FUTURE"
