# Notifications and operational reporting

**Status:** Implemented in MVP 2 and extended through MVP 3 email administration and worker processing.

## Notification triggers

In-app notifications are generated from tenant-scoped incident and service-health lifecycle events. Replayed events are deduplicated. Routine healthy heartbeats and unchanged events do not generate noise.

Notification preferences are per user and organisation. Users can manage their own preferences; notification reads are scoped to the authenticated member.

## Delivery

The notification model supports in-app delivery and email outbox records. Email now uses the shared provider registry, sender routing, delivery history and worker pipeline. A controlled live platform SMTP adapter message reached the recipient's inbox. That does not yet prove a live message through the complete outbox-to-worker path or a production sender domain.

The worker handles supported email and scheduled-report jobs using bounded claims and retries. See [worker runbook](../operations/RUNBOOK-004-background-worker.md) and [email provider setup](../operations/EMAIL-PROVIDER-SETUP.md).

## Reporting

Operational reporting separates current-state measures from period-based incident trends. CSV export is bounded and protects against spreadsheet formula injection. Tenant and permission checks are enforced by the API.

## Boundaries

- In-app notifications are available without an external mail provider.
- Email routing must be configured and verified; missing provider configuration is not reported as successful delivery.
- Provider quotas and inbox placement depend on the selected provider and sender domain.
- Reports are operational summaries, not a full accounting or business-intelligence system.
