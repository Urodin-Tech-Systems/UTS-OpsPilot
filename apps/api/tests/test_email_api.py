"""Email API contract tests with a fake store (no database/network)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.authz import permissions_for_role
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_email_store,
    get_optional_principal,
)
from opspilot_api.email.provider import DeliveryResult, VerificationResult
from opspilot_api.email.store import (
    BrandingRecord,
    EmailConflict,
    EmailNotFound,
    EmailOutboxRecord,
    EmailProviderRecord,
    EmailValidationError,
    OperationsOverview,
    RoutingPolicyRecord,
    WorkerHeartbeatRecord,
)
from opspilot_api.main import app
from opspilot_api.security import derive_csrf_token

ORIGIN = "http://localhost:3000"
CSRF_SECRET = "csrf-secret-at-least-32-bytes-long"
SESSION_TOKEN = b"e" * 32
CSRF = derive_csrf_token(CSRF_SECRET, SESSION_TOKEN)
NOW = datetime.now(UTC)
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


def provider_record(organisation_id, **overrides) -> EmailProviderRecord:
    values = dict(
        id=uuid4(),
        organisation_id=organisation_id,
        name="Primary SMTP",
        type="smtp",
        status="verified",
        priority=100,
        config={"host": "mail.example.com", "port": 587},
        credentials_hint="username:ops",
        has_credentials=True,
        sender_name="Acme Ops",
        sender_address="ops@example.com",
        reply_to_address=None,
        verified_at=NOW,
        verification_error=None,
        last_used_at=None,
        created_by_member_id=uuid4(),
        created_at=NOW,
        updated_at=NOW,
    )
    values.update(overrides)
    return EmailProviderRecord(**values)


def outbox_record(organisation_id, **overrides) -> EmailOutboxRecord:
    values = dict(
        id=uuid4(),
        organisation_id=organisation_id,
        notification_id=None,
        category="invitation",
        recipient_email="alex@example.com",
        recipient_name="Alex",
        subject="You're invited",
        provider_id=None,
        provider_type="platform",
        sender_name="Acme Ops",
        sender_address="ops@example.com",
        reply_to_address=None,
        status="pending",
        attempts=0,
        max_attempts=5,
        next_attempt_at=NOW,
        last_error=None,
        last_response_status=None,
        sent_at=None,
        created_at=NOW,
        updated_at=NOW,
        dedupe_key=None,
        template_id=None,
        template_version=None,
        routing_policy_id=None,
        provider_message_id=None,
        last_attempt_at=None,
        fallback_used=False,
        fallback_reason=None,
        lease_expires_at=None,
    )
    values.update(overrides)
    return EmailOutboxRecord(**values)


class FakeEmailStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None

    def _maybe_raise(self) -> None:
        if self.error is not None:
            raise self.error

    def list_providers(self, **kwargs):
        self.calls.append(("list_providers", kwargs))
        self._maybe_raise()
        return [provider_record(kwargs["organisation_id"])]

    def create_provider(self, **kwargs):
        self.calls.append(("create_provider", kwargs))
        self._maybe_raise()
        return provider_record(
            kwargs["organisation_id"],
            name=kwargs["name"],
            type=kwargs["type"],
            status="configured",
            sender_address=kwargs["sender_address"],
            priority=kwargs.get("priority", 100),
        )

    def verify_provider(self, **kwargs):
        self.calls.append(("verify_provider", kwargs))
        self._maybe_raise()
        return provider_record(kwargs["organisation_id"]), VerificationResult(ok=True)

    def enable_provider(self, **kwargs):
        self.calls.append(("enable_provider", kwargs))
        self._maybe_raise()
        return provider_record(kwargs["organisation_id"])

    def test_send_provider(self, **kwargs):
        self.calls.append(("test_send_provider", kwargs))
        self._maybe_raise()
        return provider_record(kwargs["organisation_id"]), DeliveryResult(
            delivered=True, response_status=202
        )

    def operations_overview(self, **kwargs):
        self.calls.append(("operations_overview", kwargs))
        self._maybe_raise()
        return OperationsOverview(
            server_time=NOW,
            outbox_counts={"pending": 2, "delivered": 3},
            outbox_due=1,
            outbox_oldest_pending_at=NOW,
            delivered_24h=3,
            failed_24h=0,
            worker_jobs_counts={"pending": 1},
            worker_jobs_by_type={"generate_report": 1},
            scheduled_enabled=1,
            scheduled_due=0,
            scheduled_by_last_status={"success": 1},
            provider_counts={"verified": 1},
            workers=[
                WorkerHeartbeatRecord(
                    worker_id="worker-1",
                    status="running",
                    started_at=NOW,
                    last_poll_at=NOW,
                    last_success_at=NOW,
                    polls=4,
                    claimed=2,
                    delivered=2,
                    failed=0,
                    dead=0,
                    lost_lease=0,
                    released=0,
                    tenant_failures=0,
                    discovery_failures=0,
                    last_error_type=None,
                )
            ],
        )

    def list_routing_policies(self, **kwargs):
        self.calls.append(("list_routing_policies", kwargs))
        return []

    def upsert_routing_policy(self, **kwargs):
        self.calls.append(("upsert_routing_policy", kwargs))
        return RoutingPolicyRecord(
            id=uuid4(),
            organisation_id=kwargs["organisation_id"],
            category=kwargs["category"],
            primary_provider_id=kwargs["primary_provider_id"],
            fallback_provider_id=kwargs["fallback_provider_id"],
            fallback_policy=kwargs["fallback_policy"],
            enabled=kwargs["enabled"],
            updated_by_member_id=uuid4(),
            updated_at=NOW,
        )

    def list_templates(self, **kwargs):
        self.calls.append(("list_templates", kwargs))
        return []

    def get_branding(self, **kwargs):
        self.calls.append(("get_branding", kwargs))
        return BrandingRecord(
            organisation_id=kwargs["organisation_id"],
            brand_name=None,
            primary_color="#1f4e79",
            logo_url=None,
            support_email=None,
            updated_at=NOW,
        )

    def enqueue_email(self, **kwargs):
        self.calls.append(("enqueue_email", kwargs))
        self._maybe_raise()
        return outbox_record(kwargs["organisation_id"]), True

    def list_outbox(self, **kwargs):
        self.calls.append(("list_outbox", kwargs))
        return [outbox_record(kwargs["organisation_id"])], 1

    def get_outbox(self, **kwargs):
        self.calls.append(("get_outbox", kwargs))
        return outbox_record(kwargs["organisation_id"]), []

    def retry_outbox(self, **kwargs):
        self.calls.append(("retry_outbox", kwargs))
        self._maybe_raise()
        return outbox_record(kwargs["organisation_id"], status="pending")

    def process_due(self, **kwargs):
        self.calls.append(("process_due", kwargs))
        self._maybe_raise()
        return {"attempted": 1, "delivered": 1, "failed": 0, "dead": 0}


@pytest.fixture
def client():
    yield TestClient(app, base_url=ORIGIN)
    app.dependency_overrides.clear()


def install(store, *, settings: Settings | None = None, authenticated: bool = True):
    app.dependency_overrides[get_settings] = lambda: settings or make_settings()
    app.dependency_overrides[get_email_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def unsafe_headers() -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": CSRF}


def test_email_permissions_are_admin_only() -> None:
    for role in ("owner", "admin"):
        assert "email.read" in permissions_for_role(role)
        assert "email.manage" in permissions_for_role(role)
    for role in ("member", "viewer", "unknown"):
        assert "email.read" not in permissions_for_role(role)
        assert "email.manage" not in permissions_for_role(role)


def test_list_providers_never_returns_credentials(client) -> None:
    store = FakeEmailStore()
    install(store)
    org = uuid4()
    response = client.get(f"/api/v1/organisations/{org}/email/providers")
    assert response.status_code == 200
    body = response.json()
    assert body[0]["credentials_hint"] == "username:ops"
    assert body[0]["health"] == "healthy"
    assert body[0]["priority"] == 100
    assert "credentials" not in body[0]
    assert "credentials_enc" not in body[0]
    assert response.headers["cache-control"] == "no-store"


def test_provider_priority_enable_and_test_send(client) -> None:
    store = FakeEmailStore()
    install(store)
    org = uuid4()
    provider_id = uuid4()
    payload = {
        "name": "SMTP",
        "type": "smtp",
        "config": {},
        "credentials": {},
        "sender_address": "ops@example.com",
        "priority": 10,
    }
    created = client.post(
        f"/api/v1/organisations/{org}/email/providers",
        json=payload,
        headers=unsafe_headers(),
    )
    assert created.status_code == 201
    assert store.calls[-1][1]["priority"] == 10

    enabled = client.post(
        f"/api/v1/organisations/{org}/email/providers/{provider_id}/enable",
        headers=unsafe_headers(),
    )
    assert enabled.status_code == 200
    assert store.calls[-1][0] == "enable_provider"

    tested = client.post(
        f"/api/v1/organisations/{org}/email/providers/{provider_id}/test-send",
        json={"recipient_email": "ops@example.com"},
        headers=unsafe_headers(),
    )
    assert tested.status_code == 200
    assert tested.json()["delivered"] is True
    assert tested.json()["provider"]["health"] == "healthy"
    assert store.calls[-1][1]["recipient_email"] == "ops@example.com"


def test_outbox_filters_and_operations_overview(client) -> None:
    store = FakeEmailStore()
    install(store)
    org = uuid4()
    provider_id = uuid4()
    listed = client.get(
        f"/api/v1/organisations/{org}/email/outbox",
        params={
            "provider_id": str(provider_id),
            "recipient": "alex",
            "from": NOW.isoformat(),
            "to": NOW.isoformat(),
        },
    )
    assert listed.status_code == 200
    forwarded = store.calls[-1][1]
    assert forwarded["provider_id"] == provider_id
    assert forwarded["recipient"] == "alex"
    assert forwarded["created_from"] is not None
    assert forwarded["created_to"] is not None

    overview = client.get(f"/api/v1/organisations/{org}/email/operations")
    assert overview.status_code == 200
    body = overview.json()
    assert body["outbox_due"] == 1
    assert body["workers"][0]["worker_id"] == "worker-1"
    assert overview.headers["cache-control"] == "no-store"


def test_create_provider_requires_csrf_and_auth(client) -> None:
    store = FakeEmailStore()
    install(store, authenticated=False)
    org = uuid4()
    payload = {
        "name": "SMTP",
        "type": "smtp",
        "config": {"host": "mail.example.com", "port": 587},
        "credentials": {"username": "ops", "password": "secret"},
        "sender_address": "ops@example.com",
    }
    assert client.post(
        f"/api/v1/organisations/{org}/email/providers", json=payload
    ).status_code == 401

    install(store)
    assert client.post(
        f"/api/v1/organisations/{org}/email/providers", json=payload
    ).status_code == 403
    created = client.post(
        f"/api/v1/organisations/{org}/email/providers",
        json=payload,
        headers=unsafe_headers(),
    )
    assert created.status_code == 201
    assert created.json()["credentials_hint"] == "username:ops"
    assert "secret" not in created.text
    assert store.calls[-1][0] == "create_provider"


def test_store_errors_map_to_contract_status_codes(client) -> None:
    store = FakeEmailStore()
    install(store)
    org = uuid4()
    payload = {
        "name": "SMTP",
        "type": "smtp",
        "config": {},
        "credentials": {},
        "sender_address": "ops@example.com",
    }
    for error, expected in (
        (EmailValidationError("invalid_sender_address"), 422),
        (EmailConflict("no_provider_available"), 409),
        (EmailNotFound("provider_not_found"), 404),
    ):
        store.error = error
        response = client.post(
            f"/api/v1/organisations/{org}/email/providers",
            json=payload,
            headers=unsafe_headers(),
        )
        assert response.status_code == expected
        assert response.headers["cache-control"] == "no-store"


def test_enqueue_and_outbox_endpoints(client) -> None:
    store = FakeEmailStore()
    install(store)
    org = uuid4()
    response = client.post(
        f"/api/v1/organisations/{org}/email/messages",
        json={
            "category": "invitation",
            "recipient_email": "alex@example.com",
            "dedupe_key": "invitation:1",
        },
        headers=unsafe_headers(),
    )
    assert response.status_code == 201
    assert response.json()["created"] is True
    listed = client.get(f"/api/v1/organisations/{org}/email/outbox?status=pending")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    outbox_id = listed.json()["items"][0]["id"]
    detail = client.get(f"/api/v1/organisations/{org}/email/outbox/{outbox_id}")
    assert detail.status_code == 200
    assert detail.json()["attempts_detail"] == []
    processed = client.post(
        f"/api/v1/organisations/{org}/email/process-due",
        headers=unsafe_headers(),
    )
    assert processed.status_code == 200
    assert processed.json()["delivered"] == 1


def test_platform_endpoints_fail_closed_and_never_leak_secrets(client) -> None:
    store = FakeEmailStore()
    install(store)
    denied = client.get("/api/v1/email/platform")
    assert denied.status_code == 403

    settings = make_settings(
        platform_admin_account_ids=str(ACCOUNT_ID),
        email_platform_provider="sendgrid",
        email_platform_sender_address="platform@example.com",
        email_platform_sendgrid_api_key="SG.super-secret-value",
    )
    install(store, settings=settings)
    status = client.get("/api/v1/email/platform")
    assert status.status_code == 200
    body = status.json()
    assert body["configured"] is True
    assert body["available"] is True
    assert body["provider_type"] == "sendgrid"
    assert body["sender_address"] == "platform@example.com"
    assert "super-secret" not in status.text


def test_platform_unconfigured_verify_reports_not_configured(client) -> None:
    store = FakeEmailStore()
    settings = make_settings(platform_admin_account_ids=str(ACCOUNT_ID))
    install(store, settings=settings)
    response = client.post(
        "/api/v1/email/platform/verify", headers=unsafe_headers()
    )
    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert response.json()["error_code"] == "platform_provider_not_configured"


def test_platform_admin_list_parsing_ignores_invalid_entries() -> None:
    settings = make_settings(
        platform_admin_account_ids=f" {ACCOUNT_ID}, not-a-uuid ,{uuid4()} "
    )
    parsed = settings.platform_admin_account_set
    assert str(ACCOUNT_ID) in parsed
    assert "not-a-uuid" not in parsed
    assert len(parsed) == 2
    assert make_settings().platform_admin_account_set == frozenset()
