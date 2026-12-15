"""Opt-in Integrations & Automation integration tests (MVP 2D).

Exercises the real integrations store as ``opspilot_app`` against a
disposable migrated database (migrations through 0017 applied). Seeding
uses an admin connection from ``INVENTORY_ADMIN_DATABASE_URL``.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.incidents_store import IncidentsStore
from opspilot_api.integrations_store import (
    IntegrationAuthError,
    IntegrationsNotFound,
    IntegrationsStore,
    IntegrationsValidationError,
    sign_outbound,
)
from opspilot_api.services_store import ServicesStore
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

RUN_INTEGRATION = os.getenv("RUN_MVP2D_DATABASE_INTEGRATION") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_DATABASE_URL = os.getenv("INVENTORY_ADMIN_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="set RUN_MVP2D_DATABASE_INTEGRATION=1 to run MVP 2D database tests",
)


@pytest.fixture(scope="module", autouse=True)
def integration_key():
    os.environ["OPSPILOT_INTEGRATION_KEY"] = Fernet.generate_key().decode("utf-8")
    yield
    os.environ.pop("OPSPILOT_INTEGRATION_KEY", None)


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


def seed_org(admin, roles):
    organisation_id = uuid.uuid4()
    suffix = uuid.uuid4().hex
    member_ids = {}
    with admin.begin() as connection:
        connection.execute(
            text("INSERT INTO organisations (id, slug, name) VALUES (:id,:slug,:name)"),
            {"id": organisation_id, "slug": f"m2d-{suffix}", "name": f"M2D {suffix}"},
        )
        for role, account_id in roles.items():
            connection.execute(
                text(
                    "INSERT INTO auth.accounts (id, status) VALUES (:id,'active') "
                    "ON CONFLICT (id) DO NOTHING"
                ),
                {"id": account_id},
            )
            member_id = uuid.uuid4()
            member_ids[role] = member_id
            connection.execute(
                text(
                    "INSERT INTO organisation_members (id, organisation_id, "
                    "identity_subject, email, display_name, role, status, account_id) "
                    "VALUES (:mid,:org,:subject,:email,:display,:role,'active',:account)"
                ),
                {
                    "mid": member_id,
                    "org": organisation_id,
                    "subject": f"m2d-{role}-{suffix}",
                    "email": f"{role}-{suffix}@example.invalid",
                    "display": f"M2D {role}",
                    "role": role,
                    "account": account_id,
                },
            )
    return organisation_id, member_ids


def make_service(store, account_id, org, identifier="api"):
    return store.create_service(
        account_id=account_id,
        organisation_id=org,
        identifier=identifier,
        name="API",
        description=None,
        category="commerce",
        environment="production",
        criticality="critical",
        owner_member_id=None,
        primary_site_id=None,
        asset_ids=[],
    )


def ingest(store, token, payload):
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    timestamp = str(int(datetime.now(UTC).timestamp()))
    signature = sign_outbound(token, timestamp, body)
    return store.ingest_inbound(
        token=token,
        raw_body=body,
        signature=signature,
        timestamp=timestamp,
        payload=payload,
    )


def event_payload(service, source_event_id, severity="critical"):
    return {
        "event_type": "monitoring.event",
        "source_event_id": source_event_id,
        "severity": severity,
        "occurred_at": datetime.now(UTC).isoformat(),
        "service_id": str(service.id),
        "message": "synthetic failure",
    }


def incident_count(admin, org):
    with admin.connect() as connection:
        return connection.execute(
            text("SELECT count(*) FROM incidents WHERE organisation_id=:org"),
            {"org": org},
        ).scalar_one()


def test_inbound_registry_lifecycle_and_rotation(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    store = IntegrationsStore(factory)
    owner, viewer, other = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    org, _members = seed_org(admin, {"owner": owner, "viewer": viewer})
    other_org, _ = seed_org(admin, {"owner": other})
    service = make_service(services, owner, org)

    created = store.create_integration(
        account_id=owner,
        organisation_id=org,
        name="Inbound A",
        description="synthetic",
        type="inbound_webhook",
        config={},
    )
    assert created.secret and created.secret.startswith("opspilot_int_")
    assert created.record.secret_hint and created.secret[-4:] in created.record.secret_hint

    listed, total = store.list_integrations(account_id=owner, organisation_id=org)
    assert total == 1 and listed[0].id == created.record.id

    # Cross-tenant reads are invisible; viewers cannot create.
    with pytest.raises(IntegrationsNotFound):
        store.get_integration(
            account_id=other, organisation_id=other_org, integration_id=created.record.id
        )
    with pytest.raises(TenantAuthorizationError):
        store.create_integration(
            account_id=viewer,
            organisation_id=org,
            name="Nope",
            description="",
            type="inbound_webhook",
            config={},
        )

    payload = event_payload(service, "evt-1")
    result = ingest(store, created.secret, payload)
    assert result.status == "processed"
    assert result.monitoring_event_id is not None
    assert result.incident_id is not None
    assert incident_count(admin, org) == 1

    # Idempotency: exact replay creates no second incident.
    replay = ingest(store, created.secret, payload)
    assert replay.status == "duplicate"
    assert incident_count(admin, org) == 1

    # Tampered signature is rejected generically.
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    timestamp = str(int(datetime.now(UTC).timestamp()))
    with pytest.raises(IntegrationAuthError):
        store.ingest_inbound(
            token=created.secret,
            raw_body=body,
            signature="sha256=deadbeef",
            timestamp=timestamp,
            payload=payload,
        )

    # Rotation revokes the old secret and issues a working new one.
    rotated = store.rotate_integration_secret(
        account_id=owner, organisation_id=org, integration_id=created.record.id
    )
    assert rotated.secret and rotated.secret != created.secret
    with pytest.raises(IntegrationAuthError):
        ingest(store, created.secret, event_payload(service, "evt-2"))
    result2 = ingest(store, rotated.secret, event_payload(service, "evt-2"))
    assert result2.status == "processed"

    # Disabling blocks ingestion even with a valid token.
    store.set_integration_status(
        account_id=owner,
        organisation_id=org,
        integration_id=created.record.id,
        status="disabled",
    )
    with pytest.raises(IntegrationAuthError):
        ingest(store, rotated.secret, event_payload(service, "evt-3"))

    deliveries, total = store.list_inbound_deliveries(account_id=owner, organisation_id=org)
    assert total >= 3
    statuses = {d.status for d in deliveries}
    assert {"processed", "duplicate"} <= statuses


def test_outbound_delivery_retry_and_ssrf(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    incidents = IncidentsStore(factory)
    calls: list[str] = []
    behaviour = {"status": 200}

    def fake_post(url, body, headers):
        calls.append(url)
        assert headers["X-OpsPilot-Signature"].startswith("sha256=")
        return behaviour["status"]

    store = IntegrationsStore(factory, http_post=fake_post)
    owner = uuid.uuid4()
    org, _members = seed_org(admin, {"owner": owner})
    service = make_service(services, owner, org, identifier="billing")

    # SSRF destinations are rejected at configuration time.
    with pytest.raises(IntegrationsValidationError):
        store.create_integration(
            account_id=owner,
            organisation_id=org,
            name="Unsafe",
            description="",
            type="outbound_webhook",
            config={"url": "https://127.0.0.1/hook", "events": ["incident.created"]},
        )

    created = store.create_integration(
        account_id=owner,
        organisation_id=org,
        name="Outbound A",
        description="",
        type="outbound_webhook",
        config={
            "url": "https://example.com/hooks/opspilot",
            "events": ["incident.created"],
        },
    )
    # Signing secret is returned once and never persisted in plaintext config.
    assert created.secret
    assert created.secret not in json.dumps(created.record.config)

    incidents.create_incident(
        account_id=owner,
        organisation_id=org,
        title="Outbound outage",
        description=None,
        severity="high",
        service_id=service.id,
        site_id=None,
        asset_id=None,
        assignee_member_id=None,
    )
    deliveries, total = store.list_outbound_deliveries(account_id=owner, organisation_id=org)
    assert total == 1 and deliveries[0].status == "pending"

    summary = store.process_due_deliveries(account_id=owner, organisation_id=org)
    assert summary["delivered"] == 1
    assert calls == ["https://example.com/hooks/opspilot"]

    # Delivered rows are never resent; reprocessing is a no-op.
    summary2 = store.process_due_deliveries(account_id=owner, organisation_id=org)
    assert summary2["attempted"] == 0
    assert len(calls) == 1

    # Failure path: 500 -> failed, manual retry -> delivered.
    behaviour["status"] = 500
    incidents.create_incident(
        account_id=owner,
        organisation_id=org,
        title="Second outage",
        description=None,
        severity="high",
        service_id=service.id,
        site_id=None,
        asset_id=None,
        assignee_member_id=None,
    )
    store.process_due_deliveries(account_id=owner, organisation_id=org)
    deliveries, _ = store.list_outbound_deliveries(
        account_id=owner, organisation_id=org, status="failed"
    )
    assert len(deliveries) == 1 and deliveries[0].last_response_status == 500

    behaviour["status"] = 200
    retried = store.retry_outbound_delivery(
        account_id=owner, organisation_id=org, delivery_id=deliveries[0].id
    )
    assert retried.status == "pending"
    store.process_due_deliveries(account_id=owner, organisation_id=org)
    deliveries, _ = store.list_outbound_deliveries(
        account_id=owner, organisation_id=org, status="delivered"
    )
    assert len(deliveries) == 2


def test_automation_rule_executes_once(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    store = IntegrationsStore(factory)
    owner = uuid.uuid4()
    org, _members = seed_org(admin, {"owner": owner})
    service = make_service(services, owner, org, identifier="search")

    inbound = store.create_integration(
        account_id=owner,
        organisation_id=org,
        name="Inbound B",
        description="",
        type="inbound_webhook",
        config={},
    )
    rule = store.create_rule(
        account_id=owner,
        organisation_id=org,
        name="Critical creates incident",
        description="",
        trigger_event_type="monitoring.event",
        conditions={"severity_in": ["critical"], "service_id": str(service.id)},
        action_type="create_incident",
        action_config={"severity": "critical", "title_prefix": "Auto"},
    )
    assert rule.status == "enabled"

    # Warning events do not match the critical-only condition.
    ingest(store, inbound.secret, event_payload(service, "warn-1", severity="warning"))
    executions, total = store.list_executions(account_id=owner, organisation_id=org)
    assert total == 0  # rule skipped; monitoring pipeline itself made an incident
    assert incident_count(admin, org) == 1  # from the warning event, not the rule

    # Critical event: the monitoring pipeline associates it with the
    # still-open warning incident for this service (no duplicate), and
    # the rule creates exactly one automation incident.
    result = ingest(store, inbound.secret, event_payload(service, "crit-1"))
    assert result.status == "processed"
    executions, total = store.list_executions(account_id=owner, organisation_id=org)
    assert total == 1
    by_trigger = {e.trigger_ref: e for e in executions}
    rule_exec = [e for e in executions if e.rule_id == rule.id]
    assert len(rule_exec) == 1 and rule_exec[0].status == "succeeded"
    assert rule_exec[0].incident_id is not None
    assert incident_count(admin, org) == 2  # warning (critical associated) + automation
    with admin.connect() as connection:
        automation_incidents = connection.execute(
            text(
                "SELECT count(*) FROM incidents "
                "WHERE organisation_id=:org AND source='automation'"
            ),
            {"org": org},
        ).scalar_one()
    assert automation_incidents == 1

    # Replay is idempotent at every layer.
    replay = ingest(store, inbound.secret, event_payload(service, "crit-1"))
    assert replay.status == "duplicate"
    executions, total = store.list_executions(account_id=owner, organisation_id=org)
    assert total == 1
    assert incident_count(admin, org) == 2
    assert by_trigger  # executions are observable with trigger refs

    # Disabled rules stop executing.
    store.set_rule_status(
        account_id=owner, organisation_id=org, rule_id=rule.id, status="disabled"
    )
    ingest(store, inbound.secret, event_payload(service, "crit-2"))
    executions, total = store.list_executions(account_id=owner, organisation_id=org)
    assert total == 1
