"""Opt-in Notifications & Reporting integration tests (MVP 2C).

Exercises the real stores as ``opspilot_app`` against a disposable migrated
database (migrations through 0016 applied). Seeding uses an admin connection
from ``INVENTORY_ADMIN_DATABASE_URL``.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.incidents_store import IncidentsStore
from opspilot_api.notifications_store import (
    NotificationsNotFound,
    NotificationsStore,
)
from opspilot_api.reports_store import ReportsStore, ReportsValidationError
from opspilot_api.services_store import ServicesStore
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

RUN_INTEGRATION = os.getenv("RUN_MVP2C_DATABASE_INTEGRATION") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_DATABASE_URL = os.getenv("INVENTORY_ADMIN_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="set RUN_MVP2C_DATABASE_INTEGRATION=1 to run MVP 2C database tests",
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


def seed_org(admin, roles):
    organisation_id = uuid.uuid4()
    suffix = uuid.uuid4().hex
    member_ids = {}
    with admin.begin() as connection:
        connection.execute(
            text("INSERT INTO organisations (id, slug, name) VALUES (:id,:slug,:name)"),
            {"id": organisation_id, "slug": f"m2c-{suffix}", "name": f"M2C {suffix}"},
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
                    "subject": f"m2c-{role}-{suffix}",
                    "email": f"{role}-{suffix}@example.invalid",
                    "display": f"M2C {role}",
                    "role": role,
                    "account": account_id,
                },
            )
    return organisation_id, member_ids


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


def test_notifications_generated_scoped_read_and_preferences(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    incidents = IncidentsStore(factory)
    notifications = NotificationsStore(factory)
    owner, member, viewer = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    org, members = seed_org(admin, {"owner": owner, "member": member, "viewer": viewer})
    service = make_service(services, owner, org)

    created = incidents.create_incident(
        account_id=member,
        organisation_id=org,
        title="Checkout down",
        description="Synthetic outage",
        severity="high",
        service_id=service.id,
        site_id=None,
        asset_id=None,
        assignee_member_id=members["viewer"],
    )

    # Owner (owner/admin audience) and assignee viewer are notified; actor is not.
    owner_page = notifications.list_notifications(account_id=owner, organisation_id=org)
    assert owner_page.total == 1
    assert owner_page.items[0].event_type == "incident_created"
    assert owner_page.items[0].incident_id == created.id

    viewer_page = notifications.list_notifications(account_id=viewer, organisation_id=org)
    assert viewer_page.total == 1

    member_page = notifications.list_notifications(account_id=member, organisation_id=org)
    assert member_page.total == 0

    # Cross-recipient mark-read is invisible (404), never leaks existence.
    with pytest.raises(NotificationsNotFound):
        notifications.mark_read(
            account_id=member,
            organisation_id=org,
            notification_id=owner_page.items[0].id,
        )

    read = notifications.mark_read(
        account_id=owner, organisation_id=org, notification_id=owner_page.items[0].id
    )
    assert read.read_at is not None
    after = notifications.list_notifications(account_id=owner, organisation_id=org)
    assert after.unread_total == 0

    # Assignment generates an assignments-category notification for the new assignee.
    incidents.assign(
        account_id=owner,
        organisation_id=org,
        incident_id=created.id,
        assignee_member_id=members["member"],
    )
    member_page = notifications.list_notifications(account_id=member, organisation_id=org)
    assert any(n.category == "assignments" for n in member_page.items)

    updated = notifications.mark_all_read(account_id=member, organisation_id=org)
    assert updated >= 1
    assert (
        notifications.list_notifications(account_id=member, organisation_id=org).unread_total == 0
    )

    # Preference suppression: owner disables incidents, new incident creates none.
    notifications.update_preferences(account_id=owner, organisation_id=org, incidents_enabled=False)
    prefs = notifications.get_preferences(account_id=owner, organisation_id=org)
    assert prefs.incidents_enabled is False
    before = notifications.list_notifications(account_id=owner, organisation_id=org).total
    incidents.create_incident(
        account_id=member,
        organisation_id=org,
        title="Second outage",
        description=None,
        severity="low",
        service_id=service.id,
        site_id=None,
        asset_id=None,
        assignee_member_id=None,
    )
    after_count = notifications.list_notifications(account_id=owner, organisation_id=org).total
    assert after_count == before

    # Dedupe: replaying the same notify key must not duplicate rows.
    with factory() as session, session.begin():
        from opspilot_api.notifications_store import notify

        # Mirror store transaction context: notify() runs inside the
        # caller's tenant-scoped transaction (defence-in-depth RLS GUCs).
        session.execute(
            text("SELECT set_config('app.tenant_id', :org, true)"),
            {"org": str(org)},
        )
        kwargs = dict(
            organisation_id=org,
            recipients=[members["viewer"]],
            category="incidents",
            event_type="incident_created",
            title="Replay check",
            message="dedupe",
            incident_id=created.id,
            service_id=service.id,
            dedupe_key=f"incident:{created.id}:created",
        )
        first = notify(session, **kwargs)
        second = notify(session, **kwargs)
    assert first == 0 and second == 0  # already created at incident creation

    # Outbox rows exist for the owner's first notification.
    with admin.connect() as connection:
        channels = connection.execute(
            text(
                "SELECT channel, status FROM notification_outbox "
                "WHERE organisation_id=:org ORDER BY channel"
            ),
            {"org": org},
        ).all()
    channel_names = {row[0] for row in channels}
    assert "in_app" in channel_names


def test_reports_summary_period_and_export(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    services = ServicesStore(factory)
    incidents = IncidentsStore(factory)
    reports = ReportsStore(factory)
    owner, member = uuid.uuid4(), uuid.uuid4()
    org, _members = seed_org(admin, {"owner": owner, "member": member})
    service = make_service(services, owner, org, identifier="reports-svc")

    created = incidents.create_incident(
        account_id=member,
        organisation_id=org,
        title="Reporting outage",
        description=None,
        severity="critical",
        service_id=service.id,
        site_id=None,
        asset_id=None,
        assignee_member_id=None,
    )
    incidents.resolve(
        account_id=member, organisation_id=org, incident_id=created.id, summary="Recovered."
    )

    now = datetime.now(UTC)
    summary = reports.summary(
        account_id=owner,
        organisation_id=org,
        period_from=now - timedelta(days=1),
        period_to=now + timedelta(minutes=1),
    )
    assert summary.services_total == 1
    # No monitoring events ingested in this test: service is unmonitored/unknown.
    assert summary.services_unmonitored == 1
    assert summary.incidents_created_in_period == 1
    assert summary.incidents_resolved_in_period == 1
    assert summary.avg_resolution_hours is not None
    assert summary.incidents_by_service_in_period[0].count == 1
    assert summary.trend and sum(t.created for t in summary.trend) == 1

    # Empty period: no creations counted.
    empty = reports.summary(
        account_id=owner,
        organisation_id=org,
        period_from=now - timedelta(days=30),
        period_to=now - timedelta(days=29),
    )
    assert empty.incidents_created_in_period == 0

    rows = reports.export_incidents(
        account_id=owner,
        organisation_id=org,
        period_from=now - timedelta(days=1),
        period_to=now + timedelta(minutes=1),
    )
    assert len(rows) == 1
    assert rows[0].reference == created.reference
    assert rows[0].resolution_hours is not None

    with pytest.raises(ReportsValidationError):
        reports.summary(
            account_id=owner,
            organisation_id=org,
            period_from=now,
            period_to=now - timedelta(days=1),
        )
    with pytest.raises(ReportsValidationError):
        reports.summary(account_id=owner, organisation_id=org, service_id=uuid.uuid4())


def test_cross_tenant_access_denied(engines) -> None:
    app_engine, admin = engines
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    notifications = NotificationsStore(factory)
    reports = ReportsStore(factory)
    outsider = uuid.uuid4()
    org_a, _ = seed_org(admin, {"owner": uuid.uuid4()})
    org_b, _ = seed_org(admin, {"owner": outsider})
    with pytest.raises(TenantAuthorizationError):
        notifications.list_notifications(account_id=outsider, organisation_id=org_a)
    with pytest.raises(TenantAuthorizationError):
        reports.summary(account_id=outsider, organisation_id=org_a)
    # Own tenant works and is empty.
    assert notifications.list_notifications(account_id=outsider, organisation_id=org_b).total == 0
