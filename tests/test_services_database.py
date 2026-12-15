"""Opt-in Services/Monitoring store integration tests (MVP 2A).

Exercises the real ``ServicesStore`` SQL as ``opspilot_app`` against a
disposable migrated database (migration 0014 applied). Seeding uses an
admin connection from ``INVENTORY_ADMIN_DATABASE_URL`` (same convention as
the inventory suite); the store itself never runs as superuser.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.services_store import (
    IngestionAuthError,
    ServicesStore,
    ServicesValidationError,
)
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

RUN_INTEGRATION = os.getenv("RUN_SERVICES_DATABASE_INTEGRATION") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_DATABASE_URL = os.getenv("INVENTORY_ADMIN_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="set RUN_SERVICES_DATABASE_INTEGRATION=1 to run services database tests",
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
            {"id": organisation_id, "slug": f"svc-{suffix}", "name": f"Svc {suffix}"},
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
                    "mid": member_id, "org": organisation_id,
                    "subject": f"svc-{role}-{suffix}", "email": f"{role}-{suffix}@example.invalid",
                    "display": f"Svc {role}", "role": role, "account": account_id,
                },
            )
    return organisation_id, member_ids


def audit_count(admin, organisation_id: uuid.UUID) -> int:
    with admin.connect() as connection:
        return connection.execute(
            text("SELECT count(*) FROM audit_events WHERE organisation_id=:org"),
            {"org": organisation_id},
        ).scalar_one()


def test_service_lifecycle_permissions_tenant_isolation_and_audit(engines) -> None:
    app_engine, admin = engines
    store = ServicesStore(sessionmaker(bind=app_engine, expire_on_commit=False))
    owner, member, viewer = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    org_a, members_a = seed_org(admin, {"owner": owner, "member": member, "viewer": viewer})
    outsider = uuid.uuid4()
    org_b, _ = seed_org(admin, {"owner": outsider})

    # Site + asset in org A via admin (inventory suites cover those stores).
    site_id, asset_id = uuid.uuid4(), uuid.uuid4()
    with admin.begin() as connection:
        connection.execute(
            text("INSERT INTO sites (id, organisation_id, name) VALUES (:id,:org,'Svc Site')"),
            {"id": site_id, "org": org_a},
        )
        connection.execute(
            text(
                "INSERT INTO assets (id, organisation_id, site_id, name, "
                "asset_type) VALUES (:id,:org,:site,'Svc Asset','server')"
            ),
            {"id": asset_id, "org": org_a, "site": site_id},
        )
        # Foreign site in org B must be rejected as a primary site for org A.
        foreign_site = uuid.uuid4()
        connection.execute(
            text("INSERT INTO sites (id, organisation_id, name) VALUES (:id,:org,'Foreign Site')"),
            {"id": foreign_site, "org": org_b},
        )

    service = store.create_service(
        account_id=owner, organisation_id=org_a, identifier="payments-api",
        name="Payments API", description=None, category="payments",
        environment="production", criticality="high",
        owner_member_id=members_a["member"], primary_site_id=site_id,
        asset_ids=[asset_id],
    )
    assert service.health_status == "unknown"  # never healthy-by-absence
    assert service.asset_ids == (asset_id,)
    assert service.owner_label == "Svc member"

    with pytest.raises(ServicesValidationError) as err:
        store.create_service(
            account_id=owner, organisation_id=org_a, identifier="foreign-ref",
            name="Foreign", description=None, category="x", environment="production",
            criticality="low", owner_member_id=None, primary_site_id=foreign_site,
            asset_ids=[],
        )
    assert err.value.code == "invalid_site"

    # Viewer is read-only; member can write but not archive.
    with pytest.raises(TenantAuthorizationError):
        store.create_service(
            account_id=viewer, organisation_id=org_a, identifier="viewer-svc",
            name="Viewer Svc", description=None, category="x", environment="staging",
            criticality="low", owner_member_id=None, primary_site_id=None, asset_ids=[],
        )
    with pytest.raises(TenantAuthorizationError):
        store.archive_service(account_id=member, organisation_id=org_a, service_id=service.id)

    # Cross-tenant reads are invisible.
    with pytest.raises(TenantAuthorizationError):
        store.get_service(account_id=owner, organisation_id=org_b, service_id=service.id)
    outsider_view = store.list_services(account_id=outsider, organisation_id=org_b)
    assert outsider_view.total == 0

    listed = store.list_services(account_id=viewer, organisation_id=org_a, search="PAYMENTS")
    assert listed.total == 1

    assert audit_count(admin, org_a) >= 1
    assert audit_count(admin, org_b) == 0


def test_ingestion_idempotency_health_transitions_and_revocation(engines) -> None:
    app_engine, admin = engines
    store = ServicesStore(sessionmaker(bind=app_engine, expire_on_commit=False))
    owner = uuid.uuid4()
    org, _ = seed_org(admin, {"owner": owner})
    other_owner = uuid.uuid4()
    org_other, _ = seed_org(admin, {"owner": other_owner})

    service = store.create_service(
        account_id=owner, organisation_id=org, identifier="checkout",
        name="Checkout", description=None, category="commerce",
        environment="production", criticality="critical",
        owner_member_id=None, primary_site_id=None, asset_ids=[],
    )
    created = store.create_source(
        account_id=owner, organisation_id=org, service_id=service.id, label="synthetic"
    )
    token = created.token
    assert token.startswith("opspilot_ing_")

    now = datetime.now(UTC)
    first = store.ingest_event(
        token=token, expected_service_id=service.id, source_event_id="evt-1",
        event_type="alert", severity="warning", occurred_at=now - timedelta(minutes=1),
        message="latency", asset_id=None,
    )
    assert not first.duplicate
    # Replay of the same source_event_id is idempotent: same row, no duplicate.
    replay = store.ingest_event(
        token=token, expected_service_id=service.id, source_event_id="evt-1",
        event_type="alert", severity="critical", occurred_at=now,
        message="replayed with different severity", asset_id=None,
    )
    assert replay.duplicate and replay.event.id == first.event.id
    assert replay.event.severity == "warning"

    current = store.get_service(account_id=owner, organisation_id=org, service_id=service.id)
    assert current.health_status == "degraded"
    assert current.event_count == 1

    # Out-of-order older ok event must not overwrite newer severity by
    # occurred_at ordering: health stays degraded.
    store.ingest_event(
        token=token, expected_service_id=service.id, source_event_id="evt-old-ok",
        event_type="heartbeat", severity="ok", occurred_at=now - timedelta(minutes=10),
        message=None, asset_id=None,
    )
    current = store.get_service(account_id=owner, organisation_id=org, service_id=service.id)
    assert current.health_status == "degraded"

    # Newer ok event restores healthy.
    store.ingest_event(
        token=token, expected_service_id=service.id, source_event_id="evt-2",
        event_type="status_change", severity="ok", occurred_at=now,
        message=None, asset_id=None,
    )
    current = store.get_service(account_id=owner, organisation_id=org, service_id=service.id)
    assert current.health_status == "healthy"

    # Token for this service cannot be used against another service id.
    with pytest.raises(IngestionAuthError):
        store.ingest_event(
            token=token, expected_service_id=uuid.uuid4(), source_event_id="evt-x",
            event_type="alert", severity="critical", occurred_at=now,
            message=None, asset_id=None,
        )
    # Unknown token rejected; no org id supplied anywhere in ingestion.
    with pytest.raises(IngestionAuthError):
        store.ingest_event(
            token="opspilot_ing_unknown", expected_service_id=service.id,
            source_event_id="evt-y", event_type="alert", severity="ok",
            occurred_at=now, message=None, asset_id=None,
        )
    # Future-dated events beyond skew are malformed.
    with pytest.raises(ServicesValidationError):
        store.ingest_event(
            token=token, expected_service_id=service.id, source_event_id="evt-future",
            event_type="alert", severity="ok", occurred_at=now + timedelta(hours=1),
            message=None, asset_id=None,
        )

    # Stale: latest event occurred 2h ago -> stale, last severity preserved.
    store.ingest_event(
        token=token, expected_service_id=service.id, source_event_id="evt-stale",
        event_type="heartbeat", severity="critical",
        occurred_at=datetime.now(UTC) - timedelta(hours=2), message=None, asset_id=None,
    )
    # occurred_at ordering: the newer 'healthy' event still wins; make the
    # stale check meaningful by ageing all events via admin update.
    with admin.begin() as connection:
        connection.execute(
            text(
                "UPDATE monitoring_events SET occurred_at = occurred_at "
                "- interval '3 hours' WHERE organisation_id=:org"
            ),
            {"org": org},
        )
    current = store.get_service(account_id=owner, organisation_id=org, service_id=service.id)
    assert current.health_status == "stale"
    assert current.last_severity == "ok"

    # Revocation blocks further ingestion with the old token; rotation
    # issues a new token and the old one stops working.
    rotated = store.rotate_source(
        account_id=owner, organisation_id=org, service_id=service.id, source_id=created.source.id
    )
    with pytest.raises(IngestionAuthError):
        store.ingest_event(
            token=token, expected_service_id=service.id, source_event_id="evt-after-rotate",
            event_type="alert", severity="ok", occurred_at=datetime.now(UTC),
            message=None, asset_id=None,
        )
    ok = store.ingest_event(
        token=rotated.token, expected_service_id=service.id, source_event_id="evt-after-rotate",
        event_type="heartbeat", severity="ok", occurred_at=datetime.now(UTC),
        message=None, asset_id=None,
    )
    assert not ok.duplicate
    store.revoke_source(
        account_id=owner, organisation_id=org, service_id=service.id, source_id=created.source.id
    )
    with pytest.raises(IngestionAuthError):
        store.ingest_event(
            token=rotated.token, expected_service_id=service.id, source_event_id="evt-revoked",
            event_type="alert", severity="ok", occurred_at=datetime.now(UTC),
            message=None, asset_id=None,
        )

    # Audit rows are tenant-scoped and attributable.
    assert audit_count(admin, org) >= 4
    assert audit_count(admin, org_other) == 0


def test_archived_service_rejects_ingestion_and_cannot_be_edited(engines) -> None:
    app_engine, admin = engines
    store = ServicesStore(sessionmaker(bind=app_engine, expire_on_commit=False))
    owner = uuid.uuid4()
    org, _ = seed_org(admin, {"owner": owner})
    service = store.create_service(
        account_id=owner, organisation_id=org, identifier="legacy-svc",
        name="Legacy", description=None, category="legacy", environment="development",
        criticality="low", owner_member_id=None, primary_site_id=None, asset_ids=[],
    )
    created = store.create_source(
        account_id=owner, organisation_id=org, service_id=service.id, label="synthetic"
    )
    store.archive_service(account_id=owner, organisation_id=org, service_id=service.id)
    with pytest.raises(IngestionAuthError):
        store.ingest_event(
            token=created.token, expected_service_id=service.id, source_event_id="e1",
            event_type="alert", severity="ok", occurred_at=datetime.now(UTC),
            message=None, asset_id=None,
        )
    with pytest.raises(Exception) as err:
        store.update_service(
            account_id=owner, organisation_id=org, service_id=service.id, name="Renamed"
        )
    assert getattr(err.value, "code", None) == "record_archived"
