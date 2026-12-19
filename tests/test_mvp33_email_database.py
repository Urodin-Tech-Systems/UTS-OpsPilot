"""Opt-in MVP 3.3 email pipeline integration tests against real PostgreSQL.

Exercises migrations 0019-0021 through ``opspilot_app`` with the tenant
runtime role: provider CRUD/credential encryption, verification, routing
with explicit/platform fallback, template versioning + branding, idempotent
enqueue, worker claim/attempt/retry/dead-letter, attempt history, audit rows
and invitation enqueue hook. Seeding uses the admin connection.
"""

from __future__ import annotations

import os
import uuid

import pytest
from cryptography.fernet import Fernet
from opspilot_api.config import Settings
from opspilot_api.email.adapters import email_address_valid
from opspilot_api.email.provider import (
    DeliveryResult,
    EmailAdapter,
    EmailConfigError,
    OutboundEmail,
    VerificationResult,
)
from opspilot_api.email.store import (
    EmailConflict,
    EmailNotFound,
    EmailStore,
    EmailValidationError,
    decrypt_credentials,
)
from opspilot_api.members_store import MembersStore
from opspilot_api.worker import BackgroundWorker, CompositeProcessor, WorkerConfig
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

RUN_INTEGRATION = os.getenv("RUN_MVP33_DATABASE_INTEGRATION") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_DATABASE_URL = os.getenv("INVENTORY_ADMIN_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="set RUN_MVP33_DATABASE_INTEGRATION=1 to run MVP 3.3 database tests",
)


class FakeAdapter(EmailAdapter):
    provider_type = "smtp"

    def __init__(self, results=None, verify_result=None, default_result=None):
        self.results = list(results or [])
        self.default_result = default_result or DeliveryResult(
            delivered=True, provider_message_id="fake-msg-1"
        )
        self.verify_result = verify_result or VerificationResult(ok=True)
        self.sent: list[OutboundEmail] = []
        self.verify_calls: list[tuple[dict, dict]] = []

    def send(self, message, config, credentials):
        self.sent.append(message)
        if self.results:
            return self.results.pop(0)
        return self.default_result

    def verify(self, config, credentials):
        self.verify_calls.append((config, credentials))
        return self.verify_result


class AdapterRegistry:
    def __init__(self):
        self.adapters: dict[str, FakeAdapter] = {}

    def __call__(self, provider_type: str) -> FakeAdapter:
        if provider_type not in self.adapters:
            self.adapters[provider_type] = FakeAdapter()
        return self.adapters[provider_type]


def make_settings(**overrides) -> Settings:
    values = dict(app_env="development", _env_file=None)
    values.update(overrides)
    return Settings(**values)


@pytest.fixture(scope="module", autouse=True)
def integration_key():
    previous = os.environ.get("OPSPILOT_INTEGRATION_KEY")
    os.environ["OPSPILOT_INTEGRATION_KEY"] = Fernet.generate_key().decode("utf-8")
    yield
    if previous is None:
        os.environ.pop("OPSPILOT_INTEGRATION_KEY", None)
    else:
        os.environ["OPSPILOT_INTEGRATION_KEY"] = previous


@pytest.fixture(scope="module")
def engines():
    if not DATABASE_URL or not ADMIN_DATABASE_URL:
        pytest.fail("DATABASE_URL and INVENTORY_ADMIN_DATABASE_URL must be set")
    app_engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=10, max_overflow=10)
    admin = create_engine(ADMIN_DATABASE_URL, pool_pre_ping=True)
    try:
        yield app_engine, admin
    finally:
        app_engine.dispose()
        admin.dispose()


def seed_org(admin, *, with_member=False):
    org = uuid.uuid4()
    owner = uuid.uuid4()
    suffix = uuid.uuid4().hex
    member_account = uuid.uuid4() if with_member else None
    member_member = uuid.uuid4() if with_member else None
    with admin.begin() as c:
        c.execute(
            text("INSERT INTO organisations (id, slug, name) VALUES (:id,:slug,:name)"),
            {"id": org, "slug": f"m33-{suffix}", "name": f"M33 Org {suffix}"},
        )
        for account in (owner, member_account):
            if account is None:
                continue
            c.execute(
                text(
                    "INSERT INTO auth.accounts (id, status) VALUES (:id,'active') "
                    "ON CONFLICT (id) DO NOTHING"
                ),
                {"id": account},
            )
        c.execute(
            text(
                "INSERT INTO organisation_members (id, organisation_id, identity_subject, "
                "email, display_name, role, status, account_id) VALUES "
                "(:mid,:org,:s,:e,:n,'owner','active',:a)"
            ),
            {
                "mid": uuid.uuid4(),
                "org": org,
                "s": f"owner-{suffix}",
                "e": f"owner-{suffix}@example.invalid",
                "n": "Owner",
                "a": owner,
            },
        )
        if with_member and member_account is not None and member_member is not None:
            c.execute(
                text(
                    "INSERT INTO organisation_members (id, organisation_id, identity_subject, "
                    "email, display_name, role, status, account_id) VALUES "
                    "(:mid,:org,:s,:e,:n,'member','active',:a)"
                ),
                {
                    "mid": member_member,
                    "org": org,
                    "s": f"member-{suffix}",
                    "e": f"member-{suffix}@example.invalid",
                    "n": "Member",
                    "a": member_account,
                },
            )
    return org, owner, member_account, member_member


