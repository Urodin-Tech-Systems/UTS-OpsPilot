"""Composite worker processor tests for the email pipeline (MVP 3.3)."""

from __future__ import annotations

import uuid

from opspilot_api.email.store import ClaimedEmail
from opspilot_api.integrations_store import ClaimedDelivery
from opspilot_api.worker import BackgroundWorker, CompositeProcessor, WorkerConfig


class StubProcessor:
    def __init__(self, rows, outcomes):
        self.rows = rows
        self.outcomes = outcomes
        self.attempted = []
        self.released = []

    def claim_due_deliveries(self, *, organisation_id, worker_id, lease_seconds, limit):
        return [self.rows[organisation_id]] if organisation_id in self.rows else []

    def attempt_claimed(self, claimed):
        self.attempted.append(claimed)
        key = claimed.outbox_id if hasattr(claimed, "outbox_id") else claimed.delivery_id
        return self.outcomes.get(key, "delivered")

    def release_claimed(self, claimed, *, defer_seconds=0):
        self.released.append(claimed)
        return True


def _webhook_claim(org):
    return ClaimedDelivery(
        organisation_id=org,
        delivery_id=uuid.uuid4(),
        integration_id=uuid.uuid4(),
        event_type="incident.created",
        payload={},
        attempts=1,
        max_attempts=5,
        claim_token=uuid.uuid4(),
        integration_status="enabled",
        integration_config={},
        signing_secret_enc="enc",
    )


def _email_claim(org, *, outbox_id=None):
    return ClaimedEmail(
        organisation_id=org,
        outbox_id=outbox_id or uuid.uuid4(),
        category="invitation",
        recipient_email="alex@example.com",
        recipient_name="Alex",
        subject="Invite",
        html_body="<p>x</p>",
        text_body="x",
        attempts=1,
        max_attempts=5,
        claim_token=uuid.uuid4(),
        provider_id=None,
        provider_type="platform",
        sender_name="Acme",
        sender_address="ops@example.com",
        reply_to_address=None,
        routing_policy_id=None,
        fallback_provider_id=None,
        fallback_policy="fail",
        fallback_used=False,
    )


def test_composite_processor_routes_claims_to_owning_processor() -> None:
    org = uuid.uuid4()
    webhook = _webhook_claim(org)
    email = _email_claim(org)
    first = StubProcessor({org: webhook}, {})
    second = StubProcessor({org: email}, {email.outbox_id: "failed"})
    composite = CompositeProcessor([first, second])
    worker = BackgroundWorker(composite, lambda: [org], config=WorkerConfig())
    summary = worker.run_once()
    assert summary.claimed == 2
    assert summary.delivered == 1
    assert summary.failed == 1
    assert first.attempted == [webhook]
    assert second.attempted == [email]
    assert summary.tenants_failed == 0


def test_composite_release_routes_and_graceful_stop() -> None:
    org = uuid.uuid4()
    email = _email_claim(org)
    first = StubProcessor({}, {})
    second = StubProcessor({org: email}, {})
    composite = CompositeProcessor([first, second])
    assert composite.release_claimed(
        composite.claim_due_deliveries(
            organisation_id=org, worker_id="w", lease_seconds=60, limit=10
        )[0]
    ) is True
    assert second.released == [email]
    assert first.released == []
