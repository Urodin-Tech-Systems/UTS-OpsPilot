# ADR-006: UTS Platform Control Plane

> **Historical proposal.** The tenant registry and routing foundations are implemented, but the broader platform administration described here is not. This ADR records the original direction; see [current architecture](README.md).

- **Status:** Proposed — pending independent architecture, security, database, and QA review. Scope approved by the Managing Director for Release 0.2. **Not implementation-approved.** Reconciled 2026-11-26 against an independent architecture/security review performed with **Nemotron 3.5 Super VL Free**; that review produced findings and recommendations only, conferred no approval, and did not close any Managing Director decision. Release 0.2A remains **NOT READY**.
- **Date:** 2026-11-26
- **Decision owners:** Managing Director (commercial governance, access scope, audit retention); AI Operations Director / CTO (technical design and security boundaries)
- **Related:** [ADR-001](ADR-001-modular-monolith.md), [ADR-002](ADR-002-verified-tenant-context-and-rbac.md), [ADR-003](ADR-003-postgresql-and-migrations.md), [ADR-005](ADR-005-identity-provider-and-session-boundary.md), [Platform Control Plane architecture](platform-control-plane-architecture.md), [Identity and access architecture](identity-access-architecture.md)

## Context

OpsPilot is a multi-tenant SaaS built as a Next.js/FastAPI/PostgreSQL modular monolith (ADR-001). Tenant isolation is a security invariant (ADR-002): FastAPI derives tenant scope from a verified principal and active membership; PostgreSQL RLS is defence in depth.

