"""Opt-in MVP 3.5 onboarding integration tests against real PostgreSQL.

Exercises migration 0023 through ``opspilot_app``: computed readiness, persisted
completion/reopen, audit rows, owner-only mutation, stale completion, and email
routing readability. Seeding uses the admin connection.
"""

from __future__ import annotations

import os
import uuid

import pytest
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.onboarding_store import OnboardingNotReady, OnboardingStore
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

RUN_INTEGRATION = os.getenv("RUN_MVP35_DATABASE_INTEGRATION") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_DATABASE_URL = os.getenv("INVENTORY_ADMIN_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="set RUN_MVP35_DATABASE_INTEGRATION=1 to run MVP 3.5 database tests",
)


@pytest.fixture(scope="module")
def engines():
    if not DATABASE_URL or not ADMIN_DATABASE_URL:
        pytest.fail("DATABASE_URL and INVENTORY_ADMIN_DATABASE_URL must be set")
    app_engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    admin = create_engine(ADMIN_DATABASE_URL, pool_pre_ping=True)
    try:
        yield app_engine, admin
    finally:
        app_engine.dispose()
        admin.dispose()


def make_store(app_engine) -> OnboardingStore:
    return OnboardingStore(sessionmaker(bind=app_engine, expire_on_commit=False))


def seed_org(admin, *, role="owner"):
    org = uuid.uuid4()
    account = uuid.uuid4()
    member = uuid.uuid4()
    suffix = uuid.uuid4().hex
    with admin.begin() as c:
        c.execute(
            text(
                "INSERT INTO organisations (id, slug, name, status) "
                "VALUES (:id,:slug,:name,'active')"
            ),
            {"id": org, "slug": f"m35-{suffix}", "name": f"M35 Org {suffix}"},
        )
        c.execute(
            text("INSERT INTO auth.accounts (id, status) VALUES (:id,'active')"),
            {"id": account},
        )
        c.execute(
            text(
                "INSERT INTO organisation_members "
                "  (id, organisation_id, identity_subject, email, display_name, "
                "   role, status, account_id) "
                "VALUES (:mid,:org,:sub,:email,:name,:role,'active',:account)"
            ),
            {
                "mid": member,
                "org": org,
                "sub": f"m35-{role}-{suffix}",
                "email": f"{role}-{suffix}@example.invalid",
                "name": f"M35 {role}",
                "role": role,
                "account": account,
            },
        )
    return org, account, member


def seed_service_and_monitoring(admin, org):
    service = uuid.uuid4()
    with admin.begin() as c:
        c.execute(
            text(
                "INSERT INTO services "
                "  (id, organisation_id, identifier, name, category, environment, criticality) "
                "VALUES (:id,:org,:identifier,:name,'backend','production','high')"
            ),
            {
                "id": service,
                "org": org,
                "identifier": f"svc-{uuid.uuid4().hex[:16]}",
                "name": "M35 Service",
            },
        )
        c.execute(
            text(
                "INSERT INTO monitoring_sources "
                "  (organisation_id, service_id, label, token_hash) "
                "VALUES (:org,:sid,'M35 source',:hash)"
            ),
            {"org": org, "sid": service, "hash": uuid.uuid4().hex + uuid.uuid4().hex},
        )
    return service


def seed_provider(admin, org, member, *, status="configured", name="M35 SMTP"):
    provider = uuid.uuid4()
    verified_at = "now()" if status == "verified" else "NULL"
    with admin.begin() as c:
        c.execute(
            text(
                "INSERT INTO email_providers "
                "  (id, organisation_id, name, type, status, sender_address, "
                "   verified_at, created_by_member_id) "
                "VALUES (:id,:org,:name,'smtp',:status,"
                "        'ops@example.invalid', " + verified_at + ", :member)"
            ),
            {
                "id": provider,
                "org": org,
                "member": member,
                "name": name,
                "status": status,
            },
        )
    return provider


def seed_verified_provider(admin, org, member):
    return seed_provider(admin, org, member, status="verified")


