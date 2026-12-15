# ADR-009: Customer-hosted, dedicated and hybrid deployments with managed support

- **Status:** `ACCEPTED DIRECTION`; implementation `NOT IMPLEMENTED`.
- **Date:** 2026-12-02.
- **Decision owner:** Managing Director (commercial options), engineering
  (architecture and security).
- **Related:** [ADR-008](ADR-008-central-hosting-and-geographic-resilience.md),
  [ADR-005](ADR-005-identity-provider-and-session-boundary.md),
  [Managed support access](../deployment/CUSTOMER-HOSTED-AND-SUPPORT.md).

## Context

Central SaaS is the default operating model. Some customer organisations cannot
use shared central hosting for contractual, regulatory or network reasons. The
product must retain the option to support those organisations without forking
the application per customer.

UTS also needs an optional, customer-controlled support capability for
customer-hosted environments. That capability must never become unrestricted,
hidden or permanent access to customer infrastructure.

## Deployment modes

| Mode | Description | Default? | Tenant model |
|---|---|---|---|
| Central SaaS | Multiple organisations on the shared UTS platform | Yes | Logical tenant isolation in one environment |
| Dedicated hosting | An isolated environment managed by UTS for one customer | Exception | One or more isolated databases/environments |
| On-premise | Deployment on customer-controlled infrastructure | Exception | Customer-operated, UTS-supported |
| Hybrid | Local components communicate securely with the central platform | Exception | Split responsibilities, explicit trust boundary |

All modes use the same application modules and service boundaries. Customer
differences must be configuration and deployment packaging, not application
forks.

## Decision

1. Keep central SaaS as the default and the primary engineering target.
2. Package the platform so dedicated/on-premise deployments reuse the same
   container images, migrations, configuration contract and security model.
3. Support hybrid only through explicit, documented, secure interfaces; do not
   let local components silently become trusted platform components.
4. Provide an **optional UTS-managed support capability** with these mandatory
   properties:
   - outbound-initiated connectivity from the customer environment where
     technically possible;
   - customer-controlled activation and revocation;
   - time-limited, approved access grants;
   - full audit of support and administrative actions;
   - central health monitoring and diagnostics;
   - explicit customer approval for maintenance and sensitive actions.
5. Never implement unrestricted remote command execution, permanent backdoors or
   hidden access. Support access is a governed capability, not a product
   convenience.

## Deployment contract requirements

- One configuration contract across modes, with environment-specific values and
  a documented precedence order.
- Secrets supplied by the deployment environment or an approved secret store;
  never baked into images or committed.
- The same migration set is applied in every mode; no customer-specific schema
  forks.
- Object storage is configurable (S3-compatible or equivalent) so uploads and
  reports do not depend on a single server's local disk.
- Identity provider selection remains configuration; local OpsPilot
  authorization remains authoritative after federation.
- Tenant isolation, RLS, audit and least privilege apply in every mode.
- Health, structured logs and metrics are available centrally where the customer
  permits it.

## Managed support access model (design only)

A future support grant should include:

| Field | Purpose |
|---|---|
| Grant ID | Stable identifier for audit and revocation. |
| Customer organisation / environment | The exact target; no wildcard estates. |
| Requested scope | Read-only diagnostics vs. specific maintenance actions. |
| Justification | Business/incident reason recorded by UTS staff. |
| Requested by / approved by | Separation of duties. |
| Customer approval | Explicit and recorded. |
| Start / expiry | Short, bounded window. |
| Connectivity | Outbound-initiated session or broker; no inbound backdoor. |
| Audit trail | Who did what, when, on which target, with outcome. |
| Revocation | Customer can revoke immediately; expiry is automatic. |

Support actions must be attributable, bounded and reversible where practical.
Destructive or sensitive actions require explicit customer approval and an
approved runbook. Autonomous production remediation remains out of scope.

## Non-goals and non-claims

- No unrestricted remote shell or remote code execution mechanism.
- No hidden or permanent support credentials.
- No assumption that a customer-hosted environment is reachable from UTS.
- No customer-specific application fork.
- No claim that dedicated, on-premise, hybrid or managed support is implemented.

## Acceptance criteria for future implementation

- A reviewed support-grant schema and API (`platform.*` permission) exist.
- Customer activation, approval, expiry and revocation are tested.
- Outbound connectivity is the default and is independently reviewed.
- Every support action is audited and exportable to the customer.
- No support path bypasses tenant isolation or the FastAPI authorization boundary.
- Security and Privacy review approve data handling for customer-hosted modes.
