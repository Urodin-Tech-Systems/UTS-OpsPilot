"""Opt-in MVP 2 integrated verification tests (final increment check).

Exercises the complete operational lifecycle across MVP 2A-2D against a
disposable migrated database (migrations through 0017, tenant schemas
through 0005): service registration, monitoring ingestion, health,
incident lifecycle, notifications/preferences, reporting, inbound
integration mapping, automation and outbound delivery. Seeding uses an
admin connection; stores run as the app role.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.incidents_store import (
    IncidentsConflict,
    IncidentsStore,
    IncidentsValidationError,
)
from opspilot_api.integrations_store import (
    IntegrationAuthError,
    IntegrationsStore,
    IntegrationsValidationError,
    sign_outbound,
)
from opspilot_api.notifications_store import (
    NotificationsNotFound,
    NotificationsStore,
)
from opspilot_api.reports_store import ReportsStore
from opspilot_api.services_store import ServicesStore
from opspilot_api.tenant_store import TenantStore
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

RUN_INTEGRATION = os.getenv("RUN_MVP2_INTEGRATED_DATABASE_INTEGRATION") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_DATABASE_URL = os.getenv("INVENTORY_ADMIN_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason=(
        "set RUN_MVP2_INTEGRATED_DATABASE_INTEGRATION=1 to run MVP 2 "
        "integrated database tests"
    ),
)


def _integration_key_fixture():
    os.environ["OPSPILOT_INTEGRATION_KEY"] = Fernet.generate_key().decode("utf-8")
    yield
    os.environ.pop("OPSPILOT_INTEGRATION_KEY", None)


integration_key = pytest.fixture(scope="module", autouse=True)(
    _integration_key_fixture
)


def _engines_fixture():
    if not DATABASE_URL or not ADMIN_DATABASE_URL:
        pytest.fail("DATABASE_URL and INVENTORY_ADMIN_DATABASE_URL must be set")
    app_engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    admin = create_engine(ADMIN_DATABASE_URL, pool_pre_ping=True)
    try:
        yield app_engine, admin
    finally:
        app_engine.dispose()
        admin.dispose()


engines = pytest.fixture(scope="module")(_engines_fixture)


def seed_org(admin, roles):
    organisation_id = uuid.uuid4()
    suffix = uuid.uuid4().hex
    at = chr(64)
    member_ids = {}
    with admin.begin() as connection:
        connection.execute(
            text("INSERT INTO organisations (id, slug, name) VALUES (:id,:slug,:name)"),
            {"id": organisation_id, "slug": f"m2i-{suffix}", "name": f"M2I {suffix}"},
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
                    "subject": f"m2i-{role}-{suffix}",
                    "email": f"{role}-{suffix}{at}example.invalid",
                    "display": f"M2I {role}",
                    "role": role,
                    "account": account_id,
                },
            )
    return organisation_id, member_ids


def make_service(store, account_id, org, members, identifier="checkout"):
    return store.create_service(
        account_id=account_id,
        organisation_id=org,
        identifier=identifier,
        name="Checkout",
        description=None,
        category="commerce",
        environment="production",
        criticality="critical",
        owner_member_id=members.get("member"),
        primary_site_id=None,
        asset_ids=[],
    )


def scalar(admin, sql, **params):
    with admin.connect() as connection:
        return connection.execute(text(sql), params).scalar_one()


def test_mvp2_full_operational_lifecycle(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    incidents = IncidentsStore(factory)
    notifications = NotificationsStore(factory)
    reports = ReportsStore(factory)
    owner, admin_user, member, viewer, outsider = (uuid.uuid4() for _ in range(5))
    org, members = seed_org(
        admin,
        {"owner": owner, "admin": admin_user, "member": member, "viewer": viewer},
    )
    other_org, other_members = seed_org(admin, {"owner": outsider})

    # Incidents access metadata must surface members.read for roles that
    # grant it (owner/admin) so the assignee picker can load, and must
    # not claim it for roles that do not (member/viewer).
    access_store = TenantStore(factory)
    owner_access = access_store.get_incidents_access(
        account_id=owner, organisation_id=org
    )
    assert "incidents.read" in owner_access.permissions
    assert "members.read" in owner_access.permissions
    viewer_access = access_store.get_incidents_access(
        account_id=viewer, organisation_id=org
    )
    assert "incidents.read" in viewer_access.permissions
    assert "members.read" not in viewer_access.permissions

    service = make_service(services, owner, org, members)
    assert services.get_service(
        account_id=viewer, organisation_id=org, service_id=service.id
    ).health_status == "unknown"
    created_source = services.create_source(
        account_id=member,
        organisation_id=org,
        service_id=service.id,
        label="synthetic integrated",
    )
    token = created_source.token
    now = datetime.now(UTC)

    first = services.ingest_event(
        token=token,
        expected_service_id=service.id,
        source_event_id="int-warn-1",
        event_type="alert",
        severity="warning",
        occurred_at=now - timedelta(minutes=2),
        message="latency rising",
        asset_id=None,
    )
    assert not first.duplicate
    page = incidents.list_incidents(
        account_id=owner, organisation_id=org, service_id=service.id
    )
    assert page.total == 1
    incident = page.items[0]
    assert incident.severity == "high" and incident.status == "open"
    assert services.get_service(
        account_id=owner, organisation_id=org, service_id=service.id
    ).health_status == "degraded"

    replay = services.ingest_event(
        token=token,
        expected_service_id=service.id,
        source_event_id="int-warn-1",
        event_type="alert",
        severity="critical",
        occurred_at=now,
        message="replayed",
        asset_id=None,
    )
    assert replay.duplicate and replay.event.id == first.event.id
    assert incidents.list_incidents(
        account_id=owner, organisation_id=org, service_id=service.id
    ).total == 1
    assert incidents.get_incident(
        account_id=owner, organisation_id=org, incident_id=incident.id
    ).severity == "high"

    services.ingest_event(
        token=token,
        expected_service_id=service.id,
        source_event_id="int-crit-1",
        event_type="alert",
        severity="critical",
        occurred_at=now - timedelta(minutes=1),
        message="checkout down",
        asset_id=None,
    )
    assert incidents.list_incidents(
        account_id=owner, organisation_id=org, service_id=service.id
    ).total == 1
    assert incidents.get_incident(
        account_id=owner, organisation_id=org, incident_id=incident.id
    ).severity == "critical"

    services.ingest_event(
        token=token,
        expected_service_id=service.id,
        source_event_id="int-ok-1",
        event_type="status_change",
        severity="ok",
        occurred_at=now,
        message="recovered signal",
        asset_id=None,
    )
    assert incidents.get_incident(
        account_id=owner, organisation_id=org, incident_id=incident.id
    ).status == "open"
    assert services.get_service(
        account_id=owner, organisation_id=org, service_id=service.id
    ).health_status == "healthy"

    with pytest.raises(TenantAuthorizationError):
        incidents.acknowledge(
            account_id=viewer, organisation_id=org, incident_id=incident.id
        )
    with pytest.raises(IncidentsValidationError):
        incidents.assign(
            account_id=owner,
            organisation_id=org,
            incident_id=incident.id,
            assignee_member_id=other_members["owner"],
        )
    with pytest.raises(TenantAuthorizationError):
        incidents.get_incident(
            account_id=outsider, organisation_id=org, incident_id=incident.id
        )

    acknowledged = incidents.acknowledge(
        account_id=member, organisation_id=org, incident_id=incident.id
    )
    assert acknowledged.status == "acknowledged"
    investigating = incidents.start_investigation(
        account_id=member, organisation_id=org, incident_id=incident.id
    )
    assert investigating.status == "investigating"
    incidents.assign(
        account_id=owner,
        organisation_id=org,
        incident_id=incident.id,
        assignee_member_id=members["member"],
    )

    owner_page = notifications.list_notifications(account_id=owner, organisation_id=org)
    assert owner_page.total >= 1
    own = owner_page.items[0]
    with pytest.raises(NotificationsNotFound):
        notifications.mark_read(
            account_id=member, organisation_id=org, notification_id=own.id
        )
    read = notifications.mark_read(
        account_id=owner, organisation_id=org, notification_id=own.id
    )
    assert read.read_at is not None
    member_page = notifications.list_notifications(account_id=member, organisation_id=org)
    assert any(n.category == "assignments" for n in member_page.items)

    notifications.update_preferences(
        account_id=owner, organisation_id=org, incidents_enabled=False
    )
    owner_before = notifications.list_notifications(
        account_id=owner, organisation_id=org
    ).total

    # Owner resolves (not the assignee): the assignee member is a
    # recipient of incident_resolved, while the owner/actor is excluded
    # (and has incidents notifications disabled above).
    resolved = incidents.resolve(
        account_id=owner,
        organisation_id=org,
        incident_id=incident.id,
        summary="Synthetic checkout failure remediated.",
    )
    assert resolved.status == "resolved"
    assert notifications.list_notifications(
        account_id=owner, organisation_id=org
    ).total == owner_before
    member_page = notifications.list_notifications(account_id=member, organisation_id=org)
    assert any(n.event_type == "incident_resolved" for n in member_page.items)
    with pytest.raises(IncidentsConflict):
        incidents.acknowledge(
            account_id=member, organisation_id=org, incident_id=incident.id
        )
    closed = incidents.close(
        account_id=owner, organisation_id=org, incident_id=incident.id
    )
    assert closed.status == "closed"

    window_from = now - timedelta(hours=1)
    window_to = now + timedelta(minutes=5)
    summary = reports.summary(
        account_id=owner,
        organisation_id=org,
        period_from=window_from,
        period_to=window_to,
    )
    assert summary.services_total == 1
    assert summary.incidents_created_in_period == 1
    assert summary.incidents_resolved_in_period == 1
    assert summary.incidents_by_service_in_period[0].count == 1
    empty = reports.summary(
        account_id=owner,
        organisation_id=org,
        period_from=window_from - timedelta(days=2),
        period_to=window_from - timedelta(days=1),
    )
    assert empty.incidents_created_in_period == 0
    rows = reports.export_incidents(
        account_id=owner,
        organisation_id=org,
        period_from=window_from,
        period_to=window_to,
    )
    assert [r.reference for r in rows] == [incident.reference]

    actions = scalar(
        admin,
        "SELECT count(*) FROM audit_events WHERE organisation_id=:org "
        "AND action IN ('incident.acknowledged','incident.investigation_started',"
        "'incident.assignment_changed','incident.resolved','incident.closed')",
        org=org,
    )
    assert actions >= 5
    assert scalar(
        admin,
        "SELECT count(*) FROM audit_events WHERE organisation_id=:org",
        org=other_org,
    ) >= 0


def _signed_ingest(store, token, payload, signature="valid"):
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    timestamp = str(int(datetime.now(UTC).timestamp()))
    sig = sign_outbound(token, timestamp, body) if signature == "valid" else "sha256=bad"
    return store.ingest_inbound(
        token=token,
        raw_body=body,
        signature=sig,
        timestamp=timestamp,
        payload=payload,
    )


def test_mvp2_integration_automation_outbound_lifecycle(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    incidents = IncidentsStore(factory)
    calls = []
    behaviour = {"status": 200}

    def fake_post(url, body, headers):
        calls.append((url, body, dict(headers)))
        return behaviour["status"]

    store = IntegrationsStore(factory, http_post=fake_post)
    owner, member, viewer, outsider = (uuid.uuid4() for _ in range(4))
    org, members = seed_org(
        admin, {"owner": owner, "member": member, "viewer": viewer}
    )
    seed_org(admin, {"owner": outsider})
    service = make_service(services, owner, org, members, identifier="search")
    source = services.create_source(
        account_id=owner, organisation_id=org, service_id=service.id, label="direct"
    )

    with pytest.raises(IntegrationsValidationError):
        store.create_integration(
            account_id=owner,
            organisation_id=org,
            name="Unsafe",
            description="",
            type="outbound_webhook",
            config={"url": "https://10.0.0.5/hook", "events": ["incident.created"]},
        )
    with pytest.raises(TenantAuthorizationError):
        store.create_integration(
            account_id=viewer,
            organisation_id=org,
            name="Viewer hook",
            description="",
            type="inbound_webhook",
            config={},
        )
    with pytest.raises(TenantAuthorizationError):
        store.create_rule(
            account_id=viewer,
            organisation_id=org,
            name="Viewer rule",
            description="",
            trigger_event_type="monitoring.event",
            conditions={},
            action_type="notify_admins",
            action_config={},
        )
    with pytest.raises(TenantAuthorizationError):
        store.list_integrations(account_id=outsider, organisation_id=org)

    outbound = store.create_integration(
        account_id=owner,
        organisation_id=org,
        name="Outbound integrated",
        description="",
        type="outbound_webhook",
        config={
            "url": "https://example.com/hooks/opspilot",
            "events": ["incident.created"],
        },
    )
    assert outbound.secret
    assert outbound.secret not in json.dumps(outbound.record.config)
    assert outbound.secret not in str(outbound.record)
    fetched = store.get_integration(
        account_id=owner, organisation_id=org, integration_id=outbound.record.id
    )
    assert outbound.secret not in str(fetched)

    inbound = store.create_integration(
        account_id=owner,
        organisation_id=org,
        name="Inbound integrated",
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

    def payload(source_event_id, severity="critical"):
        return {
            "event_type": "monitoring.event",
            "source_event_id": source_event_id,
            "severity": severity,
            "occurred_at": datetime.now(UTC).isoformat(),
            "service_id": str(service.id),
            "message": "synthetic integrated failure",
        }

    with pytest.raises(IntegrationAuthError):
        _signed_ingest(store, inbound.secret, payload("int-bad"), signature="bad")
    result = _signed_ingest(store, inbound.secret, payload("int-crit-1"))
    assert result.status == "processed"
    assert result.monitoring_event_id is not None and result.incident_id is not None
    executions, total = store.list_executions(account_id=owner, organisation_id=org)
    assert total == 1 and executions[0].rule_id == rule.id
    assert executions[0].status == "succeeded" and executions[0].incident_id is not None
    assert scalar(
        admin,
        "SELECT count(*) FROM incidents WHERE organisation_id=:org AND source='automation'",
        org=org,
    ) == 1
    assert scalar(
        admin,
        "SELECT count(*) FROM incidents WHERE organisation_id=:org AND source='monitoring'",
        org=org,
    ) == 1

    behaviour["status"] = 500
    store.process_due_deliveries(account_id=owner, organisation_id=org)
    failed, failed_total = store.list_outbound_deliveries(
        account_id=owner, organisation_id=org, status="failed"
    )
    assert failed_total >= 1
    assert all(d.last_response_status == 500 for d in failed)
    assert all(
        call_headers.get("X-OpsPilot-Signature", "").startswith("sha256=")
        for _url, _body, call_headers in calls
    )
    behaviour["status"] = 200
    for delivery in failed:
        store.retry_outbound_delivery(
            account_id=owner, organisation_id=org, delivery_id=delivery.id
        )
    store.process_due_deliveries(account_id=owner, organisation_id=org)
    _delivered, delivered_total = store.list_outbound_deliveries(
        account_id=owner, organisation_id=org, status="delivered"
    )
    assert delivered_total == len(failed)
    call_count = len(calls)
    summary = store.process_due_deliveries(account_id=owner, organisation_id=org)
    assert summary["attempted"] == 0 and len(calls) == call_count

    replay = _signed_ingest(store, inbound.secret, payload("int-crit-1"))
    assert replay.status == "duplicate"
    _execs, exec_total = store.list_executions(account_id=owner, organisation_id=org)
    assert exec_total == 1
    assert scalar(
        admin,
        "SELECT count(*) FROM incidents WHERE organisation_id=:org",
        org=org,
    ) == 2

    store.set_integration_status(
        account_id=owner,
        organisation_id=org,
        integration_id=inbound.record.id,
        status="disabled",
    )
    with pytest.raises(IntegrationAuthError):
        _signed_ingest(store, inbound.secret, payload("int-crit-2"))
    direct = services.ingest_event(
        token=source.token,
        expected_service_id=service.id,
        source_event_id="direct-after-disable",
        event_type="alert",
        severity="warning",
        occurred_at=datetime.now(UTC),
        message="direct monitoring still works",
        asset_id=None,
    )
    assert not direct.duplicate
    listed = incidents.list_incidents(account_id=member, organisation_id=org)
    assert listed.total >= 2
    assert scalar(
        admin,
        "SELECT count(*) FROM audit_events WHERE organisation_id=:org "
        "AND action LIKE 'integration.%'",
        org=org,
    ) >= 1