def make_store(app_engine, registry, settings):
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    return EmailStore(
        factory,
        adapter_factory=registry,
        settings_provider=lambda: settings,
    )


def create_verified_smtp(store, *, account, org, name="SMTP"):
    provider = store.create_provider(
        account_id=account,
        organisation_id=org,
        name=name,
        type="smtp",
        config={"host": "mail.example.com", "port": 587},
        credentials={"username": "ops", "password": "super-secret-password"},
        sender_name="Acme Ops",
        sender_address="ops@example.com",
    )
    verified, result = store.verify_provider(
        account_id=account, organisation_id=org, provider_id=provider.id
    )
    assert result.ok is True
    assert verified.status == "verified"
    return verified


def test_provider_credentials_encrypted_and_verified(engines):
    app_engine, admin = engines
    org, owner, _, _ = seed_org(admin)
    registry = AdapterRegistry()
    store = make_store(app_engine, registry, make_settings())
    provider = create_verified_smtp(store, account=owner, org=org)
    assert provider.has_credentials is True
    assert provider.credentials_hint == "username:ops"
    with admin.connect() as c:
        row = (
            c.execute(
                text(
                    "SELECT credentials_enc, status, config FROM email_providers "
                    " WHERE organisation_id = :org AND id = :pid"
                ),
                {"org": org, "pid": provider.id},
            )
            .mappings()
            .one()
        )
    assert "super-secret-password" not in str(row["credentials_enc"])
    assert decrypt_credentials(row["credentials_enc"])["password"] == "super-secret-password"
    assert row["status"] == "verified"
    assert registry.adapters["smtp"].verify_calls
    assert registry.adapters["smtp"].verify_calls[0][0]["sender_address"] == "ops@example.com"

    with pytest.raises(EmailValidationError) as exc:
        store.create_provider(
            account_id=owner,
            organisation_id=org,
            name="Platform spoof",
            type="platform",
            config={},
            credentials={},
            sender_address="ops@example.com",
        )
    assert exc.value.code == "platform_provider_managed_centrally"

    # Another tenant cannot read the provider.
    other_org, other_owner, _, _ = seed_org(admin)
    with pytest.raises(EmailNotFound):
        store.get_provider(
            account_id=other_owner, organisation_id=other_org, provider_id=provider.id
        )


