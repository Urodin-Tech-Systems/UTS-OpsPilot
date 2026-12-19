# UTS Platform Control Plane Architecture

> **Design proposal, not a delivered platform-administration product.** Some control-plane foundations exist for tenant registry and routing. The broader capabilities described here are not all implemented. See [current architecture](README.md).

**Status:** Scope approved by the Managing Director for Release 0.2; architecture proposed for independent architecture/security/database/QA review. **Platform Control Plane implementation has not started.** The separate Release 0.2A identity/session boundary is committed on `release/0.2a-verification` (PR #1, draft) but is not approved. The superseded draft `0003_identity_control_plane.sql` is archived unapproved and is not an implementation of this document.
**Date:** 2026-11-26
**Reconciliation:** Revised 2026-11-26 against an independent architecture/security review performed with **Nemotron 3.5 Super VL Free**. That review's findings are reviewer opinions; they are distinguished from facts verified by direct repository inspection in this document set, and they confer no approval. Security, Database and QA review gates remain open.
**Decision record:** [ADR-006: Platform Control Plane](ADR-006-platform-control-plane.md)
**Companions:** [Identity and access architecture](identity-access-architecture.md), [ADR-005](ADR-005-identity-provider-and-session-boundary.md), [Release 0.2 implementation plan](../product/RELEASE-0.2-IMPLEMENTATION-PLAN.md), [QA-001](../quality/QA-001-test-strategy.md)

> This document describes a target architecture and the Release 0.2 minimum foundation. It must not be read as evidence that any module, table, route, permission, or test exists. The repository currently exposes only anonymous health routes; no platform control-plane code, schema, or route is implemented.

---

## 1. Purpose and context

The UTS Platform Control Plane is the application-level authority UTS uses to operate the OpsPilot SaaS: customer/tenant lifecycle, platform staff, platform roles and permissions, entitlements and usage oversight, platform security and audit, controlled customer support access, identity/integration configuration, feature flags, and system operations.

It exists because OpsPilot is a multi-tenant platform. UTS must be able to operate the service without either (a) sharing a customer's organisation administration account or (b) creating an unrestricted super-administrator that can silently read every customer's operational data. The control plane therefore separates **platform administration**, **customer organisation administration**, and **future MSP partner administration** into distinct authority domains with distinct permissions and audit.

The control plane is a first-class Release 0.2 architectural component. It is not a separate service in Release 0.2; it is a module set inside the existing modular monolith (ADR-001).

---

## 2. System boundaries and relationships

```
+--------------------------------------------------------------------------+
|                     UTS Platform Control Plane                           |
|  UTS platform operators/admins: tenants, staff, platform roles,          |
|  entitlements, platform audit, support access, integrations, flags,      |
|  system operations.                                                      |
|  No automatic access to customer operational data.                        |
+-----------------------------------+--------------------------------------+
                                    | oversees / administers lifecycle
                                    v
+--------------------------------------------------------------------------+
|                 Customer Organisation Administration                     |
|  Customer owners/admins: own members, roles, assets, integrations,       |
|  organisation settings. Strictly scoped to one organisation.             |
+-----------------------------------+--------------------------------------+
                                    | delegated grants (future release)
                                    v
+--------------------------------------------------------------------------+
|                      MSP Partner Administration                          |
|  Partner staff: delegated administration across explicitly assigned      |
|  customer organisations only. Not implemented in Release 0.2.            |
+--------------------------------------------------------------------------+
```

| Domain | Who acts | Authority source | Customer operational data |
|---|---|---|---|
| UTS Platform Control Plane | UTS platform administrators, operators, auditors, support staff | Platform staff record + platform role/permission binding, verified through the common OIDC/session boundary | **No standing access.** Only through an explicit, approved, time-limited support grant (or separately controlled break-glass). |
| Customer Organisation Administration | Customer `owner`/`admin`/`member`/`viewer` | Active organisation membership + organisation role/permission | Scoped to that organisation by FastAPI authorization and PostgreSQL RLS. |
| MSP Partner Administration | Future MSP partner staff | Future explicit delegated grant (organisation, actions, purpose, validity, approver) | Only assigned organisations, only within grant scope. Deferred; no implementation in Release 0.2. |

The boundaries are enforced in this order:

1. **FastAPI** authenticates the session and authorises the operation (authoritative).
2. **Application services** derive tenant context only from a verified account plus an active, validated membership (or a validated platform/support grant).
3. **PostgreSQL RLS** is defence in depth; it is not an identity or authorization authority and does not contain arbitrary SQL under the runtime credential (see §13).
4. **Next.js** route protection is supplementary UX only.

---

## 3. Architecture overview

- **Modular monolith.** The control plane lives in the FastAPI API (`apps/api`) and Next.js web app (`apps/web`) against the same PostgreSQL database (`infra/db`). No separate microservice in Release 0.2.
- **Authoritative enforcement.** FastAPI is the sole authentication and authorization authority. The browser, the Next.js proxy, OIDC claims, and caller-supplied tenant IDs are never authorization authorities.
- **Identity reuse.** Platform administrators authenticate through the same OIDC Authorization Code + PKCE boundary as tenant users. Their `(issuer, subject)` resolves to a local account; a separate **platform staff/role binding** (not an OIDC group or claim) grants platform authority.
- **Session reuse.** Opaque server-side sessions, `Secure; HttpOnly; SameSite=Lax` host-only cookies, CSRF protection, idle/absolute expiry, rotation, and revocation are shared with the tenant identity design. Platform authority is resolved server-side on every request; it is not trusted from a client-supplied claim.
- **Schema separation.** Platform-owned data lives in platform-managed tables/schemas; tenant operational data remains organisation-scoped. Cross-domain access is explicit and audited.
- **Audit separation.** Global platform/security events and tenant-scoped audit events are separate streams with different ownership and retention.

---

## 4. User types and administrative roles

### 4.1 Platform roles (Release 0.2 minimum)

| Role | Purpose | Default platform permissions (illustrative) |
|---|---|---|
| `platform_admin` | Operate the platform within explicit permissions | `platform.dashboard.read`, `platform.tenants.read`, `platform.tenants.manage`, `platform.staff.read`, `platform.staff.manage`, `platform.roles.read`, `platform.subscriptions.read`, `platform.audit.read`, `platform.support.approve`, `platform.integrations.read`, `platform.flags.read`, `platform.operations.read` |
| `platform_operator` | Day-to-day operations and support | `platform.dashboard.read`, `platform.tenants.read`, `platform.audit.read` (scoped), `platform.support.request`, `platform.operations.read` |
| `platform_auditor` | Read-only security/compliance review | `platform.audit.read`, `platform.dashboard.read`, `platform.operations.read` |
| `platform_support` (optional) | Request and execute approved support grants | `platform.support.request`, `platform.support.execute` (only within an active grant) |

Rules:

- The role/permission assignments above are **illustrative proposals**. The single authoritative proposed permission list for Release 0.2 design and QA traceability is §6.4; where this table and §6.4 differ, §6.4 governs until a reviewed permission catalogue is approved.
- Roles are assigned by an authorised platform administrator and are recorded as explicit platform role bindings.
- There is **no unrestricted silent super-administrator**. The highest platform role still requires explicit named permissions, and customer operational data still requires a support grant or a separately controlled break-glass procedure.
- Platform roles and organisation roles are different namespaces and cannot be substituted for one another.
- Unknown or disabled platform staff are denied by default.

### 4.2 Customer organisation roles

`owner`, `admin`, `member`, `viewer` as defined in the identity architecture. These are organisation-scoped and never grant platform capabilities.

### 4.3 MSP roles (future)

MSP partner roles are deferred. When introduced they must be a separate namespace (`msp.*`) bound to explicit delegated grants; they must not reuse platform or organisation roles.

---

## 5. Functional modules

The control plane is organised into ten modules. Release 0.2 establishes a minimum foundation for each; later releases deepen them. No module is claimed as implemented until code, schema, routes, permissions, audit, and tests exist.

### A. Global platform dashboard
- Platform status and service health.
- Tenant/customer counts, active users, and entitlement summary.
- Operational indicators and alerts.
- **Release 0.2:** read-only summary from platform-owned tables and health signals.

### B. Tenant and customer lifecycle
- Create/onboard organisations.
- Activate, suspend, deactivate/archive.
- Tenant configuration and lifecycle history.
- Organisation ownership/relationships.
- **Release 0.2:** basic lifecycle administration (create/activate/suspend) with audit.
- **Invariants:** no hard delete of tenant data in Release 0.2; suspension blocks access immediately; every transition is audited.

### C. Platform staff and administrator management
- Platform administrator and internal support accounts.
- Activation/suspension.
- Administrative role assignment.
- Privileged access review.
- **Release 0.2:** staff record + role binding foundation; no self-elevation; no last-admin removal without an explicit transfer procedure.

### D. Platform roles and permissions
- Platform role catalogue.
- Permission catalogue.
- Role-permission assignment.
- Default-deny enforcement.
- Separation of duties.
- **Release 0.2:** a small fixed platform role set and named permission catalogue; no custom platform roles.

### E. Subscription, entitlement and usage oversight
- Subscription plans and feature entitlements.
- Usage limits and tenant-level usage visibility.
- Subscription status.
- **Release 0.2:** read-only oversight of synthetic/seed entitlement data. **No billing or payment processing.**

### F. Platform security and audit
- Platform-wide administrative events.
- Authentication/security events.
- Privileged operations and failed access attempts.
- Audit search/review.
- Tamper-resistant application-level audit design.
- **Release 0.2:** global audit stream for platform and authentication events; append-only runtime grants; controlled read access.

### G. Customer support access
- Customer support requests.
- Explicit customer/authorised-owner approval.
- Purpose and scope.
- Time-limited grants.
- Revocation and expiry.
- Complete audit history.
- **Release 0.2:** support-access architecture, grant records, approval/revocation controls, and audit; see §12.

### H. Identity and integration management
- Identity-provider configuration and OIDC integration status.
- Integration credentials/secrets lifecycle.
- Connection health; enable/disable.
- **Release 0.2:** read-only status and configuration metadata; **secrets are never displayed**; secret rotation is a later controlled operation.

### I. Feature flags and platform configuration
- Feature enablement.
- Controlled configuration.
- Change history.
- Environment-specific settings.
- Safe rollback.
- **Release 0.2:** a minimal flag/configuration foundation with audited changes; no advanced flag targeting.

### J. System operations
- Service health, background jobs/queues, failed jobs.
- Alerts, operational incidents, maintenance status.
- **Release 0.2:** health/operations read model and alert surface; no autonomous remediation.

---

## 6. Permission and authorisation model

### 6.1 Namespaces

| Namespace | Example permissions | Granted by |
|---|---|---|
| `platform.*` | `platform.tenants.manage`, `platform.staff.manage`, `platform.support.approve`, `platform.audit.read` | Platform role binding |
| `organisation.*` / `operations.*` | `organisation.read`, `members.manage`, `operations.write` | Active organisation membership + organisation role |
| `msp.*` (future) | `msp.delegated.read`, `msp.delegated.manage` | Future explicit delegated grant |

### 6.2 Rules

- **Default deny.** Every protected route declares a named permission. Unlisted actions deny.
- **No implicit inheritance.** A platform role does not imply any `organisation.*` permission; an organisation `owner`/`admin` does not imply any `platform.*` permission.
- **No automatic customer data access.** `platform.tenants.read` allows reading tenant registry/lifecycle metadata, not tenant operational records. Customer operational data requires a support grant or break-glass.
- **Server-side derivation.** FastAPI resolves the account, platform staff status, role binding, and permission on every request. Client claims, headers, cookies payloads, and route guards are not authority.
- **Separation of duties.** The platform administrator who requests support access should not be the sole approver where a customer approval path exists. Break-glass requires dual control.
- **Audited denials.** Authorization denials for platform routes are audited with actor, permission, target, and outcome.

### 6.3 Route-to-permission convention

Every platform route must have a row in the QA traceability register before implementation acceptance: method, path, module, permission, scope, denial behaviour, and test ID. See `docs/quality/QA-001-test-strategy.md`.

### 6.4 Proposed permission catalogue (authoritative for design and QA traceability)

**Status: proposed only — no permission, role binding, or enforcement exists in code or schema.** This table was added in the 2026-11-26 reconciliation to close a catalogue mismatch found by independent review: `platform.support.execute` and `platform.break_glass.execute` were referenced by role definitions and by the QA-001 matrix but were absent from this document's namespace and route sections, and §14.1 listed three platform roles while §4.1 listed four.

| Permission | Purpose | Default role assignment (proposed) | Primary QA test IDs |
|---|---|---|---|
| `platform.dashboard.read` | Read platform overview | `platform_admin`, `platform_operator`, `platform_auditor` | PCP-AUTH-01..03 |
| `platform.tenants.read` | Read tenant registry/lifecycle metadata | `platform_admin`, `platform_operator` | PCP-TEN-01 |
| `platform.tenants.manage` | Create/activate/suspend/archive tenants | `platform_admin` | PCP-TEN-01 |
| `platform.staff.read` | Read platform staff records | `platform_admin` | PCP-RBAC-01, PCP-RBAC-03 |
| `platform.staff.manage` | Create/suspend staff; assign/remove platform roles | `platform_admin` | PCP-RBAC-04 |
| `platform.roles.read` | Read platform role catalogue | `platform_admin` | PCP-RBAC-01 |
| `platform.subscriptions.read` | Read entitlement/subscription state | `platform_admin` | PCP-OPS (read-only rows) |
| `platform.audit.read` | Read the global platform/security audit stream | `platform_admin`, `platform_operator` (scoped), `platform_auditor` | PCP-AUD-01 |
| `platform.support.request` | Request a time-limited support grant | `platform_operator`, `platform_support` (matching §4.1) | PCP-SUP-02 |
| `platform.support.approve` | Approve/revoke a support grant (never self-approval) | `platform_admin` only | PCP-SUP-02 |
| `platform.support.execute` | Act on customer operational data **only while an active, in-scope grant exists** | `platform_support` only (matching §4.1); whether `platform_operator`/`platform_admin` also hold it is an open decision (separation of duties: requester ≠ approver ≠ executor) | PCP-SUP-01, PCP-SUP-03, PCP-SUP-04 |
| `platform.break_glass.execute` | Act on customer operational data under the separate break-glass procedure | **Not assigned to any default role.** Enablement, holders, and approval workflow are an unresolved Managing Director decision (§12.2, §16) | PCP-SUP-05 |
| `platform.integrations.read` | Read integration status/metadata (secrets never returned) | `platform_admin` | PCP-OPS-03/04 |
| `platform.flags.read` | Read feature flags/configuration | `platform_admin` | PCP-OPS-03/04 |
| `platform.operations.read` | Read health/jobs/alerts | `platform_admin`, `platform_operator`, `platform_auditor` | PCP-OPS-01/02 |

Rules for this catalogue:

- `platform.support.execute` and an active grant are **conjunctive**: the permission alone never grants customer-data access, and an active grant without the permission never grants it either.
- `platform.break_glass.execute` never grants access by itself: it is only meaningful together with the §12.2 dual-control procedure and a recorded incident.
- No `organisation.*` or `operations.*` permission is implied by any row, and no `platform.*` permission is implied by any organisation role.
- Names in this table are fixed identifiers for QA-001's PCP rows; renaming or removing a row requires a corresponding QA-001 revision and independent review.
- Adding this catalogue does not resolve the open decisions in §16 (whether `platform_support` is a distinct role, who may execute support or break-glass, or whether break-glass is enabled in Release 0.2 at all).

---

## 7. Platform versus tenant data ownership

| Data class | Examples | Owner | Access path |
|---|---|---|---|
| Platform identity/security | accounts, external identities, sessions, platform staff, platform role bindings, global audit | Platform (auth/security schema) | FastAPI auth/security module; no direct tenant-role access |
| Platform tenant registry | organisation registry, lifecycle state/history, entitlements, feature flags, integration metadata | Platform | Platform routes; audited |
| Tenant operational data | assets, incidents, changes, tenant configuration, tenant audit | Customer organisation | Organisation routes after membership/permission validation; RLS defence in depth |
| Support grant records | requester, approver, organisation, scope, purpose, validity, revocation | Platform | Platform support module; audited |

Ownership rules:

- Tenant tables remain keyed by `organisation_id` and protected by forced RLS.
- Platform tables are not readable by the tenant runtime role.
- Platform staff must not be granted a standing database role that bypasses tenant RLS.
- Cross-domain reads/writes occur only through explicit application services and, for customer data, only under an active support grant.

---

## 8. Tenant lifecycle

**States (proposed):** `provisioning`, `active`, `suspended`, `archived`.

| Transition | Actor | Effect | Audit |
|---|---|---|---|
| create/provision | `platform.tenants.manage` | Create registry row; no operational data assumed | global event |
| activate | `platform.tenants.manage` | Tenant becomes usable; memberships can be resolved | global event |
| suspend | `platform.tenants.manage` | Existing sessions invalidated; organisation-scoped API access denied immediately | global event + tenant-visible status |
| reactivate | `platform.tenants.manage` | Restore access subject to membership/permission | global event |
| archive | `platform.tenants.manage` | Read-only/denied; retention per policy | global event |

Invariants:

- Lifecycle changes are idempotent and audited.
- Suspension must be enforced server-side, not only in the UI.
- No destructive tenant deletion in Release 0.2; archiving preserves data for a later approved retention process.
- The existing schema currently supports only `active`/`suspended` (`organisations_status`); `provisioning`/`archived` require a future reviewed migration.

---

## 9. Identity and session integration

- **Protocol:** OIDC Authorization Code + PKCE `S256`, state, nonce, exact configured issuer/client/callback; no implicit flow; no caller-supplied issuer/discovery/JWKS URL.
- **Identity key:** `(issuer, subject)` maps to a local account; no email-based linking.
- **Session:** opaque 256-bit server-side session; only a digest stored; `Secure; HttpOnly; SameSite=Lax; Path=/` host-only cookie; 30-minute idle / 12-hour absolute (technical defaults, pending MD confirmation); rotation on renewal; logout revocation; per-request revalidation.
- **Platform authority:** after session validation, FastAPI checks the account's platform staff record and platform role bindings. Platform authority is **not** taken from an OIDC group, a JWT claim, or a client header.
- **Step-up / MFA:** not implemented in Release 0.2. The design must remain compatible with future MFA/SSO and step-up for sensitive platform operations.
- **Break-glass:** separate from normal support grants; dual control, short validity, immediate notification, full audit, and post-incident review.
- **Session segregation:** a platform session and a tenant session may share the same session mechanism, but the server-side authority differs. A platform session does not carry tenant data authority.

---

## 10. API boundaries and route conventions

| Area | Prefix | Notes |
|---|---|---|
| Platform control plane | `/api/v1/platform/*` | Platform session + platform permission; never tenant membership |
| Customer organisation | `/api/v1/organisations/{organisation_id}/*` | Organisation membership + permission; `organisation_id` is a selector validated server-side |
| Current identity | `/api/v1/auth/*`, `/api/v1/me/*` | Shared identity/session surface |
| Health | `/api/v1/health/*` | Anonymous; no sensitive detail |

Proposed platform routes (design only; **not implemented**):

| Method | Path | Permission | Module |
|---|---|---|---|
| GET | `/api/v1/platform/overview` | `platform.dashboard.read` | Dashboard |
| GET | `/api/v1/platform/organisations` | `platform.tenants.read` | Tenant lifecycle |
| POST | `/api/v1/platform/organisations` | `platform.tenants.manage` | Tenant lifecycle |
| GET | `/api/v1/platform/organisations/{organisation_id}` | `platform.tenants.read` | Tenant lifecycle |
| POST | `/api/v1/platform/organisations/{organisation_id}/status` | `platform.tenants.manage` | Tenant lifecycle |
| GET | `/api/v1/platform/staff` | `platform.staff.read` | Staff |
| POST | `/api/v1/platform/staff` | `platform.staff.manage` | Staff |
| GET | `/api/v1/platform/roles` | `platform.roles.read` | Roles |
| GET | `/api/v1/platform/entitlements` | `platform.subscriptions.read` | Entitlements |
| GET | `/api/v1/platform/audit` | `platform.audit.read` | Audit |
| POST | `/api/v1/platform/support-grants` | `platform.support.request` | Support access |
| POST | `/api/v1/platform/support-grants/{grant_id}/approve` | `platform.support.approve` | Support access |
| POST | `/api/v1/platform/support-grants/{grant_id}/revoke` | `platform.support.approve` | Support access |
| GET | `/api/v1/platform/integrations` | `platform.integrations.read` | Integrations |
| GET | `/api/v1/platform/feature-flags` | `platform.flags.read` | Flags |
| GET | `/api/v1/platform/operations` | `platform.operations.read` | System operations |

Notes on the route table:

- No proposed platform route requires `platform.support.execute` or `platform.break_glass.execute`: those permissions are evaluated on **organisation-scoped routes** when a platform principal acts under an active grant (§12). A dedicated break-glass invocation route has **not** been designed yet; its method, path, and approval workflow are open (§12.2, §16). QA-001's `PCP-REQ-15` therefore names a permission without a route and must not be read as an approved route design.
- The table and the permission catalogue in §6.4 must be updated together; a route added without a catalogue entry and a QA-001 row fails the acceptance gate.

Error contract (shared with identity design): `401 AUTH_REQUIRED`, `403 ACCESS_DENIED`, `403 CSRF_REJECTED`, `400 AUTH_CALLBACK_INVALID`, `403 AUTH_NOT_PROVISIONED`, `503 AUTH_UNAVAILABLE`, `503 AUDIT_UNAVAILABLE`. Responses must not disclose tenant existence, account state, or internal SQL details.

---

## 11. Audit ownership and integrity

- **Global platform/security audit:** platform staff lifecycle, platform role changes, tenant lifecycle, entitlement changes, feature-flag changes, support grant request/approval/revocation, break-glass use, authentication outcomes, authorization denials.
- **Tenant audit:** organisation-scoped actions, membership/role changes, tenant access denials, and actions performed during an approved support session (attributed to the support grant).
- **Attribution:** actor is derived from the verified session; tenant is derived from the validated membership/support grant; callers cannot assert actor or tenant.
- **Append-only:** runtime roles may insert but not update/delete audit rows; a separately controlled reader is used for review.
- **No secrets:** never record passwords, tokens, authorization codes, raw cookies, session IDs, full claims, or unnecessary personal data.
- **Tamper resistance limit:** application-level append-only grants are not tamper-proof against database owners/superusers. Stronger guarantees require protected export, integrity monitoring, and backup/retention procedures approved by security/legal.
- **Failure behaviour:** security-sensitive mutations and their required audit event commit atomically; if the audit write fails, the mutation rolls back and the API returns `503 AUDIT_UNAVAILABLE`.

> **Audit gap between this architecture and draft migration 0003 (verified by inspection, 2026-11-26):** the draft migration's global audit `event_type` CHECK allows only `login_succeeded` and `session_revoked`; there is no tenant audit writer; and `0003` revokes `SELECT` plus all DML on `audit_events` from `opspilot_app`, leaving no application-level audit path at all. None of the event classes listed in §11 (platform staff/role changes, tenant lifecycle, entitlements, flags, support grants, break-glass, authentication outcomes beyond login, authorization denials) can be recorded under the current draft. The audit contract above is therefore **not implemented**, QA-001's `AUD-01..03` and `PCP-AUD-*` tests cannot be executed against 0003, and closing this gap requires a separately reviewed migration and audit-function design — not a documentation claim.

---

## 12. Privileged support-access workflow

Platform administrators must not automatically receive unrestricted access to customer operational data. Support access is a first-class, auditable workflow.

### 12.1 Normal support grant

1. **Request:** a platform operator requests access to one organisation for a specific purpose/ticket and scope (read-only or named actions).
2. **Approval:** a customer organisation owner/admin (or an authorised UTS approver where the customer has delegated approval) approves. The requester cannot self-approve.
3. **Validity:** the grant has a start time, a maximum duration (proposed 4 hours), and an explicit scope.
4. **Execution:** FastAPI validates the active grant on every request, sets tenant context from the validated grant, and attributes all actions to the grant ID and requester.
5. **Revocation/expiry:** the customer or an authorised platform administrator can revoke; expiry is automatic. Expired/revoked grants are denied immediately.
6. **Audit:** request, approval, every action, and revocation are recorded; the tenant can review the support history.

### 12.2 Break-glass

- Used only when normal approval is impossible (e.g., customer unavailable during an incident).
- Requires **dual-operator sign-off**, a recorded incident/ticket, a short maximum duration, immediate customer notification, and post-incident review.
- Break-glass is a separately named permission (`platform.break_glass.execute`, §6.4) and a separately audited event type.
- Break-glass does not create a standing role or bypass audit.

**Required governance controls (design requirement; none implemented, none approved):**

| Control | Requirement | Status |
|---|---|---|
| Distinct permission | `platform.break_glass.execute` exists as a separate permission, held by no default platform role | Proposed (§6.4) |
| Dual control | Two distinct, named, pre-authorised operators must sign off; the requester cannot be the sole approver; no self-approval and no single-operator path | Proposed; approver identities/appointment undecided |
| Incident binding | A recorded incident/ticket ID is mandatory for the request and referenced by every audited action | Proposed; ticket system/integration undecided |
| Bounded validity | Short maximum duration with automatic expiry; expiry/revocation denies immediately on the next request | Proposed; the numeric cap is undecided |
| Immediate notification | Notify the affected customer organisation and a UTS security contact at invocation | Proposed; recipients, channel, and timing undecided |
| Full audit | Separate break-glass event type recording actor, approvers, target organisation, scope, incident reference, outcome; append-only | Proposed; depends on the unresolved audit writer gap (§11) |
| Post-incident review | Documented review within a defined window after use, with a recorded outcome | Proposed; owner and window undecided |

**Unresolved decisions — these remain open and must not be read as approved:**

- Whether break-glass is enabled in Release 0.2 at all, or deferred with support grants as the only customer-data path (Managing Director).
- Who may approve break-glass, and whether customer notification is mandatory or best-effort (Managing Director).
- Maximum duration, post-incident review owner/window, and the notification policy (Managing Director).
- The invocation route/method, which is not yet designed (technical; §10).

No break-glass permission grant, approval, or route may be created before those decisions are recorded.

### 12.3 Prohibitions

- No standing cross-tenant read path.
- No "impersonation" that hides the platform actor.
- No platform role that silently grants customer data access.
- No support session that survives expiry/revocation.

---

## 13. Security requirements and threat considerations

| Threat | Control | Residual |
|---|---|---|
| Platform privilege escalation | Separate namespaces, default deny, server-side role binding, audited role changes, last-admin protection | Application bug or compromised platform admin |
| Silent cross-tenant access | No implicit platform data access; support grant required; tenant context from validated grant | A compromised FastAPI process with both credentials |
| Custom GUC forgery | FastAPI derives context only from verified session/membership/grant; parameterized SQL; least privilege | `opspilot_app` can still set `app.tenant_id`/`app.user_id` via arbitrary SQL; RLS is defence in depth, **not** proof of identity |
| RLS policy broadening | Command-specific policies; catalog tests; no second permissive self-policy without review | Misconfigured migration |
| Session theft/CSRF | Opaque server-side sessions, HttpOnly/Secure/SameSite, CSRF token + exact Origin, rotation/revocation | XSS or stolen live cookie |
| Audit manipulation | Append-only grants, separate reader, DB timestamp, actor/tenant derived server-side | DB owner/superuser can alter data; needs external immutable export for strong guarantees |
| Secret exposure | Secrets never returned by admin APIs or logs; redaction tests | Misconfiguration |
| Insider misuse | Least privilege, dual control for break-glass, support-grant audit, access review | Collusion |

**Non-negotiable statements:**

- FastAPI is the authoritative authentication and authorization boundary.
- Frontend route protection is supplementary, not security enforcement.
- RLS is defence in depth, not a substitute for verified identity and membership.
- The application runtime role can forge custom GUCs; no document may claim RLS prevents this.
- No unrestricted silent super-administrator.

---

## 14. Release 0.2 scope and future evolution

### 14.1 Release 0.2 minimum foundation (planned; not implemented)

- Platform administrator identity and authentication through the shared OIDC/session boundary.
- Platform-specific roles (`platform_admin`, `platform_operator`, `platform_auditor`, plus the optional `platform_support` from §4.1, subject to the open decision in §16) and named permissions from the §6.4 catalogue.
- Protected platform administration routes under `/api/v1/platform/*`.
- Basic tenant lifecycle administration (create/activate/suspend).
- Platform staff-management foundation.
- Platform audit events for platform and authentication actions.
- Basic operational overview (health, tenant counts, alerts).
- Separation from customer organisation administration.
- Support-access architecture, grant records, approval/revocation controls, and audit (design + minimal implementation).
- **Explicitly not included:** billing/payment, advanced subscriptions/usage analytics, advanced feature-flag targeting, MSP commercial management, advanced incident management, enterprise federation/policy administration, autonomous remediation.

### 14.2 Later releases (deferred)

- Full subscription/billing/payment integration.
- Advanced usage analytics and metering.
- Advanced feature-flag management and targeting.
- MSP partner commercial management and delegated MSP administration.
- Advanced incident management.
- Enterprise identity federation, SCIM, advanced policy administration.
- Immutable external audit export and long-term retention.

Do not claim later-release modules in Release 0.2 acceptance.

---

## 15. Dependencies, risks, and implementation sequence

### 15.1 Dependencies

- Approved OIDC provider/terms and working identity/session boundary (Release 0.2A).
- Reviewed database roles, grants, and migration for platform tables.
- Platform audit stream and tenant audit writer.
- Route-to-permission register and QA tests.
- Frontend platform shell (navigation/route guards as UX only).

### 15.2 Risks

- Privilege escalation through platform roles or support grants.
- Unauthorized support access or grant replay.
- Audit bypass or tampering.
- Scope creep into billing/MSP before the foundation is secure.
- False confidence from documentation without executable evidence.

### 15.3 Proposed implementation work packages (independently reviewable)

| Package | Scope | Depends on | Acceptance evidence |
|---|---|---|---|
| PCP-1 | Platform identity/role binding schema and server-side resolution | Identity/session boundary | Catalog + API tests; inactive staff denied |
| PCP-2 | Platform permission catalogue and route-to-permission register | PCP-1 | Every route mapped; default-deny test |
| PCP-3 | Platform staff management foundation | PCP-1, PCP-2 | Create/suspend/role change; no self-elevation; audited |
| PCP-4 | Tenant lifecycle registry and transitions | PCP-2, tenant schema | Create/activate/suspend; session invalidation; audited |
| PCP-5 | Global platform audit stream | PCP-1, audit design | Append-only; actor/tenant binding; redaction |
| PCP-6 | Support-grant request/approval/revocation | PCP-2, PCP-5 | Expiry/revocation denial; full audit |
| PCP-7 | Operational overview/dashboard read model | PCP-4, PCP-5 | Read-only; no tenant operational data |
| PCP-8 | Integration/feature-flag/operations read foundation | PCP-2, PCP-5 | Read-only; secrets redacted |
| PCP-9 | Frontend platform shell and UX states | PCP-2..PCP-7 | Route guards supplementary; API authoritative; browser E2E |

Each package must be small enough for independent review and must ship with its own tests and evidence. Do not bundle the entire control plane into one implementation task.

### 15.4 Mandatory prerequisite sequence (before PCP-1)

Platform Control Plane implementation begins only after the identity/session boundary completes this dependency order, which was made explicit in the 2026-11-26 reconciliation:

1. Finalise the identity/session database design.
2. Redesign and independently review migration and role provisioning (migration `0003` in its current form is not review-complete).
3. Review and correct RLS policy composition and database privileges.
4. Implement the FastAPI identity/session boundary.
5. Verify authentication, session lifecycle, CSRF, and tenant isolation with executable tests.
6. Independently review the completed identity/session boundary.
7. Begin Platform Control Plane implementation (PCP-1 onwards).

**Migration scoping:** control-plane tables (platform staff, platform role bindings, tenant registry/lifecycle, support grants, platform audit) are introduced in **appropriately scoped, separately reviewed migrations**. They must not be bundled into the identity/session migration, and the archived draft `0003_identity_control_plane.sql` must not be extended into an identity-plus-platform migration.

---

## 16. Open decisions and approval

Outstanding Managing Director decisions:

- Platform operator access scope and approval policy.
- Audit retention, legal hold, and export.
- Break-glass governance and notification policy — specifically: whether break-glass is enabled in Release 0.2 at all, who may approve it, mandatory versus best-effort customer notification, the maximum validity window, and the post-incident review owner (see §12.2).
- Whether customer approval is always required for support access or whether a delegated UTS approver is permitted.
- Who may hold `platform.support.execute`, and whether requester, approver, and executor must be three different people.
- Platform role catalogue finalisation.
- Whether `platform_support` is a distinct role.
- Whether the platform control plane is enabled in Release 0.2 acceptance or behind a feature gate.

Outstanding technical decisions:

- Final platform schema/table names and ownership.
- Exact platform permission catalogue and route list (the §6.4 table is the proposed baseline pending review).
- Support-grant data model and maximum duration.
- The break-glass invocation route/method, which is not yet designed.
- Step-up/MFA timing.
- Audit stream implementation and reader role.

Independent Security, Database, Backend/API, and QA review is required before implementation acceptance. Documentation completion is not implementation completion.

## 17. Independent review record

An independent architecture/security review of this document and its companion set was performed on 2026-11-26 using **Nemotron 3.5 Super VL Free**. Its findings were reconciled against the repository in this revision; accepted, modified, and rejected findings are recorded in the reconciliation deliverable accompanying this document set and summarised in `RELEASE-0.2A-ARCHITECTURE-CLOSURE.md`.

Scope and limits of that record:

- The review produced **findings and recommendations**, not verified implementation facts. Facts in this document set come from direct repository inspection (file contents, Git state, migration SQL) and are labelled as such.
- The review did not approve this ADR, the permission catalogue, the break-glass controls, or any release gate. Security, Database, and QA gates remain open.
- No Managing Director decision was closed by the review.
