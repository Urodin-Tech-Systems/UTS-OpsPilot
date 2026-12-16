"""Opt-in MVP 3.1 worker integration tests against real PostgreSQL.

Exercises the atomic claim/lease/fencing path in IntegrationsStore and
the BackgroundWorker as ``opspilot_app`` on a migrated database
(migrations through 0018). Seeding uses an admin connection.
"""
from __future__ import annotations

import json
import os
import threading
import uuid

import pytest
from cryptography.fernet import Fernet
from opspilot_api.integrations_store import IntegrationsStore
from opspilot_api.worker import BackgroundWorker, WorkerConfig
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

RUN_INTEGRATION = os.getenv("RUN_MVP31_DATABASE_INTEGRATION") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_DATABASE_URL = os.getenv("INVENTORY_ADMIN_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="set RUN_MVP31_DATABASE_INTEGRATION=1 to run MVP 3.1 database tests",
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
    app_engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=10, max_overflow=10)
    admin = create_engine(ADMIN_DATABASE_URL, pool_pre_ping=True)
    try:
        yield app_engine, admin
    finally:
        app_engine.dispose()
        admin.dispose()


def seed_tenant(app_engine, admin):
    """One org + owner + outbound integration; returns (org, owner_account, integration)."""
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    org = uuid.uuid4()
    owner = uuid.uuid4()
    suffix = uuid.uuid4().hex
    with admin.begin() as c:
        c.execute(
            text("INSERT INTO organisations (id, slug, name) VALUES (:id,:slug,:name)"),
            {"id": org, "slug": f"m31-{suffix}", "name": f"M31 {suffix}"},
        )
        c.execute(
            text(
                "INSERT INTO auth.accounts (id, status) VALUES (:id,'active') "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": owner},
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
                "s": f"m31-{suffix}",
                "e": f"m31-{suffix}@example.invalid",
                "n": "M31",
                "a": owner,
            },
        )
    store = IntegrationsStore(factory)
    created = store.create_integration(
        account_id=owner,
        organisation_id=org,
        name="Outbound",
        description="",
        type="outbound_webhook",
        config={"url": "https://example.com/hooks/opspilot", "events": ["incident.created"]},
    )
    return org, owner, created.record.id


def enqueue(admin, org, integration_id, *, max_attempts=5, dedupe=None):
    did = uuid.uuid4()
    with admin.begin() as c:
        c.execute(
            text(
                "INSERT INTO outbound_deliveries (id, organisation_id, integration_id, "
                "event_type, payload, dedupe_key, max_attempts) VALUES "
                "(:id,:org,:iid,'incident.created',CAST(:p AS jsonb),:d,:m)"
            ),
            {
                "id": did,
                "org": org,
                "iid": integration_id,
                "p": json.dumps({"event_type": "incident.created", "n": 1}),
                "d": dedupe or f"incident.created:{did}",
                "m": max_attempts,
            },
        )
    return did


def delivery_row(admin, org, did):
    with admin.connect() as c:
        return (
            c.execute(
                text(
                    "SELECT status, attempts, max_attempts, claimed_by, claim_token, "
                    "lease_expires_at, last_error, last_response_status, delivered_at, "
                    "next_attempt_at FROM outbound_deliveries "
                    "WHERE organisation_id=:org AND id=:did"
                ),
                {"org": org, "did": did},
            )
            .mappings()
            .one()
        )


