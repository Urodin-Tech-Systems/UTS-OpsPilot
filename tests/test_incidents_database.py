"""Opt-in Incident store integration tests (MVP 2B).

Exercises the real ``IncidentsStore`` (and ingestion auto-creation in
``ServicesStore``) as ``opspilot_app`` against a disposable migrated
database (migrations through 0015 applied). Seeding uses an admin
connection from ``INVENTORY_ADMIN_DATABASE_URL``.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.incidents_store import (
    IncidentsConflict,
    IncidentsNotFound,
    IncidentsStore,
    IncidentsValidationError,
)
from opspilot_api.services_store import ServicesStore
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

RUN_INTEGRATION = os.getenv("RUN_INCIDENTS_DATABASE_INTEGRATION") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_DATABASE_URL = os.getenv("INVENTORY_ADMIN_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="set RUN_INCIDENTS_DATABASE_INTEGRATION=1 to run incident database tests",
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


def seed_org(admin, roles: dict[str, uuid.UUID]) -> tuple[uuid.UUID, dict[str, uuid.UUID]]:
    organisation_id = uuid.uuid4()
    suffix = uuid.uuid4().hex
    member_ids: dict[str, uuid.UUID] = {}
    with admin.begin() as connection:
        connection.execute(
            text("INSERT INTO organisations (id, slug, name) VALUES (:id,:slug,:name)"),
            {"id": organisation_id, "slug": f"inc-{suffix}", "name": f"Inc {suffix}"},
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
                    "subject": f"inc-{role}-{suffix}",
                    "email": f"{role}-{suffix}@example.invalid",
                    "display": f"Inc {role}",
                    "role": role,
                    "account": account_id,
                },
            )
    return organisation_id, member_ids


def audit_count(admin, organisation_id: uuid.UUID, action_prefix: str = "incident.") -> int:
    with admin.connect() as connection:
        return connection.execute(
            text(
                "SELECT count(*) FROM audit_events WHERE organisation_id=:org "
                "AND action LIKE :prefix"
            ),
            {"org": organisation_id, "prefix": f"{action_prefix}%" if action_prefix else "%"},
        ).scalar_one()


def make_service(store, account_id, org, identifier="checkout"):
    return store.create_service(
        account_id=account_id,
        organisation_id=org,
        identifier=identifier,
        name="Checkout",
        description=None,
        category="commerce",
        environment="production",
        criticality="critical",
        owner_member_id=None,
        primary_site_id=None,
        asset_ids=[],
    )


def test_manual_lifecycle_transitions_assignment_and_audit(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    incidents = IncidentsStore(factory)
    owner, member, viewer = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    org, members = seed_org(admin, {"owner": owner, "member": member, "viewer": viewer})
    service = make_service(services, owner, org)

    created = incidents.create_incident(
        account_id=member, organisation_id=org, title="Checkout down",
        description="Synthetic outage", severity="high", service_id=service.id,
        site_id=None, asset_id=None, assignee_member_id=None,
    )
    assert created.reference.startswith("INC-")
    assert created.status == "open"
    assert created.source == "manual"
    assert created.creator_member_id == members["member"]

    # Invalid: cannot resolve-then-reopen path violations / close from open.
    with pytest.raises(IncidentsConflict) as err:
        incidents.close(account_id=owner, organisation_id=org, incident_id=created.id)
    assert err.value.code == "invalid_transition"
    with pytest.raises(IncidentsConflict):
        incidents.reopen(account_id=member, organisation_id=org, incident_id=created.id)

    acknowledged = incidents.acknowledge(
        account_id=member, organisation_id=org, incident_id=created.id
    )
    assert acknowledged.status == "acknowledged" and acknowledged.acknowledged_at is not None
    with pytest.raises(IncidentsConflict):
        incidents.acknowledge(account_id=member, organisation_id=org, incident_id=created.id)

    assigned = incidents.assign(
        account_id=member, organisation_id=org, incident_id=created.id,
        assignee_member_id=members["owner"],
    )
    assert assigned.assignee_member_id == members["owner"]
    assert assigned.assignee_label == "Inc owner"

    noted = incidents.add_note(
        account_id=member, organisation_id=org, incident_id=created.id,
        note="Checking provider status.",
    )
    assert noted.action == "investigation_note"

    investigating = incidents.start_investigation(
        account_id=member, organisation_id=org, incident_id=created.id
    )
    assert investigating.status == "investigating"

    # Member cannot change severity or close (manage = owner/admin).
    with pytest.raises(TenantAuthorizationError):
        incidents.set_severity(
            account_id=member, organisation_id=org, incident_id=created.id, severity="critical"
        )
    escalated = incidents.set_severity(
        account_id=owner, organisation_id=org, incident_id=created.id, severity="critical"
    )
    assert escalated.severity == "critical"

    with pytest.raises(IncidentsValidationError):
        incidents.resolve(
            account_id=member, organisation_id=org, incident_id=created.id, summary="  "
        )
    resolved = incidents.resolve(
        account_id=member, organisation_id=org, incident_id=created.id,
        summary="Provider recovered.",
    )
    assert resolved.status == "resolved" and resolved.resolution_summary == "Provider recovered."
    with pytest.raises(IncidentsConflict):
        incidents.add_note(
            account_id=member, organisation_id=org, incident_id=created.id, note="late note"
        )

    reopened = incidents.reopen(
        account_id=member, organisation_id=org, incident_id=created.id, reason="Regressed."
    )
    assert reopened.status == "investigating"
    assert reopened.resolved_at is None and reopened.resolution_summary is None
    activity = incidents.list_activity(
        account_id=viewer, organisation_id=org, incident_id=created.id
    )
    actions = [a.action for a in activity]
    assert actions[:2] == ["created", "acknowledged"]
    assert "reopened" in actions and "severity_changed" in actions
    reopen_row = next(a for a in activity if a.action == "reopened")
    assert "Provider recovered." in (reopen_row.note or "")

    incidents.resolve(
        account_id=member, organisation_id=org, incident_id=created.id,
        summary="Fixed for good.",
    )
    with pytest.raises(TenantAuthorizationError):
        incidents.close(account_id=member, organisation_id=org, incident_id=created.id)
    closed = incidents.close(
        account_id=owner, organisation_id=org, incident_id=created.id
    )
    assert closed.status == "closed" and closed.closed_at is not None
    assert closed.resolution_summary == "Fixed for good."

    page = incidents.list_incidents(account_id=viewer, organisation_id=org, search="CHECKOUT")
    assert page.total == 1 and page.active_total == 0
    assert audit_count(admin, org) >= 8


def test_permissions_tenant_isolation_and_reference_validation(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    incidents = IncidentsStore(factory)
    owner, member, viewer = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    org, members = seed_org(admin, {"owner": owner, "member": member, "viewer": viewer})
    outsider = uuid.uuid4()
    org_b, members_b = seed_org(admin, {"owner": outsider})
    service_a = make_service(services, owner, org, identifier="svc-a")
    service_b = make_service(services, outsider, org_b, identifier="svc-b")

    # Viewer cannot create; member of org A cannot use org B service/member ids.
    with pytest.raises(TenantAuthorizationError):
        incidents.create_incident(
            account_id=viewer, organisation_id=org, title="Viewer try", description=None,
            severity="low", service_id=service_a.id, site_id=None, asset_id=None,
            assignee_member_id=None,
        )
    with pytest.raises(IncidentsValidationError) as err:
        incidents.create_incident(
            account_id=member, organisation_id=org, title="Foreign service", description=None,
            severity="low", service_id=service_b.id, site_id=None, asset_id=None,
            assignee_member_id=None,
        )
    assert err.value.code == "invalid_service"
    with pytest.raises(IncidentsValidationError) as err:
        incidents.create_incident(
            account_id=member, organisation_id=org, title="Foreign assignee", description=None,
            severity="low", service_id=service_a.id, site_id=None, asset_id=None,
            assignee_member_id=members_b["owner"],
        )
    assert err.value.code == "invalid_assignee"
    with pytest.raises(IncidentsValidationError) as err:
        incidents.create_incident(
            account_id=member, organisation_id=org, title="Foreign asset", description=None,
            severity="low", service_id=service_a.id, site_id=None, asset_id=uuid.uuid4(),
            assignee_member_id=None,
        )
    assert err.value.code == "invalid_asset"

    mine = incidents.create_incident(
        account_id=member, organisation_id=org, title="Mine", description=None,
        severity="medium", service_id=service_a.id, site_id=None, asset_id=None,
        assignee_member_id=None,
    )
    second = incidents.create_incident(
        account_id=member, organisation_id=org, title="Second", description=None,
        severity="low", service_id=service_a.id, site_id=None, asset_id=None,
        assignee_member_id=None,
    )
    assert second.reference != mine.reference

    # Cross-tenant: the foreign incident is invisible from org B (404),
    # and a non-member selector is denied outright (403 via authorize).
    with pytest.raises(IncidentsNotFound):
        incidents.get_incident(account_id=outsider, organisation_id=org_b, incident_id=mine.id)
    with pytest.raises(TenantAuthorizationError):
        incidents.get_incident(account_id=outsider, organisation_id=org, incident_id=mine.id)
    with pytest.raises(IncidentsNotFound):
        incidents.get_incident(account_id=owner, organisation_id=org, incident_id=uuid.uuid4())
    assert incidents.list_incidents(account_id=outsider, organisation_id=org_b).total == 0

    unassigned = incidents.list_incidents(account_id=viewer, organisation_id=org, unassigned=True)
    assert unassigned.total == 2 and unassigned.unassigned_total == 2
    assert unassigned.active_total == 2


def test_monitoring_ingestion_creates_associates_and_never_auto_resolves(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    incidents = IncidentsStore(factory)
    owner = uuid.uuid4()
    org, _ = seed_org(admin, {"owner": owner})
    service = make_service(services, owner, org, identifier="monitored")
    created_source = services.create_source(
        account_id=owner, organisation_id=org, service_id=service.id, label="synthetic"
    )
    token = created_source.token
    now = datetime.now(UTC)

    def ingest(event_id: str, severity: str, minutes_ago: int = 1, message=None):
        return services.ingest_event(
            token=token, expected_service_id=service.id, source_event_id=event_id,
            event_type="alert", severity=severity,
            occurred_at=now - timedelta(minutes=minutes_ago), message=message, asset_id=None,
        )

    first = ingest("evt-1", "warning", message="latency high")
    page = incidents.list_incidents(account_id=owner, organisation_id=org)
    assert page.total == 1
    incident = page.items[0]
    assert incident.source == "monitoring"
    assert incident.severity == "high"  # warning maps to high
    assert incident.triggering_event_id == first.event.id
    assert incident.event_count == 1
    assert incident.creator_member_id is None

    # A second, worse alert associates with the same incident and escalates.
    ingest("evt-2", "critical", message="down")
    page = incidents.list_incidents(account_id=owner, organisation_id=org)
    assert page.total == 1
    assert page.items[0].severity == "critical"
    assert page.items[0].event_count == 2
    assert page.items[0].status == "open"

    # A healthy event is a recovery signal only: still open, now 3 events.
    ingest("evt-3", "ok")
    detail_events = incidents.list_incident_events(
        account_id=owner, organisation_id=org, incident_id=incident.id
    )
    assert len(detail_events) == 3
    current = incidents.get_incident(account_id=owner, organisation_id=org, incident_id=incident.id)
    assert current.status == "open"
    activity = incidents.list_activity(
        account_id=owner, organisation_id=org, incident_id=incident.id
    )
    actions = [a.action for a in activity]
    assert "monitoring_event_associated" in actions
    assert "monitoring_recovery_observed" in actions
    assert "severity_changed" in actions
    assert all(a.actor_member_id is None for a in activity)

    # Replay does not duplicate the incident or the association.
    replay = ingest("evt-2", "critical")
    assert replay.duplicate
    assert incidents.list_incidents(account_id=owner, organisation_id=org).total == 1

    # Manual create-from-event is idempotent too.
    record, created = incidents.create_incident_from_event(
        account_id=owner, organisation_id=org, service_id=service.id, event_id=first.event.id
    )
    assert not created and record.id == incident.id

    # After resolution, a fresh alert opens a NEW incident.
    incidents.resolve(
        account_id=owner, organisation_id=org, incident_id=incident.id,
        summary="Recovered manually.",
    )
    ingest("evt-4", "critical", message="down again")
    page = incidents.list_incidents(account_id=owner, organisation_id=org, status="open")
    assert page.total == 1
    assert page.items[0].id != incident.id
    assert audit_count(admin, org) >= 3


def test_create_from_ok_event_rejected_and_foreign_event_hidden(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    incidents = IncidentsStore(factory)
    owner = uuid.uuid4()
    org, _ = seed_org(admin, {"owner": owner})
    service = make_service(services, owner, org, identifier="okonly")
    source = services.create_source(
        account_id=owner, organisation_id=org, service_id=service.id, label="synthetic"
    )
    now = datetime.now(UTC)
    ok = services.ingest_event(
        token=source.token, expected_service_id=service.id, source_event_id="ok-1",
        event_type="heartbeat", severity="ok", occurred_at=now, message=None, asset_id=None,
    )
    # No incident was auto-created by the healthy event.
    assert incidents.list_incidents(account_id=owner, organisation_id=org).total == 0
    with pytest.raises(IncidentsValidationError) as err:
        incidents.create_incident_from_event(
            account_id=owner, organisation_id=org, service_id=service.id, event_id=ok.event.id
        )
    assert err.value.code == "event_not_incidentable"
    with pytest.raises(IncidentsNotFound):
        incidents.create_incident_from_event(
            account_id=owner, organisation_id=org, service_id=service.id, event_id=uuid.uuid4()
        )
