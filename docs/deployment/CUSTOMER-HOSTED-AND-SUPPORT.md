# Customer-hosted, dedicated and hybrid deployment with managed support

> **Deployment/support proposal only.** Customer-hosted, hybrid and managed-support modes are not current product capabilities.

- **Status:** `DESIGN ONLY`; no dedicated/on-premise/hybrid packaging or managed
  support capability is implemented.
- **Date:** 2026-12-02.
- **Related:** [ADR-009](../architecture/ADR-009-customer-hosted-and-managed-support.md),
  [Deployment architecture](DEPLOYMENT-ARCHITECTURE.md),
  [ADR-005](../architecture/ADR-005-identity-provider-and-session-boundary.md).

## Purpose

Central SaaS is the default. This document defines how the platform retains the
option to serve organisations that cannot use shared central hosting, without
creating customer-specific application forks and without hidden or permanent
access to customer infrastructure.

## Deployment modes

| Mode | Who operates | Isolation | Typical reason |
|---|---|---|---|
| Central SaaS | UTS | Logical tenant isolation in one environment | Default commercial model |
| Dedicated hosting | UTS | Isolated environment per customer | Contractual or scale isolation |
| On-premise | Customer (UTS-supported) | Customer-controlled infrastructure | Regulatory or network constraints |
| Hybrid | Shared | Local components + central platform via explicit interfaces | Local data/processing with central features |

All modes use the same container images, migration set, configuration contract
and security model. Differences are configuration and deployment packaging, not
application forks.

## Configuration contract

A single configuration contract applies across modes:

- environment-specific values with documented precedence;
- secrets from the environment or an approved secret store, never in images;
- the same migration set applied in ascending order;
- configurable object storage (S3-compatible or equivalent);
- configurable identity provider behind the existing boundary;
- FastAPI remains the authorization and tenant-resolution authority;
- PostgreSQL RLS remains defence in depth in every mode.

A customer-specific code fork is a last resort requiring an explicit,
time-bounded architecture decision. It is not the normal delivery mechanism.

## Hybrid trust boundary

Hybrid deployments must make trust explicit:

- local components authenticate to the central platform; they are not implicitly
  trusted;
- tenant identity is still derived from verified identity and membership;
- data flows are documented, minimised and encrypted in transit;
- local caches or stores must not silently become an alternate authorization
  authority;
- central features must degrade safely when the local component is unavailable.

## Managed support access (design)

Managed support is **optional**, customer-controlled and auditable. It is not a
backdoor.

### Grant lifecycle

1. UTS staff create a support request with target, scope, justification and time
   window.
2. A second UTS approver reviews the request (separation of duties).
3. The customer explicitly approves the grant.
4. An outbound-initiated session or broker connection is established.
5. Actions are constrained to the approved scope and recorded.
6. The grant expires automatically at the end of the window.
7. The customer can revoke immediately at any time.

### Required properties

- Outbound-initiated connectivity where technically possible.
- Customer-controlled activation and revocation.
- Time-limited, approved access; no standing access.
- Full audit: actor, target, action, timestamp, outcome, approval reference.
- Central health monitoring and diagnostics with customer visibility.
- Explicit customer approval for maintenance and sensitive actions.
- Least privilege and read-only by default.
- No unrestricted remote command execution.
- No hidden, permanent or shared support credentials.

### Suggested future data model (not a migration)

| Entity | Purpose |
|---|---|
| `support_grants` | Target, scope, requester, approver, customer approval, start/expiry, status. |
| `support_actions` | Audited actions tied to a grant and actor. |
| `support_sessions` | Outbound session metadata, heartbeat and revocation state. |

Any support API must use a `platform.*` permission, not a tenant permission, and
must be separately reviewed by Security and Privacy.

## Operational expectations

- Customer-hosted upgrades are versioned, reversible where practical and
  documented.
- Health/diagnostics collection is opt-in and respects customer policy.
- Backup and recovery responsibilities are documented per mode.
- UTS support never assumes unrestricted network reachability.
- Incident response distinguishes UTS-operated, customer-operated and hybrid
  responsibilities.

## Non-goals and non-claims

- No unrestricted remote shell/RCE.
- No hidden or permanent access.
- No assumption of inbound connectivity to customer networks.
- No customer-specific application fork as the normal model.
- No claim that dedicated, on-premise, hybrid or managed support is implemented.

## Acceptance criteria

- Reviewed support-grant schema, API and `platform.*` permission.
- Customer approval, expiry and immediate revocation tested.
- Outbound connectivity and scope enforcement independently reviewed.
- Every support action audited and exportable to the customer.
- No support path bypasses tenant isolation or FastAPI authorization.
- Security and Privacy approval for each deployment mode's data handling.