def test_claim_is_exclusive_and_attempt_delivers(engines):
    app_engine, admin = engines
    org, _owner, iid = seed_tenant(app_engine, admin)
    did = enqueue(admin, org, iid)
    calls = []

    def http(url, body, headers):
        calls.append((url, headers))
        return 200

    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    store = IntegrationsStore(factory, http_post=http)
    claimed = store.claim_due_deliveries(
        organisation_id=org, worker_id="w1", lease_seconds=60, limit=10
    )
    assert len(claimed) == 1 and claimed[0].attempts == 1
    row = delivery_row(admin, org, did)
    assert row["status"] == "processing" and row["claimed_by"] == "w1" and row["claim_token"]
    # A concurrent worker cannot claim the same row while the lease is live.
    assert store.claim_due_deliveries(organisation_id=org, worker_id="w2", limit=10) == []
    assert store.attempt_claimed(claimed[0]) == "delivered"
    assert len(calls) == 1 and "X-OpsPilot-Signature" in calls[0][1]
    row = delivery_row(admin, org, did)
    assert row["status"] == "delivered" and row["claim_token"] is None and row["delivered_at"]
    assert store.claim_due_deliveries(organisation_id=org, worker_id="w2", limit=10) == []


def test_expired_lease_recovery_and_fencing(engines):
    app_engine, admin = engines
    org, _owner, iid = seed_tenant(app_engine, admin)
    did = enqueue(admin, org, iid)
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    calls = []

    def http(url, body, headers):
        calls.append(url)
        return 200

    store = IntegrationsStore(factory, http_post=http)
    first = store.claim_due_deliveries(organisation_id=org, worker_id="crashed", limit=10)[0]
    # Simulate the crashed worker: lease expires with no finish.
    with admin.begin() as c:
        c.execute(
            text(
                "UPDATE outbound_deliveries "
                "SET lease_expires_at=now()-interval '1 second' WHERE id=:did"
            ),
            {"did": did},
        )
    second = store.claim_due_deliveries(organisation_id=org, worker_id="w2", limit=10)
    assert len(second) == 1 and second[0].attempts == 2
    assert second[0].claim_token != first.claim_token
    # The stale holder's finish is fenced out.
    assert store.attempt_claimed(first) == "lost_lease"
    row = delivery_row(admin, org, did)
    assert row["status"] == "processing" and row["claim_token"] == second[0].claim_token
    # The current holder delivers exactly once more (at-least-once total).
    assert store.attempt_claimed(second[0]) == "delivered"
    assert delivery_row(admin, org, did)["status"] == "delivered"


def test_retry_exhaustion_dead_letters(engines):
    app_engine, admin = engines
    org, _owner, iid = seed_tenant(app_engine, admin)
    did = enqueue(admin, org, iid, max_attempts=2)
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    store = IntegrationsStore(factory, http_post=lambda u, b, h: 500)
    c1 = store.claim_due_deliveries(organisation_id=org, worker_id="w", limit=10)[0]
    assert store.attempt_claimed(c1) == "failed"
    row = delivery_row(admin, org, did)
    assert row["attempts"] == 1 and row["last_response_status"] == 500
    assert row["lease_expires_at"] is None and row["claim_token"] is None
    assert row["next_attempt_at"] is not None
    with admin.begin() as c:
        c.execute(
            text("UPDATE outbound_deliveries SET next_attempt_at=now() WHERE id=:did"),
            {"did": did},
        )
    c2 = store.claim_due_deliveries(organisation_id=org, worker_id="w", limit=10)[0]
    assert store.attempt_claimed(c2) == "dead"
    row = delivery_row(admin, org, did)
    assert row["status"] == "dead" and row["attempts"] == 2
    assert store.claim_due_deliveries(organisation_id=org, worker_id="w", limit=10) == []


def test_permanent_failures_dead_letter_without_retry(engines):
    app_engine, admin = engines
    org, _owner, iid = seed_tenant(app_engine, admin)
    did = enqueue(admin, org, iid)
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    store = IntegrationsStore(factory, http_post=lambda u, b, h: 400)
    claimed = store.claim_due_deliveries(organisation_id=org, worker_id="w", limit=10)[0]
    assert store.attempt_claimed(claimed) == "dead"
    assert delivery_row(admin, org, did)["status"] == "dead"


