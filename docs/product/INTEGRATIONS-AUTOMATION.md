# Integrations and automation

**Status:** Implemented in MVP 2 and extended in MVP 3 with the independent background worker. This document describes the current bounded integration model.

## Integration registry

Integrations are organisation-scoped. Operators can configure inbound/outbound webhook integrations, enable or disable them, rotate secrets and review delivery history. Secrets are shown only at creation/rotation and are not returned by list/detail operations. Sensitive changes are audited.

## Inbound events

The inbound webhook endpoint authenticates the integration token and resolves the tenant server-side. Optional HMAC signatures can provide an additional check. Payloads are size-limited, normalised and deduplicated. Unsupported event types are rejected; the endpoint is not exposed through the browser proxy.

## Outbound delivery

Events are placed in a transactional outbox as part of the originating tenant operation. Deliveries are signed, use bounded retries, reject redirects and apply SSRF destination checks at configuration and delivery time.

The MVP 3 worker now processes due outbound deliveries without requiring an operator to click the process-due action. It uses database-backed claims, leases and fencing tokens. Delivery is at-least-once: a receiver may see a retry if the worker loses its lease after the receiver accepted the request. Receivers should deduplicate using the delivery identifier.

## Automation

Automation rules use a supported event trigger, optional conditions and a limited action set such as creating an incident or notifying administrators. Execution is deduplicated. Automation does not execute arbitrary shell, SQL, code or unrestricted HTTP requests.

## Security and limitations

- Generic webhook support is implemented; this is not a catalogue of native integrations with third-party monitoring products.
- Destination validation includes SSRF protections. DNS rebinding between validation and connection remains a documented residual risk.
- Worker delivery is not exactly-once.
- Production throughput, alerting and provider reliability have not been qualified.
- Autonomous production remediation is outside the product scope.

See [RUNBOOK-004](../operations/RUNBOOK-004-background-worker.md) for worker operation and [MVP scope](MVP-SCOPE.md) for the next milestone.