def test_enqueue_renders_template_branding_and_is_idempotent(engines):
    app_engine, admin = engines
    org, owner, _, _ = seed_org(admin)
    registry = AdapterRegistry()
    store = make_store(app_engine, registry, make_settings())
    create_verified_smtp(store, account=owner, org=org)

    branding = store.update_branding(
        account_id=owner,
        organisation_id=org,
        brand_name="Acme Ops",
        primary_color="#123456",
        logo_url="https://cdn.example.com/logo.png",
        support_email="support@example.com",
    )
    assert branding.brand_name == "Acme Ops"

    v1 = store.create_template(
        account_id=owner,
        organisation_id=org,
        category="incident_created",
        name="Incident v1",
        subject_template="v1 {{ incident_reference }}",
        html_template="<p>v1 {{ title }}</p>",
        text_template="v1 {{ title }}",
    )
    v2 = store.create_template(
        account_id=owner,
        organisation_id=org,
        category="incident_created",
        name="Incident v2",
        subject_template="[{{ organisation_name }}] {{ incident_reference }}",
        html_template='<p>Hi {{ recipient_name }}, {{ title }} {{ action_url }}</p>',
        text_template="Hi {{ recipient_name }}: {{ title }}",
    )
    assert v1.version == 1 and v2.version == 2
    templates = store.list_templates(
        account_id=owner, organisation_id=org, category="incident_created"
    )
    active = {t.version: t.is_active for t in templates}
    assert active == {2: True, 1: False}

    preview = store.preview_template(
        account_id=owner,
        organisation_id=org,
        template_id=v2.id,
        variables={"title": "<script>alert(1)</script>", "action_url": "javascript:x"},
    )
    assert "&lt;script&gt;" in preview.html_body
    assert "<script>" not in preview.html_body
    assert "javascript:" not in preview.html_body

    outbox, created = store.enqueue_email(
        account_id=owner,
        organisation_id=org,
        category="incident_created",
        recipient_email="alex@example.com",
        recipient_name="Alex",
        variables={
            "incident_reference": "INC-1001",
            "title": "<b>Outage</b>",
            "action_url": "https://app.example.com/incidents/1",
        },
        dedupe_key="incident:INC-1001:created",
    )
    assert created is True
    assert outbox.provider_type == "smtp"
    assert outbox.template_id == v2.id and outbox.template_version == 2
    again, created_again = store.enqueue_email(
        account_id=owner,
        organisation_id=org,
        category="incident_created",
        recipient_email="alex@example.com",
        recipient_name="Alex",
        variables={"incident_reference": "INC-1001", "title": "ignored replay"},
        dedupe_key="incident:INC-1001:created",
    )
    assert created_again is False and again.id == outbox.id
    with admin.connect() as c:
        row = (
            c.execute(
                text(
                    "SELECT subject, html_body, text_body FROM email_outbox "
                    " WHERE organisation_id = :org AND id = :id"
                ),
                {"org": org, "id": outbox.id},
            )
            .mappings()
            .one()
        )
        audits = (
            c.execute(
                text(
                    "SELECT action FROM audit_events WHERE organisation_id = :org "
                    "ORDER BY occurred_at"
                ),
                {"org": org},
            )
            .scalars()
            .all()
        )
    assert row["subject"].startswith("[M33 Org")
    assert "&lt;b&gt;Outage&lt;/b&gt;" in row["html_body"]
    assert "<b>Outage</b>" not in row["html_body"]
    assert "#123456" in row["html_body"]
    assert "https://cdn.example.com/logo.png" in row["html_body"]
    assert "email.queued" in audits
    assert "email_provider.created" in audits
    assert "email_template.created" in audits
    assert "email_branding.updated" in audits


def test_worker_delivers_and_records_attempt_history(engines):
    app_engine, admin = engines
    org, owner, _, _ = seed_org(admin)
    registry = AdapterRegistry()
    store = make_store(app_engine, registry, make_settings())
    provider = create_verified_smtp(store, account=owner, org=org)
    outbox, _ = store.enqueue_email(
        account_id=owner,
        organisation_id=org,
        category="admin_notification",
        recipient_email="alex@example.com",
        variables={"title": "Hello", "message": "World"},
    )
    composite = CompositeProcessor([store])
    worker = BackgroundWorker(composite, lambda: [org], config=WorkerConfig(batch_size=10))
    summary = worker.run_once()
    assert summary.delivered == 1
    detail, attempts = store.get_outbox(
        account_id=owner, organisation_id=org, outbox_id=outbox.id
    )
    assert detail.status == "delivered"
    assert detail.provider_id == provider.id
    assert detail.provider_message_id
    assert detail.sent_at is not None
    assert len(attempts) == 1 and attempts[0].status == "delivered"
    assert attempts[0].attempt_number == 1
    assert registry.adapters["smtp"].sent
    refreshed = store.get_provider(
        account_id=owner, organisation_id=org, provider_id=provider.id
    )
    assert refreshed.last_used_at is not None


def test_platform_fallback_when_primary_fails(engines):
    app_engine, admin = engines
    org, owner, _, _ = seed_org(admin)
    registry = AdapterRegistry()
    registry.adapters["smtp"] = FakeAdapter(
        default_result=DeliveryResult(
            delivered=False, error_code="authentication_failed", permanent=True
        )
    )
    settings = make_settings(
        email_platform_provider="sendgrid",
        email_platform_sender_address="platform@example.com",
        email_platform_sendgrid_api_key="SG.platform-key",
    )
    store = make_store(app_engine, registry, settings)
    provider = create_verified_smtp(store, account=owner, org=org)
    store.upsert_routing_policy(
        account_id=owner,
        organisation_id=org,
        category="invitation",
        primary_provider_id=provider.id,
        fallback_policy="platform_if_available",
    )
    outbox, _ = store.enqueue_email(
        account_id=owner,
        organisation_id=org,
        category="invitation",
        recipient_email="alex@example.com",
        variables={"role": "member", "invited_by": "Owner"},
        dedupe_key="fallback-check",
    )
    result = store.process_due(account_id=owner, organisation_id=org)
    assert result["delivered"] == 1
    detail, attempts = store.get_outbox(
        account_id=owner, organisation_id=org, outbox_id=outbox.id
    )
    assert detail.status == "delivered"
    assert detail.provider_type == "platform"
    assert detail.fallback_used is True
    assert detail.fallback_reason == "authentication_failed"
    assert [a.status for a in attempts] == ["permanent", "delivered"]
    assert [a.provider_type for a in attempts] == ["smtp", "platform"]
    assert registry.adapters["sendgrid"].sent


