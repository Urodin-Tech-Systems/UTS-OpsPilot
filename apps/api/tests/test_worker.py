"""MVP 3.1 background worker unit tests (no database)."""
from __future__ import annotations

import threading
import time
import uuid

import pytest
from opspilot_api.integrations_store import (
    ClaimedDelivery,
    classify_http_outcome,
    compute_backoff_seconds,
)
from opspilot_api.worker import BackgroundWorker, WorkerConfig


def _claimed(org: uuid.UUID, n: int = 0) -> ClaimedDelivery:
    return ClaimedDelivery(
        organisation_id=org,
        delivery_id=uuid.uuid4(),
        integration_id=uuid.uuid4(),
        event_type="incident.created",
        payload={"event_type": "incident.created"},
        attempts=1,
        max_attempts=5,
        claim_token=uuid.uuid4(),
        integration_status="enabled",
        integration_config={"url": "https://example.com/hook"},
        signing_secret_enc="enc",
    )


class FakeProcessor:
    def __init__(self, by_org, *, fail_orgs=(), delay=0.0):
        self.by_org = {k: list(v) for k, v in by_org.items()}
        self.fail_orgs = set(fail_orgs)
        self.delay = delay
        self.attempted: list[ClaimedDelivery] = []
        self.released: list[ClaimedDelivery] = []
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()

    def claim_due_deliveries(self, *, organisation_id, worker_id, lease_seconds, limit):
        if organisation_id in self.fail_orgs:
            raise RuntimeError("tenant database unavailable: secret-password-x")
        rows = self.by_org.get(organisation_id, [])[:limit]
        self.by_org[organisation_id] = self.by_org.get(organisation_id, [])[len(rows):]
        return rows

    def attempt_claimed(self, claimed):
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                time.sleep(self.delay)
            self.attempted.append(claimed)
            return "delivered"
        finally:
            with self.lock:
                self.active -= 1

    def release_claimed(self, claimed, *, defer_seconds=0):
        self.released.append(claimed)
        return True


def test_worker_processes_multiple_tenants():
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    proc = FakeProcessor({org_a: [_claimed(org_a)], org_b: [_claimed(org_b), _claimed(org_b)]})
    worker = BackgroundWorker(proc, lambda: [org_a, org_b], config=WorkerConfig(concurrency=2))
    summary = worker.run_once()
    assert summary.tenants_seen == 2
    assert summary.delivered == 3
    assert summary.tenants_failed == 0
    assert worker.status()["delivered"] == 3


def test_one_tenant_failure_does_not_stop_others():
    org_bad, org_ok = uuid.uuid4(), uuid.uuid4()
    proc = FakeProcessor({org_ok: [_claimed(org_ok)]}, fail_orgs={org_bad})
    worker = BackgroundWorker(proc, lambda: [org_bad, org_ok], config=WorkerConfig())
    summary = worker.run_once()
    assert summary.tenants_failed == 1
    assert summary.delivered == 1


def test_discovery_failure_is_reported_not_raised():
    def boom():
        raise RuntimeError("control plane down")

    worker = BackgroundWorker(FakeProcessor({}), boom, config=WorkerConfig())
    summary = worker.run_once()
    assert summary.discovery_failed is True
    assert worker.status()["discovery_failures"] == 1


def test_concurrency_is_bounded():
    org = uuid.uuid4()
    proc = FakeProcessor({org: [_claimed(org) for _ in range(6)]}, delay=0.05)
    worker = BackgroundWorker(proc, lambda: [org], config=WorkerConfig(concurrency=2))
    summary = worker.run_once()
    assert summary.delivered == 6
    assert proc.max_active <= 2


def test_graceful_stop_releases_queued_claims_uncounted():
    org = uuid.uuid4()
    claimed = _claimed(org)
    proc = FakeProcessor({org: [claimed]})
    worker = BackgroundWorker(proc, lambda: [org], config=WorkerConfig())
    worker.request_stop()
    assert worker._attempt_one(claimed) == "released"
    assert proc.released == [claimed]
    assert proc.attempted == []
    # Run loop must not start new polls once stopped.
    assert worker.run() == 0


def test_health_file_written_atomically(tmp_path):
    org = uuid.uuid4()
    proc = FakeProcessor({org: [_claimed(org)]})
    health = tmp_path / "health.json"
    worker = BackgroundWorker(
        proc, lambda: [org], config=WorkerConfig(health_file=str(health), poll_interval_seconds=0.5)
    )
    worker.run(max_polls=1)
    assert health.exists()
    assert not (tmp_path / "health.json.tmp").exists()
    import json

    data = json.loads(health.read_text(encoding="utf-8"))
    assert data["delivered"] == 1
    assert data["status"] == "stopped"


def test_worker_config_bounds():
    with pytest.raises(ValueError):
        WorkerConfig(concurrency=0)
    with pytest.raises(ValueError):
        WorkerConfig(batch_size=1000)
    with pytest.raises(ValueError):
        WorkerConfig(lease_seconds=1)


def test_backoff_is_bounded_and_grows():
    assert compute_backoff_seconds(1, jitter=0) == 30
    assert compute_backoff_seconds(2, jitter=0) == 60
    assert compute_backoff_seconds(3, jitter=0) == 120
    assert compute_backoff_seconds(50, jitter=0) == 3600
    jittered = compute_backoff_seconds(2)
    assert 60 <= jittered <= 72


@pytest.mark.parametrize(
    "status,delivered,permanent",
    [
        (200, True, False),
        (204, True, False),
        (301, False, True),
        (400, False, True),
        (404, False, True),
        (408, False, False),
        (429, False, False),
        (500, False, False),
        (503, False, False),
    ],
)
def test_classify_http_outcome(status, delivered, permanent):
    got_delivered, _error, got_permanent = classify_http_outcome(status)
    assert got_delivered is delivered
    assert got_permanent is permanent
