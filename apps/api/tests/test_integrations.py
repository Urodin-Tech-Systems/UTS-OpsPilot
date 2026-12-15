"""Integrations & Automation unit/contract tests (MVP 2D)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_integrations_store,
    get_optional_principal,
)
from opspilot_api.integrations_store import (
    CreatedIntegration,
    IngestResult,
    IntegrationRecord,
    IntegrationsConfigError,
    IntegrationsStore,
    IntegrationsValidationError,
    _decrypt_secret,
    _encrypt_secret,
    generate_integration_token,
    sign_outbound,
    validate_outbound_url,
    verify_inbound_signature,
)
from opspilot_api.main import app
from opspilot_api.security import derive_csrf_token

ORIGIN = "http://localhost:3000"
CSRF_SECRET = "csrf-secret-at-least-32-bytes-long"
SESSION_TOKEN = b"s" * 32
CSRF = derive_csrf_token(CSRF_SECRET, SESSION_TOKEN)
NOW = datetime.now(UTC)


def make_settings() -> Settings:
    return Settings(
        app_env="development",
        session_csrf_secret=CSRF_SECRET,
        public_web_origin=ORIGIN,
        session_cookie_secure=False,
        _env_file=None,
    )


def principal() -> SessionPrincipal:
    return SessionPrincipal(
        account_id=uuid4(),
        session_id=uuid4(),
        idle_expires_at=NOW + timedelta(minutes=30),
        absolute_expires_at=NOW + timedelta(hours=12),
        session_token=SESSION_TOKEN,
        csrf_token=CSRF,
    )


def integration_record(organisation_id, **overrides) -> IntegrationRecord:
    values = {
        "id": uuid4(),
        "organisation_id": organisation_id,
        "name": "Pager hook",
        "description": "Synthetic outbound",
        "type": "outbound_webhook",
        "status": "enabled",
        "config": {"url": "https://hooks.example.com/x", "events": ["incident.created"]},
        "secret_hint": None,
        "has_secret": True,
        "last_success_at": None,
        "last_failure_at": None,
        "last_error_code": None,
        "created_by_member_id": uuid4(),
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return IntegrationRecord(**values)


class FakeIntegrationsStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.ingest_error: Exception | None = None
        self.ingest_status = "processed"

    def create_integration(self, **kwargs):
        self.calls.append(("create_integration", kwargs))
        record = integration_record(
            kwargs["organisation_id"], type=kwargs["type"], name=kwargs["name"]
        )
        return CreatedIntegration(record=record, secret="one-time-secret-value")

    def get_integration(self, **kwargs):
        self.calls.append(("get_integration", kwargs))
        return integration_record(kwargs["organisation_id"])

    def list_integrations(self, **kwargs):
        self.calls.append(("list_integrations", kwargs))
        return [integration_record(kwargs["organisation_id"])], 1

    def ingest_inbound(self, **kwargs):
        self.calls.append(("ingest_inbound", kwargs))
        if self.ingest_error is not None:
            raise self.ingest_error
        return IngestResult(
            delivery_id=uuid4(),
            status=self.ingest_status,
            incident_id=uuid4() if self.ingest_status == "processed" else None,
            monitoring_event_id=uuid4(),
        )


@pytest.fixture
def client():
    yield TestClient(app, base_url=ORIGIN)
    app.dependency_overrides.clear()


def install(store, *, authenticated: bool = True):
    app.dependency_overrides[get_settings] = make_settings
    app.dependency_overrides[get_integrations_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def unsafe_headers() -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": CSRF}


# ------------------------------------------------------------- SSRF guard
def test_validate_url_rejects_http_by_default() -> None:
    with pytest.raises(IntegrationsValidationError):
        validate_outbound_url("http://93.184.216.34/hook")


def test_validate_url_allows_http_only_when_insecure_allowed() -> None:
    url = validate_outbound_url("http://93.184.216.34/hook", allow_insecure=True)
    assert url == "http://93.184.216.34/hook"


def test_validate_url_rejects_private_and_loopback_literals() -> None:
    for host in (
        "127.0.0.1",
        "10.0.0.5",
        "192.168.1.1",
        "172.16.0.1",
        "169.254.1.1",
        "::1",
        "0.0.0.0",
    ):
        with pytest.raises(IntegrationsValidationError):
            validate_outbound_url(f"https://{host}/hook")


def test_validate_url_rejects_mixed_dns_results() -> None:
    def resolver(host, port):
        return ["93.184.216.34", "10.0.0.1"]

    with pytest.raises(IntegrationsValidationError):
        validate_outbound_url("https://hooks.example.com/x", resolver=resolver)


def test_validate_url_accepts_public_dns() -> None:
    url = validate_outbound_url(
        "https://hooks.example.com/x?y=1", resolver=lambda host, port: ["93.184.216.34"]
    )
    assert url == "https://hooks.example.com/x?y=1"


def test_validate_url_rejects_userinfo_fragment_and_missing_host() -> None:
    resolver = lambda host, port: ["93.184.216.34"]  # noqa: E731
    for bad in (
        "https://user:pass@hooks.example.com/x",
        "https://hooks.example.com/x#frag",
        "https:///hook",
        "ftp://hooks.example.com/x",
    ):
        with pytest.raises(IntegrationsValidationError):
            validate_outbound_url(bad, resolver=resolver)


def test_validate_url_rejects_unresolvable() -> None:
    def resolver(host, port):
        raise OSError("nxdomain")

    with pytest.raises(IntegrationsValidationError):
        validate_outbound_url("https://hooks.example.com/x", resolver=resolver)


# ------------------------------------------------------------- signatures
def test_inbound_signature_round_trip_and_tamper() -> None:
    token = generate_integration_token()
    body = b'{"event_type":"monitoring.event"}'
    ts = str(int(NOW.timestamp()))
    signature = sign_outbound(token, ts, body)
    assert verify_inbound_signature(token, ts, signature, body, now=NOW)
    assert not verify_inbound_signature(token, ts, signature, b"{}", now=NOW)
    assert not verify_inbound_signature("wrong-token", ts, signature, body, now=NOW)
    assert verify_inbound_signature(token, None, None, body, now=NOW)


def test_inbound_signature_rejects_stale_timestamp() -> None:
    token = "opspilot_int_x"
    body = b"{}"
    old = NOW - timedelta(minutes=30)
    ts = str(int(old.timestamp()))
    signature = sign_outbound(token, ts, body)
    assert not verify_inbound_signature(token, ts, signature, body, now=NOW)


def test_signing_secret_encryption_round_trip(monkeypatch) -> None:
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("OPSPILOT_INTEGRATION_KEY", key)
    encrypted = _encrypt_secret("signing-secret")
    assert "signing-secret" not in encrypted
    assert _decrypt_secret(encrypted) == "signing-secret"


def test_signing_secret_requires_key(monkeypatch) -> None:
    monkeypatch.delenv("OPSPILOT_INTEGRATION_KEY", raising=False)
    with pytest.raises(IntegrationsConfigError):
        _encrypt_secret("x")


def test_token_generation_prefix_and_uniqueness() -> None:
    first, second = generate_integration_token(), generate_integration_token()
    assert first.startswith("opspilot_int_")
    assert first != second


# ------------------------------------------------------------- API contract
def test_integration_routes_require_authentication(client) -> None:
    install(FakeIntegrationsStore(), authenticated=False)
    response = client.get(f"/api/v1/organisations/{uuid4()}/integrations")
    assert response.status_code == 401


def test_create_integration_returns_secret_once(client) -> None:
    store = FakeIntegrationsStore()
    install(store)
    org = uuid4()
    response = client.post(
        f"/api/v1/organisations/{org}/integrations",
        json={
            "name": "Pager hook",
            "type": "outbound_webhook",
            "config": {"url": "https://hooks.example.com/x", "events": ["incident.created"]},
        },
        headers=unsafe_headers(),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["secret"] == "one-time-secret-value"
    assert "signing_secret_enc" not in body
    assert "secret_hash" not in body


def test_get_integration_never_returns_secret(client) -> None:
    install(FakeIntegrationsStore())
    response = client.get(f"/api/v1/organisations/{uuid4()}/integrations/{uuid4()}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "secret" not in body
    assert body["has_secret"] is True


def test_create_integration_requires_csrf(client) -> None:
    install(FakeIntegrationsStore())
    response = client.post(
        f"/api/v1/organisations/{uuid4()}/integrations",
        json={"name": "x", "type": "inbound_webhook"},
    )
    assert response.status_code == 403


def test_inbound_rejects_oversized_body(client) -> None:
    install(FakeIntegrationsStore())
    response = client.post(
        "/api/v1/integrations/inbound",
        content=b"x" * 40_000,
        headers={
            "Content-Type": "application/json",
            "x-opspilot-integration-token": "opspilot_int_x",
        },
    )
    assert response.status_code == 413


def test_inbound_rejects_non_json(client) -> None:
    install(FakeIntegrationsStore())
    response = client.post(
        "/api/v1/integrations/inbound",
        content=b"hello",
        headers={"Content-Type": "text/plain", "x-opspilot-integration-token": "opspilot_int_x"},
    )
    assert response.status_code == 422


def test_inbound_bad_token_is_generic_401(client) -> None:
    from opspilot_api.integrations_store import IntegrationAuthError

    store = FakeIntegrationsStore()
    store.ingest_error = IntegrationAuthError("invalid_token")
    install(store)
    response = client.post(
        "/api/v1/integrations/inbound",
        json={"event_type": "monitoring.event"},
        headers={"x-opspilot-integration-token": "opspilot_int_bad"},
    )
    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "UNAUTHORIZED"}}


def test_inbound_processed_202_and_duplicate_200(client) -> None:
    store = FakeIntegrationsStore()
    install(store)
    headers = {"x-opspilot-integration-token": "opspilot_int_good"}
    response = client.post(
        "/api/v1/integrations/inbound", json={"event_type": "monitoring.event"}, headers=headers
    )
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "processed"
    store.ingest_status = "duplicate"
    response = client.post(
        "/api/v1/integrations/inbound", json={"event_type": "monitoring.event"}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["status"] == "duplicate"
    assert response.json()["incident_id"] is None


def test_inbound_store_receives_raw_body_and_headers(client) -> None:
    store = FakeIntegrationsStore()
    install(store)
    client.post(
        "/api/v1/integrations/inbound",
        content=b'{"a":1}',
        headers={
            "Content-Type": "application/json",
            "x-opspilot-integration-token": "opspilot_int_t",
            "x-opspilot-signature": "sha256=abc",
            "x-opspilot-timestamp": "123",
        },
    )
    kwargs = store.calls[-1][1]
    assert kwargs["raw_body"] == b'{"a":1}'
    assert kwargs["signature"] == "sha256=abc"
    assert kwargs["timestamp"] == "123"
    assert kwargs["payload"] == {"a": 1}


def test_store_default_transport_is_replaceable() -> None:
    store = IntegrationsStore()
    seen: dict = {}

    def fake_post(url, body, headers):
        seen["url"] = url
        seen["signature"] = headers.get("X-OpsPilot-Signature")
        return 204

    store.http_post = fake_post
    assert store.http_post("https://example.com", b"{}", {}) == 204
    assert seen["url"].startswith("https://")