def test_temporary_failure_dead_letters_and_retry_succeeds(engines):
    app_engine, admin = engines
    org, owner, _, _ = seed_org(admin)
    registry = AdapterRegistry()
    temp = FakeAdapter(
        default_result=DeliveryResult(
            delivered=False,
            error_code="connection_timeout",
            permanent=False,
            retry_after_seconds=5,
        )
    )
    registry.adapters["smtp"] = temp
    store = make_store(app_engine, registry, make_settings())
    create_verified_smtp(store, account=owner, org=org)
    outbox, _ = store.enqueue_email(
        account_id=owner,
        organisation_id=org,
        category="admin_notification",
        recipient_email="alex@example.com",
        variables={"title": "Temporary", "message": "Fail"},
    )
    with admin.begin() as c:
        c.execute(
            text(
                "UPDATE email_outbox SET max_attempts = 1 "
                " WHERE organisation_id = :org AND id = :id"
            ),
            {"org": org, "id": outbox.id},
        )
    summary = store.process_due(account_id=owner, organisation_id=org)
    assert summary["dead"] == 1
    detail, attempts = store.get_outbox(
        account_id=owner, organisation_id=org, outbox_id=outbox.id
    )
    assert detail.status == "dead" and detail.last_error == "connection_timeout"
    assert attempts[0].status == "failed"
    retried = store.retry_outbox(
        account_id=owner, organisation_id=org, outbox_id=outbox.id
    )
    assert retried.status == "pending" and retried.attempts == 0
    with pytest.raises(EmailConflict):
        store.retry_outbox(account_id=owner, organisation_id=org, outbox_id=outbox.id)
    temp.default_result = DeliveryResult(delivered=True, provider_message_id="retry-ok")
    summary = store.process_due(account_id=owner, organisation_id=org)
    assert summary["delivered"] == 1
    detail, attempts = store.get_outbox(
        account_id=owner, organisation_id=org, outbox_id=outbox.id
    )
    assert detail.status == "delivered"
    assert [a.status for a in attempts] == ["failed", "delivered"]


def test_invitation_creation_enqueues_email(engines):
    app_engine, admin = engines
    org, owner, _, _ = seed_org(admin)
    registry = AdapterRegistry()
    store = make_store(app_engine, registry, make_settings())
    create_verified_smtp(store, account=owner, org=org)
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    members = MembersStore(factory)
    created = members.create_member(
        account_id=owner,
        organisation_id=org,
        identity_subject=f"invite-{uuid.uuid4().hex}",
        email="invited@example.com",
        display_name="Invited Person",
        role="member",
    )
    with admin.connect() as c:
        row = (
            c.execute(
                text(
                    "SELECT category, recipient_email, recipient_name, status, dedupe_key, "
                    "       html_body FROM email_outbox "
                    " WHERE organisation_id = :org AND dedupe_key = :dk"
                ),
                {"org": org, "dk": f"invitation:{created.id}"},
            )
            .mappings()
            .one()
        )
    assert row["category"] == "invitation"
    assert row["recipient_email"] == "invited@example.com"
    assert row["recipient_name"] == "Invited Person"
    assert row["status"] == "pending"
    assert "Invited Person" in row["html_body"]
    assert email_address_valid(row["recipient_email"])


def test_enqueue_without_provider_returns_conflict_and_rolls_back(engines):
    app_engine, admin = engines
    org, owner, _, _ = seed_org(admin)
    store = make_store(app_engine, AdapterRegistry(), make_settings())
    with pytest.raises(EmailConflict) as exc:
        store.enqueue_email(
            account_id=owner,
            organisation_id=org,
            category="invitation",
            recipient_email="alex@example.com",
            variables={"role": "member"},
        )
    assert exc.value.code == "no_provider_available"
    with admin.connect() as c:
        count = c.execute(
            text("SELECT count(*) FROM email_outbox WHERE organisation_id = :org"),
            {"org": org},
        ).scalar_one()
    assert count == 0
    with pytest.raises(EmailConfigError):
        decrypt_credentials("not-a-valid-token")