The repository is at Release 0.1 (`02c5cb8`, tag `v0.1.0`) with anonymous health routes and tenant RLS. A Release 0.2A identity/session slice is committed on `release/0.2a-verification` (PR #1, draft): provider-neutral OIDC Authorization Code + PKCE, PostgreSQL-backed opaque sessions, CSRF/Origin enforcement, `GET /api/v1/me`, and `GET /api/v1/me/organisations`, with migrations `0003_identity_session_foundation.sql` and `0004_oidc_transaction_store.sql` present but not release-approved. No platform schema, platform permission enforcement, or platform API exists. The prior draft `0003_identity_control_plane.sql` is archived unapproved at `docs/architecture/archive/0003_identity_control_plane.unapproved.sql` and is not executed.

UTS needs to operate the SaaS — onboard and suspend tenants, manage platform staff and roles, oversee entitlements, review security audit, provide controlled customer support, and monitor operations — without creating an unrestricted super-administrator that can silently read every customer's operational data. The Managing Director has approved making the Platform Control Plane a first-class part of Release 0.2 architecture, with advanced commercial and MSP capabilities deferred.

## Decision

1. **First-class control plane.** Establish the UTS Platform Control Plane as a module set inside the existing modular monolith for Release 0.2. Do not create a separate administrative microservice in this release.
2. **Three distinct authority domains.** Separate (a) UTS Platform Control Plane, (b) Customer Organisation Administration, and (c) future MSP Partner Administration. Each has its own roles, permissions, data ownership, and audit.
3. **Separate permission namespaces.** Platform permissions (`platform.*`), organisation permissions (`organisation.*`/`operations.*`), and future delegated MSP permissions (`msp.*`) are distinct. Platform roles never imply organisation permissions; organisation `owner`/`admin` never implies platform capability. The authoritative proposed platform permission list — including `platform.support.execute` and `platform.break_glass.execute`, which prior revisions referenced in roles and QA tests but never defined — is §6.4 of the platform architecture.
4. **No automatic customer-data access.** A platform role does not grant access to customer operational data. Such access requires an explicit, approved, purpose/scope-bound, time-limited, revocable, audited support grant (or a separately controlled break-glass procedure).
5. **No unrestricted silent super-administrator.** The highest platform role still operates under named permissions and audit. Break-glass is a separate, dual-control, short-lived, audited path, not a standing role.
6. **FastAPI is authoritative.** All platform routes under `/api/v1/platform/*` require a verified session, platform staff status, and a named platform permission, resolved server-side. Next.js route protection is UX only.
7. **Audit separation and integrity.** Global platform/security audit and tenant-scoped audit are separate streams. Runtime roles are append-only for audit; actor and tenant are derived server-side; no secrets are recorded.
8. **Release boundary.** Release 0.2 delivers the minimum foundation (platform identity/roles, protected routes, basic tenant lifecycle, staff foundation, platform audit, operational overview, support-access architecture). Billing/payment, advanced subscriptions/usage analytics, advanced feature flags, MSP commercial management, advanced incident management, and enterprise federation are later releases.

## Alternatives considered

| Option | Assessment | Disposition |
|---|---|---|
| Separate administrative microservice | Clean isolation, but conflicts with ADR-001 and adds deployment/network/transaction complexity before scale justifies it | Rejected for Release 0.2 |
| Direct database superuser administration | No application audit, bypasses RLS and API authorization, high risk of accidental or silent cross-tenant access | Rejected |
| Unrestricted tenant impersonation | Simple support model, but removes tenant consent and attribution; unacceptable for customer operational data | Rejected |
| One global super-administrator role | Simplest RBAC, but violates least privilege and creates silent cross-tenant authority | Rejected |
| Defer the control plane entirely | Avoids scope, but leaves UTS unable to operate tenants/staff/audit and encourages ad-hoc privileged access | Rejected; MD approved minimum foundation |
| Platform control plane inside the modular monolith | Reuses identity/session/audit/RLS; small team; independently reviewable packages | **Selected** |

## Consequences

**Positive**

- UTS can operate tenants, staff, platform roles, entitlements, audit, support access, integrations, flags, and operations through one authorised surface.
- Clear separation from customer organisation administration reduces accidental cross-tenant authority.
- Support access becomes explicit, time-limited, and auditable.
- Reuses the existing stack and identity boundary; no new service to operate.

**Negative / costs**

- More schema, routes, permissions, tests, and review surface.
- Requires platform-specific audit and support-grant workflows.
- Adds scope to Release 0.2 and may delay identity/session completion if not sequenced carefully.
- Does not remove the known custom-GUC/RLS limitation or the shared-process credential risk.

## Security implications

- **RLS is not authentication.** The `opspilot_app` runtime role can set custom GUCs (`app.tenant_id`, `app.user_id`) through arbitrary SQL. Platform design must never claim RLS prevents GUC forgery. FastAPI authorization, parameterized SQL, least privilege, and support-grant validation are primary controls.
- **Platform authority is server-side.** It must be resolved from a platform staff record and role binding, not from an OIDC group/claim or client header.
- **Support access is not ambient.** It must be explicit, scoped, approved, time-limited, revocable, and audited. Expired/revoked grants deny immediately.
- **Break-glass is separate and dual-control.** It must be short-lived, notified, audited, and reviewed.
- **Audit integrity has limits.** Append-only grants protect against the runtime role but not database owners/superusers; stronger guarantees require protected export/integrity monitoring.
- **Secrets are never exposed** through administrative interfaces or logs.
- **Sessions and CSRF** follow the identity architecture: opaque server-side sessions, HttpOnly/Secure/SameSite cookies, CSRF token + exact Origin on unsafe methods, rotation/revocation.

## Implementation implications

- Requires a reviewed platform schema (staff, role bindings, tenant registry/lifecycle, support grants, platform audit) and database roles/grants.
- Requires FastAPI dependencies for platform principal, platform permission, support-grant validation, and audit.
- Requires a route-to-permission register and QA traceability before acceptance.
- Must be delivered in small, independently reviewable packages (see the architecture document, §15.3), not one large task.
- Depends on the Release 0.2A identity/session boundary being completed **and independently reviewed** first. The prerequisite order is: (1) finalise identity/session database design; (2) redesign and independently review migration and role provisioning; (3) review and correct RLS policy composition and database privileges; (4) implement the FastAPI identity/session boundary; (5) verify authentication, session lifecycle, CSRF, and tenant isolation; (6) independently review the completed boundary; (7) only then begin Platform Control Plane implementation. Database design and a reviewed migration precede identity/session implementation; identity/session precedes any PCP package.
- Control-plane tables belong in appropriately scoped, separately reviewed migrations. They must not be bundled into the identity/session migration.
- The archived draft `infra/db/migrations/0003_identity_control_plane.sql` (now `docs/architecture/archive/0003_identity_control_plane.unapproved.sql`) is **not** an approved implementation of this ADR and must not be executed. The current `0003_identity_session_foundation.sql` and `0004_oidc_transaction_store.sql` are unapproved until independently reviewed.

## Approval requirements

This ADR is **not approved for implementation** until:

1. Independent Security, Database, Backend/API, and QA reviewers assess this ADR and the platform architecture.
2. The Release 0.2A identity/session gates are satisfied.
3. The Managing Director approves platform operator access scope, support-approval policy, break-glass governance (including whether break-glass is enabled in Release 0.2, who approves it, notification duties, and maximum validity), and audit retention/export. None of these decisions has been recorded as approved.
4. The platform schema, permission catalogue (platform architecture §6.4, including `platform.support.execute` and `platform.break_glass.execute`), route inventory, and support-grant model are reviewed and recorded.
5. Executable negative tests exist for the adversarial cases in QA-001 (unauthenticated, inactive platform admin, customer-data access without a grant, expired/revoked grant, privilege escalation, audit manipulation).

Until then, the status remains **Proposed** and the Release 0.2A verdict remains **NOT READY**. That verdict is explicitly retained by this revision; the 2026-11-26 reconciliation and the Nemotron 3.5 Super VL Free review changed no gate and approved nothing.