def test_completion_requires_ready_state_and_is_idempotent_with_audit(engines):
    app_engine, admin = engines
    org, account, member = seed_org(admin)
    store = make_store(app_engine)

    initial = store.get_onboarding(account_id=account, organisation_id=org)
    assert initial.ready is False
    assert initial.steps[2].key == "service"
    assert initial.steps[2].status == "pending"
    with pytest.raises(OnboardingNotReady):
        store.complete_onboarding(account_id=account, organisation_id=org)
    assert store.get_onboarding(account_id=account, organisation_id=org).completed_at is None

    service = seed_service_and_monitoring(admin, org)
    provider = seed_verified_provider(admin, org, member)
    ready = store.get_onboarding(account_id=account, organisation_id=org)
    assert ready.ready is True
    assert ready.required_complete == ready.required_total == 5

    completed = store.complete_onboarding(account_id=account, organisation_id=org)
    assert completed.completed_at is not None
    assert completed.completed_by_member_id == member
    assert completed.completed_by_name == "M35 owner"
    assert completed.completion_stale is False

    again = store.complete_onboarding(account_id=account, organisation_id=org)
    assert again.completed_at is not None
    with admin.connect() as c:
        audits = c.execute(
            text(
                "SELECT action, actor_member_id, entity_id FROM audit_events "
                " WHERE organisation_id = :org AND action LIKE 'onboarding.%'"
            ),
            {"org": org},
        ).all()
        rows = c.execute(
            text(
                "SELECT completed_at, completed_by_member_id FROM organisation_onboarding "
                " WHERE organisation_id = :org"
            ),
            {"org": org},
        ).all()
    assert [row.action for row in audits] == ["onboarding.completed"]
    assert audits[0].actor_member_id == member
    assert audits[0].entity_id == org
    assert len(rows) == 1 and rows[0].completed_by_member_id == member

    with admin.begin() as c:
        c.execute(text("DELETE FROM monitoring_sources WHERE organisation_id = :org"), {"org": org})
        c.execute(text("DELETE FROM services WHERE id = :sid"), {"sid": service})
    stale = store.get_onboarding(account_id=account, organisation_id=org)
    assert stale.completion_stale is True
    assert stale.completed_at is not None

    reopened = store.reopen_onboarding(account_id=account, organisation_id=org)
    assert reopened.completed_at is None
    assert reopened.completed_by_member_id is None
    assert reopened.completion_stale is False
    with admin.connect() as c:
        actions = c.execute(
            text(
                "SELECT action FROM audit_events WHERE organisation_id = :org "
                " AND action LIKE 'onboarding.%' ORDER BY occurred_at, action"
            ),
            {"org": org},
        ).scalars().all()
        remaining = c.execute(
            text("SELECT completed_at FROM organisation_onboarding WHERE organisation_id = :org"),
            {"org": org},
        ).scalar_one()
    assert sorted(actions) == ["onboarding.completed", "onboarding.reopened"]
    assert remaining is None
    assert provider is not None


def test_only_owner_can_complete_and_other_tenant_is_denied(engines):
    app_engine, admin = engines
    org, owner_account, owner_member = seed_org(admin)
    seed_service_and_monitoring(admin, org)
    seed_verified_provider(admin, org, owner_member)
    admin_org, admin_account, _ = seed_org(admin, role="admin")
    seed_service_and_monitoring(admin, admin_org)
    store = make_store(app_engine)

    with pytest.raises(TenantAuthorizationError) as exc:
        store.complete_onboarding(account_id=admin_account, organisation_id=admin_org)
    assert str(exc.value) == "permission_denied"
    with pytest.raises(TenantAuthorizationError) as exc:
        store.get_onboarding(account_id=admin_account, organisation_id=org)
    assert str(exc.value) == "membership_not_found"

    other_org, other_account, _ = seed_org(admin)
    with pytest.raises(TenantAuthorizationError) as exc:
        store.get_onboarding(account_id=other_account, organisation_id=org)
    assert str(exc.value) == "membership_not_found"
    with pytest.raises(TenantAuthorizationError) as exc:
        store.get_onboarding(account_id=owner_account, organisation_id=other_org)
    assert str(exc.value) == "membership_not_found"

    profile = store.complete_onboarding(account_id=owner_account, organisation_id=org)
    assert profile.completed_at is not None


def test_unusable_routing_policy_blocks_email_readiness(engines):
    app_engine, admin = engines
    org, account, member = seed_org(admin)
    seed_service_and_monitoring(admin, org)
    provider = seed_provider(admin, org, member, status="configured")
    store = make_store(app_engine)

    with admin.begin() as c:
        c.execute(
            text(
                "INSERT INTO email_routing_policies "
                "  (organisation_id, category, primary_provider_id, fallback_policy, "
                "   enabled, updated_by_member_id) "
                "VALUES (:org, 'invitation', :provider, 'fail', true, :member)"
            ),
            {"org": org, "provider": provider, "member": member},
        )
    policy = store.get_onboarding(account_id=account, organisation_id=org)
    by_key = {step.key: step for step in policy.steps}
    assert by_key["email"].status == "pending"
    assert "routing policy" in (by_key["email"].detail or "")
    assert policy.ready is False

    with admin.begin() as c:
        c.execute(
            text("UPDATE email_routing_policies SET enabled = false WHERE organisation_id = :org"),
            {"org": org},
        )
    disabled = store.get_onboarding(account_id=account, organisation_id=org)
    by_key = {step.key: step for step in disabled.steps}
    assert by_key["email"].status == "pending"

    platform = store.get_onboarding(
        account_id=account,
        organisation_id=org,
        platform_email_available=True,
    )
    by_key = {step.key: step for step in platform.steps}
    assert by_key["email"].status == "complete"
