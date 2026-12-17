"""Customer onboarding and readiness API/domain contract tests (MVP 3.5)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.authz import TenantAuthorizationError, permissions_for_role
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_onboarding_store,
    get_optional_principal,
)
from opspilot_api.main import app
from opspilot_api.onboarding_store import (
    OnboardingFacts,
    OnboardingNotReady,
    OnboardingRecord,
    evaluate_onboarding,
)
from opspilot_api.security import derive_csrf_token

ORIGIN = "http://localhost:3000"
CSRF_SECRET = "csrf-secret-at-least-32-bytes-long"
SESSION_TOKEN = b"o" * 32
CSRF = derive_csrf_token(CSRF_SECRET, SESSION_TOKEN)
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
ACCOUNT_ID = uuid4()
ORG_ID = UUID("c0000000-0000-4000-8000-000000000001")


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


def facts(**overrides) -> OnboardingFacts:
    values = dict(
        organisation_name="Acme Ops",
        organisation_slug="acme-ops",
        organisation_status="active",
        active_members=1,
        active_admins=1,
        active_services=1,
        active_monitoring_sources=1,
        verified_email_providers=1,
        enabled_integrations=0,
        enabled_scheduled_reports=0,
        platform_email_available=False,
        unusable_email_routing_policies=0,
    )
    values.update(overrides)
    return OnboardingFacts(**values)


def record(*, role: str = "owner", **overrides) -> OnboardingRecord:
    step_facts = overrides.pop("facts", facts())
    steps = evaluate_onboarding(step_facts)
    required = [step for step in steps if step.required]
    recommended = [step for step in steps if not step.required]
    completed_at = overrides.pop("completed_at", None)
    completion_stale = overrides.pop(
        "completion_stale",
        completed_at is not None
        and sum(step.status == "complete" for step in required) < len(required),
    )
    values = dict(
        organisation_id=ORG_ID,
        organisation_name="Acme Ops",
        organisation_slug="acme-ops",
        organisation_status="active",
        role=role,
        permissions=tuple(sorted(permissions_for_role(role))),
        steps=steps,
        completed_at=completed_at,
        completed_by_member_id=uuid4() if completed_at is not None else None,
        completed_by_name="Acme Owner" if completed_at is not None else None,
        completion_stale=completion_stale,
        required_complete=sum(step.status == "complete" for step in required),
        required_total=len(required),
        recommended_complete=sum(step.status == "complete" for step in recommended),
        recommended_total=len(recommended),
        platform_email_available=step_facts.platform_email_available,
    )
    values.update(overrides)
    return OnboardingRecord(**values)


class FakeOnboardingStore:
    def __init__(self, current: OnboardingRecord | None = None) -> None:
        self.current = current or record()
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None

    def _record(self, **kwargs) -> OnboardingRecord:
        self.calls.append(("call", kwargs))
        if self.error is not None:
            raise self.error
        return self.current

    def get_onboarding(self, **kwargs):
        self.calls.append(("get_onboarding", kwargs))
        if self.error is not None:
            raise self.error
        return self.current

    def complete_onboarding(self, **kwargs):
        self.calls.append(("complete_onboarding", kwargs))
        if self.error is not None:
            raise self.error
        return self.current

    def reopen_onboarding(self, **kwargs):
        self.calls.append(("reopen_onboarding", kwargs))
        if self.error is not None:
            raise self.error
        return self.current


@pytest.fixture
def client():
    yield TestClient(app, base_url=ORIGIN)
    app.dependency_overrides.clear()


def install(store, *, settings: Settings | None = None, authenticated: bool = True):
    app.dependency_overrides[get_settings] = lambda: settings or make_settings()
    app.dependency_overrides[get_onboarding_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def unsafe_headers() -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": CSRF}


def test_onboarding_permission_matrix_uses_existing_manage_permission() -> None:
    assert "organisation.read" in permissions_for_role("owner")
    for role in ("owner", "admin", "member", "viewer"):
        assert "organisation.read" in permissions_for_role(role)
    assert "organisation.manage" in permissions_for_role("owner")
    for role in ("admin", "member", "viewer", "unknown"):
        assert "organisation.manage" not in permissions_for_role(role)


def test_evaluate_requires_profile_team_service_monitoring_and_email() -> None:
    steps = {step.key: step for step in evaluate_onboarding(facts())}
    assert all(step.required for key, step in steps.items() if key not in {
        "integrations",
        "scheduled_reports",
    })
    assert steps["organisation"].status == "complete"
    assert steps["team"].status == "complete"
    assert steps["service"].status == "complete"
    assert steps["monitoring"].status == "complete"
    assert steps["email"].status == "complete"
    assert steps["integrations"].required is False
    assert steps["scheduled_reports"].required is False


def test_evaluate_team_requires_one_active_member_and_admin() -> None:
    assert evaluate_onboarding(facts(active_members=1, active_admins=1))[1].status == "complete"
    assert evaluate_onboarding(facts(active_members=1, active_admins=0))[1].status == "blocked"
    pending = evaluate_onboarding(facts(active_members=0, active_admins=1))[1]
    assert pending.status == "pending"


def test_evaluate_monitoring_blocked_without_active_service() -> None:
    steps = {step.key: step for step in evaluate_onboarding(facts(active_services=0))}
    assert steps["service"].status == "pending"
    assert steps["monitoring"].status == "blocked"
    assert "active service" in (steps["monitoring"].blocked_reason or "")


def test_evaluate_email_honours_routing_and_platform_readiness() -> None:
    failed_policy = {step.key: step for step in evaluate_onboarding(
        facts(
            platform_email_available=True,
            verified_email_providers=1,
            unusable_email_routing_policies=1,
        )
    )}["email"]
    assert failed_policy.status == "pending"
    assert "routing policy" in (failed_policy.detail or "")

    platform = {step.key: step for step in evaluate_onboarding(
        facts(
            platform_email_available=True,
            verified_email_providers=0,
        )
    )}["email"]
    assert platform.status == "complete"
    assert "Platform" in (platform.detail or "")

    disabled_provider = {step.key: step for step in evaluate_onboarding(
        facts(platform_email_available=False, verified_email_providers=0)
    )}["email"]
    assert disabled_provider.status == "pending"


def test_get_onboarding_requires_auth_and_returns_steps(client) -> None:
    store = FakeOnboardingStore()
    install(store, authenticated=False)
    response = client.get(f"/api/v1/organisations/{ORG_ID}/onboarding")
    assert response.status_code == 401
    assert store.calls == []

    install(store)
    response = client.get(f"/api/v1/organisations/{ORG_ID}/onboarding")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["organisation_id"] == str(ORG_ID)
    assert body["state"] == "ready"
    assert body["required_complete"] == body["required_total"] == 5
    assert body["recommended_total"] == 2
    by_key = {step["key"]: step for step in body["steps"]}
    assert by_key["service"]["action_path"] == (
        f"/organisations/{ORG_ID}/services"
    )
    assert by_key["service"]["can_action"] is True
    assert store.calls[0][0] == "get_onboarding"
    assert store.calls[0][1]["account_id"] == ACCOUNT_ID
    assert store.calls[0][1]["organisation_id"] == ORG_ID
    assert store.calls[0][1]["platform_email_available"] is False


def test_member_step_actions_hidden_without_navigation_permission(client) -> None:
    store = FakeOnboardingStore(record(role="member"))
    install(store)
    response = client.get(f"/api/v1/organisations/{ORG_ID}/onboarding")
    assert response.status_code == 200
    by_key = {step["key"]: step for step in response.json()["steps"]}
    for key in ("organisation", "team", "email", "scheduled_reports"):
        assert by_key[key]["can_action"] is False
        assert by_key[key]["action_label"] is None
        assert by_key[key]["action_path"] is None
    for key in ("service", "monitoring", "integrations"):
        assert by_key[key]["can_action"] is True
        assert by_key[key]["action_label"]
        assert by_key[key]["action_path"]


def test_complete_and_reopen_require_csrf_origin_and_permission(client) -> None:
    store = FakeOnboardingStore()
    install(store)
    for path in ("complete", "reopen"):
        response = client.post(f"/api/v1/organisations/{ORG_ID}/onboarding/{path}")
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "CSRF_REJECTED"
        response = client.post(
            f"/api/v1/organisations/{ORG_ID}/onboarding/{path}",
            headers={"Origin": ORIGIN},
        )
        assert response.status_code == 403
    assert store.calls == []

    response = client.post(
        f"/api/v1/organisations/{ORG_ID}/onboarding/complete",
        headers=unsafe_headers(),
    )
    assert response.status_code == 200
    assert store.calls[-1][0] == "complete_onboarding"
    response = client.post(
        f"/api/v1/organisations/{ORG_ID}/onboarding/reopen",
        headers=unsafe_headers(),
    )
    assert response.status_code == 200
    assert store.calls[-1][0] == "reopen_onboarding"


def test_onboarding_not_ready_maps_to_409(client) -> None:
    store = FakeOnboardingStore()
    store.error = OnboardingNotReady("required_steps_incomplete")
    install(store)
    response = client.post(
        f"/api/v1/organisations/{ORG_ID}/onboarding/complete",
        headers=unsafe_headers(),
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "ONBOARDING_NOT_READY"
    assert response.headers["cache-control"] == "no-store"


def test_onboarding_authorization_error_maps_to_403(client) -> None:
    store = FakeOnboardingStore()
    store.error = TenantAuthorizationError("permission_denied")
    install(store)
    response = client.get(f"/api/v1/organisations/{ORG_ID}/onboarding")
    assert response.status_code == 403


def test_completed_stale_state_is_needs_attention(client) -> None:
    store = FakeOnboardingStore(
        record(
            facts=facts(active_services=0),
            completed_at=NOW,
        )
    )
    install(store)
    response = client.get(f"/api/v1/organisations/{ORG_ID}/onboarding")
    assert response.status_code == 200
    body = response.json()
    assert body["completion_stale"] is True
    assert body["state"] == "needs_attention"
    assert body["completed_by_name"] == "Acme Owner"


def test_platform_email_setting_is_passed_to_store(client) -> None:
    store = FakeOnboardingStore()
    settings = make_settings(
        email_platform_provider="smtp",
        email_platform_sender_address="ops@example.invalid",
        smtp_host="smtp.example.invalid",
    )
    install(store, settings=settings)
    response = client.get(f"/api/v1/organisations/{ORG_ID}/onboarding")
    assert response.status_code == 200
    assert store.calls[0][1]["platform_email_available"] is True
