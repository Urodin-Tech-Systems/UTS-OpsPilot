# Architecture overview

**Status:** Current implementation overview for the MVP 3 baseline (`b64bdf7`). This page describes the system in the repository. Future deployment and product proposals are identified separately.

## System shape

OpsPilot is a modular monolith with a separately running background worker. It is not split into microservices at this stage.

```text
Browser
  | HTTPS / same-origin
  v
Nginx (local demo ingress)
  |
  v
Next.js web application
  | same-origin API proxy
  v
FastAPI application ---- OIDC identity provider
  |                         |
  +---- PostgreSQL control plane
  +---- tenant PostgreSQL database(s)

Background worker
  +---- tenant discovery / tenant databases
  +---- email and outbound integration delivery
```

The local Compose stack is a development/demo environment, not the production hosting design.

## Main boundaries

**Web application.** Next.js renders the authenticated workspace and proxies approved API routes. Provider secrets and session credentials are not exposed as browser-managed integration credentials. The proxy allowlist is narrower than the backend API.

**API.** FastAPI owns session validation, active organisation membership, permissions, tenant context, domain rules and audit writes. Client-supplied organisation identifiers are selectors, not proof of access.

**Identity and sessions.** OIDC authenticates the user. FastAPI owns the OpsPilot application session after the callback. The identity provider does not become the source of tenant membership or OpsPilot permissions. Keycloak was used for a real login and service-discovery acceptance exercise.

**Data and tenant isolation.** PostgreSQL is the system of record. The control plane stores tenant registry/routing information and shared identity/session data. In production mode, tenant data is stored in a separate PostgreSQL database with a tenant-specific LOGIN role. Forced RLS remains defence in depth inside tenant databases. A fully compromised API process can still access the tenant credentials available to it.

**Background processing.** The worker discovers active tenants, claims due work with database leases and fencing tokens, performs network delivery outside the claim transaction, then records the outcome. Delivery is at-least-once; receivers should deduplicate using the delivery identifier.

**Provider integrations.** Email and webhook providers sit behind application adapters. Stored tenant credentials use the application's encrypted credential handling. Platform SMTP configuration is supplied to API and worker processes through private environment configuration.

## Implemented modules

| Module | Responsibility |
|---|---|
| Identity/session | OIDC callback validation, application sessions, CSRF and logout |
| Organisation/membership | Organisation profile, member roles and lifecycle |
| Inventory | Sites, assets, custodians and asset transfers |
| Audit | Tenant-scoped audit history and export |
| Service registry | Service records, ownership and monitoring sources |
| Monitoring intake | Token-authenticated, idempotent event ingestion and derived service health |
| Incidents | Incident lifecycle, assignment, notes and event linkage |
| Notifications/reports | In-app notifications, preferences, scheduled reports and CSV |
| Integrations | Webhook configuration, signed delivery and retry history |
| Automation | Bounded, auditable rule actions |
| Worker | Durable outbound processing and scheduled background work |
| Email | Provider configuration, sender routing, templates and delivery visibility |
| Onboarding | Computed readiness and persisted/audited completion acknowledgement |

## Architecture decisions

ADR-001 modular monolith; ADR-002 verified tenant context and RBAC; ADR-003 PostgreSQL and migrations; ADR-004 provider boundaries and human-controlled operations; ADR-005 OIDC and FastAPI session boundary; ADR-006 platform control-plane direction; ADR-007 Nginx ingress; ADR-008 central hosting and geographic recovery direction; ADR-009 customer-hosted/managed-support direction; ADR-010 per-tenant database isolation.

ADR-006, ADR-008 and ADR-009 describe broader capabilities that are not all implemented. Production ingress and geographic recovery are not deployed.

## Not in the current implementation

- Production hosting, multi-region failover or a tested geographic recovery service.
- Customer-hosted packaging or managed-support access.
- A native continuous monitoring collector for HTTP, Prometheus or Zabbix.
- Autonomous AI diagnosis/remediation or arbitrary remote command execution.
- Billing, subscriptions, SLA management or a customer-support portal.
- A production object-storage service or secret manager.

See [Product scope](../product/MVP-SCOPE.md) for the next milestone.