def test_unsafe_destination_revalidated_at_delivery(engines):
    app_engine, admin = engines
    org, _owner, iid = seed_tenant(app_engine, admin)
    did = enqueue(admin, org, iid)
    # Destination turned hostile after configuration (SSRF re-check).
    with admin.begin() as c:
        c.execute(
            text(
                "UPDATE integrations SET config="
                "'{\"url\":\"https://127.0.0.1/hook\","
                "\"events\":[\"incident.created\"]}'::jsonb WHERE id=:iid"
            ),
            {"iid": iid},
        )
    calls = []
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    store = IntegrationsStore(factory, http_post=lambda u, b, h: calls.append(u) or 200)
    claimed = store.claim_due_deliveries(organisation_id=org, worker_id="w", limit=10)[0]
    assert store.attempt_claimed(claimed) == "dead"
    row = delivery_row(admin, org, did)
    assert row["status"] == "dead" and row["last_error"] == "unsafe_destination"
    assert calls == []


def test_concurrent_workers_claim_disjoint_sets(engines):
    app_engine, admin = engines
    org, _owner, iid = seed_tenant(app_engine, admin)
    ids = [enqueue(admin, org, iid) for _ in range(10)]
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    store = IntegrationsStore(factory, http_post=lambda u, b, h: 200)
    barrier = threading.Barrier(2)
    results: dict[str, set] = {}

    def run_claim(name):
        barrier.wait(timeout=10)
        rows = store.claim_due_deliveries(organisation_id=org, worker_id=name, limit=10)
        results[name] = {r.delivery_id for r in rows}

    threads = [threading.Thread(target=run_claim, args=(n,)) for n in ("wa", "wb")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    claimed_all = results.get("wa", set()) | results.get("wb", set())
    assert claimed_all == set(ids)
    assert results.get("wa", set()) & results.get("wb", set()) == set()


def test_worker_processes_multiple_tenants_and_releases_on_stop(engines):
    app_engine, admin = engines
    org_a, _oa, iid_a = seed_tenant(app_engine, admin)
    org_b, _ob, iid_b = seed_tenant(app_engine, admin)
    did_a = enqueue(admin, org_a, iid_a)
    did_b = enqueue(admin, org_b, iid_b)
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    store = IntegrationsStore(factory, http_post=lambda u, b, h: 200)
    worker = BackgroundWorker(
        store,
        lambda: [org_a, org_b],
        config=WorkerConfig(concurrency=2, batch_size=10),
        worker_id="test-w",
    )
    summary = worker.run_once()
    assert summary.delivered == 2 and summary.tenants_failed == 0
    assert delivery_row(admin, org_a, did_a)["status"] == "delivered"
    assert delivery_row(admin, org_b, did_b)["status"] == "delivered"
    # Graceful stop before an attempt: claim released uncounted.
    did_c = enqueue(admin, org_a, iid_a)
    claimed = store.claim_due_deliveries(organisation_id=org_a, worker_id="test-w", limit=10)[0]
    worker.request_stop()
    assert worker._attempt_one(claimed) == "released"
    row = delivery_row(admin, org_a, did_c)
    assert row["status"] == "pending" and row["attempts"] == 0 and row["claim_token"] is None


def test_disabled_integration_defers_without_counting_attempt(engines):
    app_engine, admin = engines
    org, _owner, iid = seed_tenant(app_engine, admin)
    did = enqueue(admin, org, iid)
    with admin.begin() as c:
        c.execute(text("UPDATE integrations SET status='disabled' WHERE id=:iid"), {"iid": iid})
    calls = []
    factory = sessionmaker(bind=app_engine, expire_on_commit=False)
    store = IntegrationsStore(factory, http_post=lambda u, b, h: calls.append(u) or 200)
    claimed = store.claim_due_deliveries(organisation_id=org, worker_id="w", limit=10)[0]
    assert store.attempt_claimed(claimed) == "failed"
    row = delivery_row(admin, org, did)
    assert row["attempts"] == 0 and row["status"] == "pending" and calls == []
    assert row["next_attempt_at"] is not None
