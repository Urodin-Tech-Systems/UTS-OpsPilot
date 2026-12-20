# OpsPilot Release 0.2 Implementation Plan

> **Historical delivery plan.** Release 0.2 planning has been superseded by the merged MVP 1?3 baseline. Keep this file for the original sequencing and decisions; use [current product scope](MVP-SCOPE.md) for the active roadmap.

| Field | Value |
|---|---|
| Work item | PM-001 / Release 0.2 |
| Level | L2 — Non-production development authorized |
| Status | Technical baseline selected by UTS for bounded non-production implementation on 2026-11-26; an **unapproved** identity/session implementation now exists in the worktree (OIDC Authorization Code + PKCE, PostgreSQL sessions, CSRF/Origin, `/me`, `/me/organisations`, Next.js proxy, migrations `0003_identity_session_foundation.sql` and `0004_oidc_transaction_store.sql`). No platform schema or platform API exists. The superseded draft `0003_identity_control_plane.sql` is archived unapproved. UTS approved the Platform Control Plane as a first-class Release 0.2 component. Stakeholder validation and release approval not recorded. Reconciled 2026-11-26 against an independent architecture/security review performed with **Nemotron 3.5 Super VL Free** (findings reconciled, not adopted wholesale; no approval conferred). **Release 0.2A remains NOT READY.** |
| Product outcome | Establish a verifiable identity, session, membership, authorization, and tenant-isolation boundary for the OpsPilot foundation |
| Predecessor | UTS declared Release 0.1 complete and published at `02c5cb8` / `v0.1.0`. QA-001 preserves its independent OPEN / NOT APPROVED assessment because browser evidence was blocked. These records describe separate authorities; the UTS release declaration is not QA approval and does not convert blocked evidence to PASS. |
| Architecture companion | [Identity and access architecture](../architecture/identity-access-architecture.md), [ADR-005](../architecture/ADR-005-identity-provider-and-session-boundary.md) |

On 2026-11-26, UTS set the technical direction for this phase and approved bounded local/non-production implementation. This plan records that technical baseline. It does not authorize provider contracts, spending, legal/data-processing commitments, production deployment, external communications, or release acceptance. The R0.1 release/QA status is reconciled by recording both decisions accurately; prior browser evidence remains BLOCKED in QA-001 and is not relabeled PASS.

## 1. Product outcome and measures

An organization member can establish an authenticated session, use only the organization memberships and permissions granted to that identity, and end access. The browser cannot select its own tenant authority. FastAPI is the enforcement point; PostgreSQL RLS is defense in depth. Reviewers can reproduce positive and negative checks against the least-privileged application database role.

Proposed Release 0.2 outcome measures (targets, not observed results):

- 100% of protected API operations require a verified principal and explicit authorization; health endpoints are the only documented anonymous exceptions.
- 100% of organization-scoped requests resolve an active organization membership on the server; 0 cross-organization reads or writes succeed in the automated adversarial test matrix.
- 100% of expired, revoked, invalid, and logged-out sessions are denied on the next protected request.
- All identity and membership Must stories below have reproducible API, database, and applicable browser evidence; no critical/high severity identity or tenant-boundary defects remain open at release review.
- Audit records for the defined Must security events contain actor, action, timestamp, outcome, and organization where applicable, and contain no passwords, bearer tokens, session secrets, or credential payloads.

These measures do not assert production readiness, commercial suitability, compliance, or external customer validation.

## 2. Users, workflows, and commercial relevance

| User | Release 0.2 workflow | Product / commercial value |
|---|---|---|
| Organization member | Sign in, see the active organization, use authorized foundation routes, sign out | Makes future organization-scoped operational workflows usable |
| Organization administrator | Use a seeded or explicitly enabled organization setup path; review membership and basic role | Establishes an accountable customer-side owner and a path to later team onboarding |
| Platform operator / developer | Configure the selected identity mechanism, bootstrap a first operator safely, inspect health and access failures | Makes local demonstrations repeatable and reduces identity setup ambiguity |
| Security / QA reviewer | Exercise unauthorized, revoked, forged-tenant, and cross-tenant cases with evidence | Reduces the largest current trust-boundary risk before operational data is introduced |
| Future MSP operator | Eventually access multiple customer organizations only through explicit delegated grants | Preserves a possible MSP commercial path without creating ambient cross-tenant power in this release |

Commercial viability is a design consideration, not proof of demand: select identity and tenancy choices that can support organization-level administration and future delegated support, while avoiding vendor lock-in in domain logic. Pricing, packaging, SLAs, and launch readiness remain outside this plan.

## 3. Scope boundary and priority

### MVP / Release 0.2 Must

- Resolve identity-provider, authentication, session, initial-account/bootstrap, role, and hosting constraints before implementation (see decision register).
- Establish a normalized local user identity linked to the provider's stable issuer/subject pair; do not treat arbitrary `identity_subject` text as a verified identity.
- Define account lifecycle states and safe provisioning, suspension, membership removal, and recovery behavior appropriate to the selected authentication approach.
- Authenticate and establish a session; reject invalid credentials/tokens generically; support effective logout/revocation and expiry.
- Resolve active organization membership and role on the server for each organization-scoped action. A request parameter or `app.tenant_id` value is never proof of authority.
- Define a small, explicit permission set and enforce it in FastAPI dependencies/services, not in the browser alone.
- Close the caller-selectable tenant-context gap. Derive transaction-local RLS context only after principal verification and membership/permission resolution. Test with the least-privileged runtime role.
- Deliver Next.js sign-in, session loading, protected-route, unauthorized/no-membership, and sign-out flows with recoverable states.
- Record and test the minimum security audit events needed to review authentication and authorization outcomes. Do not log secrets.
- Provide synthetic-only local setup and repeatable bootstrap; no credentials committed to source.
- Provide migration/backfill/rollback and release evidence appropriate to existing users and database rows.
- Establish the **minimum Platform Control Plane foundation**: platform administrator identity/roles, protected platform routes, basic tenant lifecycle, platform staff foundation, platform audit, operational overview, separation from customer organisation administration, and support-access architecture/approval controls. No automatic platform access to customer operational data. See section 15.

### Included only if required to meet Must acceptance

- Organization creation may be a controlled setup workflow, but the first slice may use a documented, repeatable synthetic seed as allowed by the MVP scope. If creation is enabled, organization and initial administrator membership must be atomic and idempotent.
- Minimal multi-organization membership resolution for a user who has more than one membership, subject to the human-selected session/active-organization policy. Switching is never accepted as authority without membership validation.

### Excluded / later enhancements

- MSP delegation, support impersonation, tenant switching across customers without an explicit grant, or any implicit/global platform role with customer-data access. Future support access requires a separately approved scoped grant model with purpose, target organization, allowed actions, expiry/revocation, and audit trail.
- The Release 0.2 **minimum** Platform Control Plane (section 15) is in scope; advanced platform/commercial and MSP modules remain excluded. The control plane must not introduce a standing cross-tenant data path.
- Enterprise SSO implementation, MFA enrollment/challenges, step-up authentication, SCIM, identity federation administration, fine-grained permission editor, custom roles, and account self-service recovery unless a decision makes one a Release 0.2 gate. This release must be **MFA/SSO-ready** at its boundaries without claiming either is implemented.
- Billing, subscriptions, customer-scale onboarding, commercial support operations, SLAs, or production launch claims.
- Operational assets/incidents, infrastructure integrations, privileged commands, autonomous remediation, AI-driven actions, or real client/production data.
- Production hosting, certification, external penetration test, availability commitment, or residency/compliance claim. Hosting and residency decisions are planning prerequisites where they constrain identity/data design, not authorization to deploy.

## 4. Epics, stories, and acceptance criteria

### EPIC 0 — Resolve identity and tenancy decisions (P0 prerequisite)

**Outcome:** Engineering has a human-reviewed, implementable identity and session direction and documented data-flow assumptions.

**US-0.1 (P0):** As a product/security reviewer, I need the provider, session, bootstrap, role, and hosting decisions recorded so the implementation has no hidden authority assumptions.

- **Acceptance:** Applicable decision register entries D1–D8 and D4A each have an accountable decision owner, recorded decision, date, and constraints before dependent work begins. Until then, affected tasks remain BLOCKED/decision-pending.
- **Acceptance:** The planned architecture document at `docs/architecture/identity-access-architecture.md` specifies trust boundaries, account and membership lifecycle, provider adapter boundary, request flow, RLS context setting, and threat cases; its status clearly distinguishes proposed design from implementation evidence.

### EPIC 1 — Bind a verified identity to an account and lifecycle (P0 / Must)

**Outcome:** A provider-authenticated identity maps unambiguously to an enabled OpsPilot account, with safe lifecycle operations.

**US-1.1:** As a user, I need authentication to resolve to one local account so my access and audit activity have a stable actor.

- **Acceptance:** A valid provider identity maps only by the configured stable `(issuer, subject)` pair (or approved provider equivalent); email is not used as the immutable key.
- **Acceptance:** Untrusted, missing, malformed, wrong-issuer, wrong-audience, invalid-signature, expired, or disabled identities receive no protected access.
- **Acceptance:** Account linking cannot silently attach an identity to an existing account solely because an email string matches; explicit safe linking or provisioning rules are documented and tested.
- **Acceptance:** Error responses do not disclose whether a particular account exists.

**US-1.2:** As an administrator/operator, I need controlled provisioning and suspension so account lifecycle changes take effect predictably.

- **Acceptance:** Only the selected bootstrap/provisioning mechanism can create the initial privileged account; repeat execution is idempotent and cannot grant privilege to an arbitrary caller.
- **Acceptance:** A suspended/disabled account and a removed/inactive membership are denied on the next authorization evaluation; session invalidation timing is explicit and verified.
- **Acceptance:** The implemented lifecycle transitions and recovery path are documented; no user can elevate their own status or role.

### EPIC 2 — Establish and revoke sessions (P0 / Must)

**Outcome:** Users have a usable session with explicit expiry, revocation, and browser protections.

**US-2.1:** As a user, I want to establish a session after valid authentication so protected product routes are available.

- **Acceptance:** Valid authentication establishes the chosen session; invalid authentication returns a generic denial. Protected API calls without a valid session return 401 (or the documented equivalent).
- **Acceptance:** Cookie/token settings, CSRF handling, expiry, renewal, and storage follow the selected session design; secrets are not exposed to browser script or logs where the chosen design can prevent it.
- **Acceptance:** Session policy values are explicit configuration/documentation, not unspecified defaults.

**US-2.2:** As a user, I want to sign out so the session cannot be reused.

- **Acceptance:** After sign-out, reuse of the ended session is rejected on the next protected request, including when replayed from a second client.
- **Acceptance:** Expired, revoked, malformed, and tampered session material is denied. Concurrent-session behavior follows the recorded policy.

### EPIC 3 — Resolve membership and authorize actions (P0 / Must)

**Outcome:** Each organization operation is checked against the authenticated user’s current membership and explicit permission.

**US-3.1:** As a member, I need the server to select only an organization where I have active membership so browser input cannot grant tenant access.

- **Acceptance:** Missing, inactive, or absent membership denies access to organization-scoped routes. A user with multiple authorized organizations can act only in a membership they hold; behavior for selecting among them follows D5.
- **Acceptance:** Forged organization IDs in path, query, header, or body never authorize access by themselves.
- **Acceptance:** Role changes and membership revocation are reflected within the documented policy window; tests establish the actual bound.

**US-3.2:** As an organization administrator, I need only authorized membership actions so I can administer my organization without affecting another.

- **Acceptance:** The proposed minimal role-to-permission matrix is explicit (D6); each protected operation maps to a named permission and tests cover allow and deny cases.
- **Acceptance:** A member cannot grant roles, create memberships, or change organization ownership unless the permission matrix explicitly grants that operation.
- **Acceptance:** No platform-wide or MSP customer-data permission is introduced as an undocumented shortcut.

### EPIC 4 — Enforce trusted tenant context through API and RLS (P0 / Must)

**Outcome:** Request identity, membership, application authorization, and database tenant context form one tested server-controlled chain.

**US-4.1:** As a reviewer, I need one auditable FastAPI dependency/service boundary so each protected handler receives a verified principal and authorized organization context.

- **Acceptance:** Protected route dependencies verify the configured identity/session, resolve account state, active membership, and required permission before the handler executes.
- **Acceptance:** Anonymous health/liveness/readiness routes remain explicitly allowlisted; an accidental unprotected business route is detected by route inventory or automated policy test.
- **Acceptance:** Domain handlers do not independently trust tenant IDs from request payloads or duplicate incomplete authorization logic.

**US-4.2:** As a tenant, I need database policies to constrain data access even if a query omits an application filter.

- **Acceptance:** The existing `set_tenant_context(session, tenant_id)` trust gap is removed: only a trusted server-side principal plus validated active membership can produce the transaction-local context; no route accepts caller-chosen context as authority.
- **Acceptance:** Tests connect as the least-privileged runtime DB role (never owner, admin, superuser, or `BYPASSRLS`) and demonstrate RLS enabled/forced and scoped for all tenant-owned tables in the release schema.
- **Acceptance:** Context is transaction-local and cleared on commit/rollback or connection reuse; absent context denies tenant rows.
- **Acceptance:** Organization A cannot read, insert, update, or delete organization B records by changing URL/body/header/query fields or by attempting to set the GUC through any exposed API path.

### EPIC 5 — Deliver session-aware web workflows (P0 / Must)

**Outcome:** Users can understand and complete sign-in, protected navigation, and sign-out without client-side authority assumptions.

**US-5.1:** As a user, I need clear sign-in and session states so I can enter the product safely.

- **Acceptance:** The app handles loading, authenticated, unauthenticated, expired-session, denied/no-membership, and API-unavailable states without blank screens or secret/internal detail disclosure.
- **Acceptance:** Protected pages redirect or render a clear sign-in/denied state; server/API authorization remains effective when a user bypasses UI navigation or calls the API directly.
- **Acceptance:** Sign-out clears the client-visible session state and server-side session validity; browser back/replay does not restore protected API access.
- **Acceptance:** Keyboard operation, labels, focus behavior, and narrow-screen sign-in usability pass documented UI checks.

### EPIC 6 — Audit and prove the boundary (P0 minimum; audit extensions P1)

**Outcome:** Security-relevant outcomes are reviewable and the critical workflows have independent evidence.

**US-6.1 (P0 minimum):** As a security reviewer, I need essential identity and authorization events recorded without credentials.

- **Acceptance:** Successful and failed sign-in, sign-out/revocation, denied protected access, and privileged account/membership/role changes emit structured audit events with actor when known, action, timestamp, outcome, and organization when applicable.
- **Acceptance:** Tests assert passwords, tokens, session identifiers, secrets, and full credential payloads are absent from audit records and application logs.
- **Acceptance:** Audit-write failure behavior for a security-critical change is specified; privileged mutation does not report success if required audit persistence fails.

**US-6.2:** As QA, I need repeatable positive and negative evidence so release acceptance reflects behavior.

- **Acceptance:** Unit, API integration, database RLS, and browser checks cover the negative test matrix in section 7 using synthetic identities and disposable data.
- **Acceptance:** Evidence records environment, commands/scenarios, results, and unresolved gaps; implementation-agent claims alone do not close the gate.

## 5. API and UI product contract

Exact route names are an implementation decision for architecture review; the minimum contract is:

| Capability | API behavior | Web behavior |
|---|---|---|
| Session establishment | Authenticate through selected provider/session boundary; return no credential secrets in response body | Sign-in form or approved provider redirect; generic failure state |
| Current identity/context | Return minimal account/session state and authorized organization choices, if supported | Resolve session on load; show only server-provided allowed context |
| Sign-out/revoke | Revoke/invalidate current session; idempotent behavior documented | Clear local state and navigate to public entry |
| Organization context | Validate requested active organization against authenticated membership; preferably derive from server session or validate an explicit selector | Never present arbitrary tenant input as authority; multi-org selection only among returned memberships |
| Protected domain route | FastAPI dependency enforces authentication, account state, membership, and permission before service call | Route guards improve navigation only; API remains authoritative |
| Liveness/readiness | Preserve current anonymous health contract and avoid sensitive detail | Show service availability without exposing infrastructure internals |

FastAPI OpenAPI must describe authentication requirements, status/error semantics, and schemas. API responses must not expose provider tokens, internal database details, or unnecessary identity claims. The browser must not connect directly to PostgreSQL.

## 6. Work breakdown and dependency order

Priority: P0 blocks the release outcome; P1 is included if it does not weaken or delay P0; P2 is later. Owners are proposed role assignments under the UTS task protocol, not approvals or confirmed staffing.

| Order / task | Priority / proposed owner | Objective and deliverable | Depends on | Completion evidence |
|---|---|---|---|---|
| T0 Decisions D1–D7 | P0 / PM-001 with human decision owners; SEC-001 input | Record identity/session/hosting/bootstrap/role/MSP boundary decisions | None | Decision log completed; blocked choices identified |
| T1 Identity/access architecture | P0 / CTO-001 with ENG-001/002/003 and SEC-001 | Create `docs/architecture/identity-access-architecture.md` with sequence/data flows, threats, lifecycle, permissions, RLS trust chain, and migration strategy | T0 | Architecture reviewed; open questions explicit; no claim of approval unless recorded |
| T2 Data model and migration plan | P0 / ENG-003 with SEC-001 | Map existing `identity_subject` text, `org_members.role` text/status, organization/audit relations to normalized identity, lifecycle, membership, and role/permission model; define safe migration/backfill and downgrade strategy | T1 | Dry-run report on synthetic snapshot; reconciliation and rollback criteria met; **migration and role provisioning independently reviewed (sequence step 2)** and RLS policy composition/privileges reviewed (step 3) before T3 starts |
| T3 Auth/session boundary | P0 / ENG-001 with SEC-001 review | Implement selected provider integration behind a narrow adapter, principal construction, account lifecycle, session establishment/revocation, and safe bootstrap | T1, **T2 completed including the reviewed migration and corrected RLS/privileges (steps 2–3)** | Auth/session positive and negative API cases pass |
| T4 Authorization and tenant context | P0 / ENG-001 + ENG-003, SEC-001 review | Add reusable FastAPI dependencies/services; resolve memberships/permissions; replace caller-selectable context path; apply transaction-local RLS setting only from trusted context | T2, T3 | forged tenant matrix denied; least-privilege RLS integration evidence |
| T5 Audit events | P0 minimum / ENG-001 + ENG-003 | Persist security events and redact sensitive values; define failure behavior for privileged mutation | T2, T3, T4 event contract | Event assertions and failure-path tests pass |
| T6 Web authentication journeys | P0 / ENG-002 | Build sign-in/session loading/protected navigation/denied states/sign-out | T3 API contract; T4 authorization semantics | Browser flow and API-bypass checks pass |
| T7 Integration and independent QA/security | P0 / QA-001, SEC-001; implementation owners support | Run traceable synthetic end-to-end, adversarial tenant, migration, UI, and regression checks | T2–T6 | Evidence matrix complete; critical/high defects resolved or gate held |
| T8 Controlled rollout and decision review | P0 before release acceptance / PM-001, QA-001, accountable human | Stage migration and feature activation; review health/evidence and rollback readiness | T7; release authority decision | Recorded go/no-go and actual observed evidence; no implied approval |

Parallel work: T2 schema mapping and T3 provider/session **design** may be refined in parallel after T1's contracts are stable; web implementation may prepare UI states against a reviewed API contract, but must not invent auth semantics. T4 depends on the verified principal/account model. QA test design can start during T1 and become executable as contracts land.

**Mandatory dependency order (corrected 2026-11-26):** design refinement may overlap, but **implementation may not**. Database design and reviewed migration provisioning must precede dependent identity/session implementation:

1. Finalise identity/session database design (T2 design).
2. Redesign and independently review migration and role provisioning (T2 migration; replaces the draft `0003`).
3. Review and correct RLS policy composition and database privileges (T2/T4 database side).
4. Implement the FastAPI identity/session boundary (T3/T4).
5. Verify authentication, session lifecycle, CSRF, and tenant isolation (T4/T7 evidence).
6. Independently review the completed identity/session boundary (T7).
7. Begin Platform Control Plane implementation (section 15, PCP-1 onward).

Steps 1–3 are gating: T3 implementation must not start on a contract alone. Control-plane tables are introduced in appropriately scoped migrations, never bundled into the identity migration.

## 7. Negative security and lifecycle test matrix

All tests use synthetic accounts, organizations, and data. Denial means no protected data is returned or mutated; responses should avoid leaking resource existence where policy requires.

| Area | Adversarial case | Expected measurable result |
|---|---|---|
| Identity verification | Wrong issuer/audience, bad signature, malformed claim, expired token/session | 100% denied; no protected handler side effect |
| Identity mapping | Same email with different issuer/subject; unknown identity; ambiguous/link attempt | No silent account collision or privilege attachment; explicit safe provisioning rule applied |
| Account lifecycle | Disabled account reuses unexpired session; user attempts self-reactivation or privilege change | Denied according to documented revocation bound; no state change |
| Session | No cookie/token, tampered token, expired/revoked session, replay after logout, CSRF attempt where applicable | Protected route denies; logout replay denied on next request; no unintended mutation |
| Membership | No membership, inactive membership, removed membership, member requests admin operation | Denied; no database write |
| Tenant selector | A-member requests B via path, query, body, header, alternate casing, duplicate/conflicting values | 100% denied or safely constrained to A; B records unchanged |
| RLS context | Missing context; stale context on pooled connection; attempted arbitrary GUC selection; rollback/commit reuse | No tenant rows visible without trusted context; no context leakage between transactions; no exposed route can select arbitrary tenant |
| Data operations | Cross-tenant read, create with B org ID, update/delete B record, cross-tenant FK/reference | Denied at API and database boundary; B fixture unchanged |
| Routes | New API route accidentally omits auth/permission dependency | Automated route inventory/policy check fails build or test |
| Audit/logging | Failed and successful auth, denied access, privileged change; inject token/password-like values | Required event fields present; zero credential/session-secret occurrences in audit/log output |
| MSP boundary | Platform operator or member attempts customer-wide access with no explicit grant model | Denied; no implicit support access or cross-tenant listing |

## 8. MFA/SSO readiness and future MSP capability

MFA/SSO readiness in R0.2 means the internal identity boundary does not make a specific password provider the domain identity, local account keys are provider-neutral, provider claims are validated at one adapter boundary, authentication strength/context can be represented without leaking provider details, and session creation can consume verified authentication results. It also means the UI/API can redirect or report provider outcomes through stable interfaces. It does **not** mean MFA, SSO, federation, SCIM, or recovery is implemented or tested unless D1 explicitly brings a named capability into Must scope.

MSP readiness means preserve the concepts needed for future explicit, tenant-scoped support grants and avoid assuming one global customer role. It does not authorize or implement delegated MSP access. Any future grant should identify the support principal, target organization, allowed actions, purpose/ticket, start/expiry, revocation state, and audit events; tests must prove access outside the grant scope and time window is denied. The grant model and MSP release boundary require a separate decision and architecture/security review.

## 9. Migration, backfill, rollout, and rollback

Current-state constraints to address before migration design is finalized:

- No authentication is implemented.
- `identity_subject` is unbound text and must not be assumed provider-verified or globally unique.
- `org_members.role` is text and `status` exists; accepted values, ownership, uniqueness, and current record quality must be inventoried.
- RLS trusts caller-selectable `app.tenant_id`; fixing application context alone is insufficient unless no untrusted runtime path can set arbitrary tenant scope and database policy behavior is verified.
- QA records existing organization/member/audit persistence and RLS policy tests, but explicitly does not claim authenticated tenant isolation.

### Planned migration/backfill sequence

1. Inventory current synthetic/local rows and constraints; take a recoverable database backup/snapshot before any environment migration. Do not use real customer data for dry runs.
2. Additive schema phase: introduce normalized identity/provider key constraints, explicit account lifecycle state if selected, and constrained role/permission representation. Preserve existing rows and old columns during compatibility window; do not map legacy text to privileged roles without an explicit allowlist and review.
3. Reconciliation: classify every existing `identity_subject` as unverified legacy data unless provenance proves otherwise. Do not auto-link by email. Quarantine, leave unlinked, or map only through an approved deterministic rule. Map known role values via explicit table; unknown values become denied/inactive pending review, never silently elevated. Reconcile orphan memberships and duplicate identities before enforcing new constraints.
4. Dry run on a disposable synthetic database: report row counts, duplicates, unknown roles/statuses, orphan rows, and expected account links. Acceptance: every row is accounted for; zero unexplained privilege grants; migration is repeatable and fails safely on unresolved ambiguity.
5. Enforce new constraints/policies and trusted context in a subsequent reviewed migration/deployment step. Run API/RLS adversarial suite with runtime role before enabling protected workflows.
6. Roll out behind an explicit feature/configuration gate if available: migrate first, enable for synthetic/local cohort, observe auth denials, session behavior, audit writes, and readiness; expand only after recorded human go/no-go.

### Rollback and recovery

- Prefer forward-compatible additive migrations. Before enforcement, retain old data and take a verified backup. Define and exercise database restore on a disposable copy before any production-like migration; production is outside this plan.
- If auth/session or authorization behavior fails, disable the new protected workflow/feature gate and restore service to a safe deny state. Never roll back to caller-selected tenant context or open protected routes as a recovery shortcut.
- Schema rollback must preserve identity and membership records. If a destructive downgrade cannot be proven lossless, use a forward corrective migration or restore from backup with a documented data-loss window rather than an unsafe automatic downgrade.
- Release rollback acceptance: rollback procedure is rehearsed on synthetic data; row counts and referential integrity reconcile; no plaintext credentials/session secrets were persisted; all protected routes remain denied while auth is unavailable.
- Any real production rollout, backup operation, destructive data change, or privileged account creation requires separately authorized controlled operations and is not authorized by this plan.

## 10. Release gates and evidence

Release 0.2 remains unaccepted until QA-001 independently records evidence for all Must criteria, including:

- Requirements traceability from stories to API contracts, migration steps, and test evidence.
- Clean-database migration plus legacy-row synthetic backfill/reconciliation dry run and recovery rehearsal.
- Authentication/session lifecycle API tests and browser sign-in/protected-route/sign-out flows.
- Permission allow/deny matrix and route inventory.
- Cross-tenant read/write denial and transaction-context cleanup under the least-privileged runtime DB role.
- Audit event content/redaction and required-write failure behavior.
- Regression of health/readiness, persistence, existing RLS behavior, web/API integration, and setup documentation.
- Security review of identity linking, bootstrap, CSRF/session controls, logs, role mappings, and the GUC/RLS trust chain.
- Defect register with reproduction, severity, expected/actual outcome, and disposition. A successful build alone is not acceptance evidence.

QA approval and release go/no-go are human/accountable decisions; none are asserted here.

## 11. Decision register — technical disposition for this phase

On 2026-11-26, UTS selected the following technical dispositions for bounded implementation, subject to independent security, database and QA review. This authority does not approve a vendor contract, spend, legal/data-processing terms, production hosting, external communications, or production deployment.

| ID | Decision needed | Why it matters / default constraint until decided |
|---|---|---|
| D1 | **Resolved technically:** implement standard OIDC Authorization Code + PKCE behind one configured issuer/audience; keep domain identity keyed by `(issuer, subject)`; provider/vendor remains unselected and login stays disabled until credentials and terms are approved. | No vendor-specific domain dependency, requester-supplied issuer, discovery URL, or JWKS URL. Commercial/provider approval remains outstanding before external login is enabled. |
| D2 | **Resolved for this phase:** local Docker Compose development only; no production host, region, residency, or spend decision. | Does not authorize deployment or support any production/residency claim. |
| D3 | **Resolved:** no invitations or public self-service provisioning in R0.2. Bootstrap an exact verified issuer/subject through a documented, one-time operator CLI procedure, with idempotence and audit; no email-based linking. | Unknown identities remain denied. Operator must verify the subject out-of-band; no first-admin HTTP endpoint. |
| D4 | **Resolved:** opaque 256-bit random host-only `Secure; HttpOnly; SameSite=Lax` cookie, server-side SHA-256 digest only, 30-minute idle / 12-hour absolute expiry, rotate on renewal, revoke on logout, revalidate account/membership/role every protected request, synchronizer CSRF token plus exact Origin checks on unsafe methods, one-time state/nonce and PKCE S256 for OIDC. | Local technical default, not an operational SLA. Login/session remains disabled until issuer/client credentials and callback origin are configured. |
| D5 | **Resolved:** an operator with database/migration access runs a one-shot CLI bootstrap for a verified `(issuer, subject)`; the command refuses an existing or conflicting mapping, creates no password, and writes a global audit event. | No hard-coded secret or public bootstrap race. Requires synthetic data for development. |
| D6 | **Resolved:** organization roles are `owner`, `admin`, `member`, `viewer`; no platform role in the R0.2 customer-data path. `owner`/`admin` manage memberships only through future explicit routes; `member` has operational read/write, `viewer` read-only; all other capabilities deny by default. No membership-management routes in this implementation slice. | Legacy role values are not elevated by name; unrecognized mappings are quarantined. Owner transfer/last-owner invariants require tests before management routes are added. |
| D7 | **Resolved:** MSP delegation, impersonation, parent-organization access, and cross-customer support are excluded from R0.2. | Any future delegated access requires a separate grant model, ADR, tests and approval. |
| D4A | **Partially resolved:** minimal allowlisted append-only audit schema; local development stores events without automated deletion; no retention or export promise. | Human/legal decision on retention, legal hold, export and operational ownership remains before production. |
| D8 | **Resolved for this phase:** MFA, enterprise SSO provisioning, invitation delivery, and customer self-service organization creation are not R0.2 gates; OIDC boundary remains compatible with future MFA/SSO claims. | Do not claim MFA/SSO implementation or production onboarding readiness. |

Technical residual: the API process will hold a narrowly scoped tenant DB credential and a separate auth DB credential in this phase. This separation limits each credential's grants but does not isolate a compromised FastAPI process or contain arbitrary SQL under the tenant credential. This is accepted for local/non-production implementation only; production activation requires a fresh threat-model decision and may require resolver process isolation.

## 12. Risks, assumptions, and status

- **Critical security risk:** present RLS GUC is caller-selectable. No authenticated tenant isolation is currently established. R0.2 must close and test this before protected organization workflows are accepted.
- **Identity data ambiguity:** legacy subjects and free-text roles may not have trustworthy provenance or normalized values; preserve, reconcile, and deny ambiguous cases rather than infer privilege.
- **Provider and session choices unresolved:** selecting late can force schema or UX rework; D1–D5 gate dependent implementation.
- **Commercial uncertainty:** organization membership is a foundation for future SaaS/MSP workflows, but the target customer, identity requirements, hosting market, and commercial model have not been validated here.
- **MVP source status:** MVP scope and architecture are proposed documents; their requirements inform this plan, but this plan does not claim stakeholder validation, QA release closure, or architecture approval.
- **No autonomous remediation:** identity capability does not expand the product's authority to execute infrastructure changes.

**Historical plan status (last reconciled in December 2026):** UTS selected the technical baseline and authorised bounded local/non-production implementation. This plan records the Release 0.2 workstream and its original acceptance boundaries; it is not the current product roadmap or release status. The current product baseline is MVP 3, merged to `main`; see the [MVP 3 acceptance report](../quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md) and [product scope](MVP-SCOPE.md). UTS declared Release 0.1 complete and published it at `02c5cb8` / `v0.1.0`; QA-001 records the separate independent QA gate as OPEN / NOT APPROVED because browser evidence was unverified at that time. A UTS release declaration is separate from QA approval. Historical evidence has not been changed or relabelled.

## 13. Initial independent review findings (historical; superseded by section 14 where noted)

Security, Backend/API, Database, and QA specialists independently reviewed the initial planning draft and each returned **Approve with changes**. Their reviews were read-only. The gates below record what reviewers found at that revision. Section 14 supplies the closure proposal; all findings from the second review must be resolved before implementation.

| Gate | Required decision/artifact | Blocks |
|---|---|---|
| G1 Identity resolver | Exact verified `(issuer, subject)` to account lookup schema, grants/policies and behavior for unknown, duplicate, disabled identities; no broad `BYPASSRLS` | Any authenticated account/session flow |
| G2 RLS composition | Effective command-by-command policy truth table for membership and organization discovery, grants, column visibility, and proof against permissive-policy OR broadening | Tenant-scoped protected endpoints |
| G3 Principal transaction | Explicit SQLAlchemy unit-of-work boundary: no DB transaction held across OIDC network calls; identity/session validation and principal bootstrap use short deliberate transactions; user and tenant GUCs plus protected work share the authorized transaction; rollback/cleanup behavior defined | Any protected DB request |
| G4 Browser/API topology | Public origin, API network reachability, trusted proxy headers, CORS, and executable same-origin proxy contract including cookies, methods, bodies, statuses and selected response headers | Browser auth and proxy-backed protected UI |
| G5 Auth/session contract | OIDC validation/replay rules; endpoint and error contracts; CSRF token and origin rules; idle/absolute expiry, rotation, concurrency and revocation semantics | Authentication implementation and acceptance |
| G6 Permission/bootstrap | Route inventory, permission matrix, legacy-role mapping, first privileged-account ceremony and self/peer role-change limits | Any privileged workflow or legacy privilege mapping |
| G7 Lifecycle/audit | Account and identity-link transitions; global versus tenant audit event storage, bounded allowlist, retention/read controls, and fail-closed actions | Account/membership administration and production readiness |
| G8 MD commercial/scope decisions | Provider/operating model, budget/residency/data terms, provisioning channel, and MFA/SSO/org-creation gates | Only the features dependent on each decision; no provider or external invitation is enabled before approval |

### Review findings incorporated into acceptance planning

Add independent negative cases for issuer/audience/signature/algorithm/time/nonce/state/PKCE, replay, JWKS/discovery trust, safe redirects, key rotation, and account linking. Require no session and no secret leakage on each denial. Session acceptance now explicitly includes expiry, rotation, logout, disabled account, membership/role changes, concurrent sessions, IdP outage during logout, and database outage. CSRF tests cover absent/invalid tokens and cross-origin unsafe methods.

Tenant isolation acceptance requires paired synthetic organizations and asserts both response and absence of unauthorized data mutation, through proxy and direct API. It includes forged tenant selectors, no/suspended membership or account, inactive organization, lower-role privilege escalation, organization-admin attempts at cross-organization/platform access, and the actual runtime DB role. Database tests inspect policy composition, self-membership and organization discovery, both commit/rollback cleanup and pooled-connection reuse. These are authenticated API tests; existing RLS tests that set `app.tenant_id` directly do not satisfy them and do not prove arbitrary-SQL containment.

The browser acceptance path must use a deterministic OIDC provider/stub and exercise redirect, callback, cookie flags, protected route, proxy forwarding, direct API denial, logout, CSRF and unavailable API/session store states. Audit checks inspect both storage and logs for secrets and require explicit failure behavior for high-risk writes. Migration evidence inventories and accounts for every legacy row, ambiguous identity, role/status, duplicate and orphan; runs against empty and synthetic legacy schemas; and distinguishes a verified backup restore from schema downgrade.

### Backend/API and database implementation constraints

- FastAPI needs an explicit request-scoped unit-of-work implementation; the current `get_db_session()` does not by itself define the required begin/commit/rollback policy. Do not keep an open DB transaction while calling the IdP.
- The existing Next.js route only proxies readiness. Release implementation must specify/build a bounded `/api/v1/*` pass-through; it must not manufacture trusted identity headers. A host-only cookie belongs to the browser-visible web origin, so direct browser access to a distinct API host is not assumed.
- The self-membership policy cannot simply be added as another permissive policy: PostgreSQL ORs permissive policies. Specify effective policies for each command and ensure organization discovery reveals only necessary metadata for the resolved account. The pre-`app.user_id` identity lookup remains a separate blocking design problem.
- Legacy `identity_subject` values are not provider-verified identifiers. No email matching or inferred role elevation is allowed. Unknown, duplicate, orphaned, or ambiguous mappings remain unlinked and denied pending an accountable evidence-based reconciliation rule. Do not map legacy `owner` into elevated permissions by name alone.
- Keep audit runtime permissions append-only (test UPDATE/DELETE denial); decide storage/access/retention for pre-organization login failures and behavior when required audit writes fail.

### Disagreement resolution

There was no disagreement on the target trust boundary. Reviewers converged that FastAPI must derive tenant context from verified identity plus active membership, RLS is defense in depth, and custom GUC values are not authenticated principals. At the initial review, identity lookup, policy composition, session/CSRF specifics and measurable evidence were unresolved. Section 14 proposes mechanisms for those issues; they are not cleared until the second independent review confirms closure. MD's provider, commercial, residency and business-scope decisions remain reserved.

The R0.1 record is reconciled: the MD release status is complete/published; the independent QA assessment remains OPEN / NOT APPROVED because browser evidence was blocked. The release declaration is not interpreted as an explicit QA sign-off or as evidence the browser criterion passed. QA-001 preserves the historical evidence and records this distinction.

## 14. Release 0.2A closure decisions and execution contract

This is the current proposed closure baseline and supersedes earlier “mechanism unresolved” wording where it specifies a concrete proposal. It remains subject to fresh independent Security, Backend/API, Database, and QA review plus Managing Director approval. No reviewer or this plan authorizes coding.

### Identity bootstrap and RLS

Proposed approach: normalized global `auth.accounts` and `auth.external_identities`, exact unique `(issuer, subject)`, plus `auth.resolve_verified_identity(issuer, subject)` as a `SECURITY DEFINER` SQL function. A dedicated `NOLOGIN`, `NOSUPERUSER`, `NOBYPASSRLS` function owner is not table owner and has only column SELECT on mapping/account state under forced RLS policies granted to that role. `opspilot_auth_login` gets function EXECUTE through a dedicated auth pool; `opspilot_app` has no auth schema/function/table access. Function has fixed `search_path = pg_catalog, auth`, explicit qualified object references, no dynamic SQL, bounded inputs, no PUBLIC execute, and no writes. It returns exactly one active account UUID only for exactly one mapping; unknown, duplicate/conflicting, or disabled mapping returns no row. No email output or email-based lookup. Independent DB review must verify effective ownership/grants/policies before implementation.

The function does not verify OIDC. FastAPI validates issuer, audience, signature/algorithm, time, nonce, state, PKCE and callback before calling it. Only `opspilot_auth_login` can execute auth functions through its separate pool. A match/no-match response is a pairwise existence oracle. Compromise of that credential can query guessed pairs; ordinary `opspilot_app` SQL cannot execute auth functions, although it can set tenant GUCs. Full application-process compromise reaches both pools. This is least-privilege database access, not SQL-injection containment or a non-enumerating oracle. MD must accept this residual or require a separately credentialed process before coding.

After identity resolution, set transaction-local `app.user_id` from returned account UUID, then discover only that account's memberships and minimal org metadata. Membership SELECT uses a single explicit predicate with tenant path OR self-account path; never add a second permissive self-policy. Membership DML remains tenant-only with distinct `USING`/`WITH CHECK`. Organization discovery uses metadata-only view/function filtered by active membership for `app.user_id`; no direct org table enumeration without tenant context. Final SQL must include every policy/role/command and truth table. Missing context matches no rows; malformed UUID aborts and rolls back.

`opspilot_app` has no DDL, role membership, table ownership or `BYPASSRLS`; tenant tables get only required DML, identity tables no direct SELECT, sessions through hash-scoped functions, global audit insert only, tenant audit SELECT/INSERT only. Migrator is separately controlled. Audit reader is a separate controlled identity. Context is transaction-local; the request transaction is closed before connection return and verified after commit, rollback and same-connection pool reuse.

### API and transaction contract

Use the endpoint contracts in `identity-access-architecture.md`: GET OIDC start creates short-lived state/nonce/PKCE and redirects only to configured issuer; callback consumes state once and validates protocol before identity resolution; GET current session is read-only; POST logout/renew and active-organization selection require CSRF; membership discovery returns only the user's organizations. Protected route dependency validates session/account, opens a short unit-of-work, sets `app.user_id`, validates active membership and named permission, sets `app.tenant_id` from the database membership row, runs tenant work and audit, then commits once. Any error rolls back. Never hold a DB transaction during IdP network calls. Client organization UUID is only a selector.

Browser uses HTTPS same-origin web host and host-only cookie. Next.js/ingress passes `/api/v1/*` without identity headers; FastAPI remains authoritative. Keep API private-network-only where possible. Direct API clients must present opaque session and CSRF proof. No cross-origin browser API initially. Proxy method/body/query/cookie/status/selected-header behavior, multiple Set-Cookie handling and trusted ingress addresses are implementation prerequisites.

### Session, audit, and provider proposals

Selected session defaults for this phase: CSPRNG 256-bit opaque ID; only its SHA-256 digest stored; 30-minute idle, 12-hour absolute expiry; rotate on login/renewal; current-session logout; revalidate account/membership/permission each request. Cookie `__Host-opspilot_session; Secure; HttpOnly; SameSite=Lax; Path=/; no Domain`. CSRF synchronizer token plus exact Origin on unsafe methods; missing Origin is rejected. Local development override must be explicit and loopback-only. These are technical defaults, not production service commitments.

Global security and tenant audit streams are separate. Allowlisted events have DB timestamp, correlation UUID, event/outcome/reason enum, actor account where known, organization only after validation, opaque target ID and bounded metadata. No claims, passwords, tokens, codes, raw cookies/session IDs, or arbitrary client JSON. Runtime append-only. Sensitive state change and required audit insert commit atomically or both roll back. Retention, export and operational reader require security, legal and UTS management decisions.

**Audit gap (verified 2026-11-26):** draft migration `0003` cannot satisfy QA-001 `AUD-01..03`. Its `global_audit_events.event_type` CHECK allows only `login_succeeded` and `session_revoked`, it creates no tenant audit writer, and it revokes `SELECT` plus all DML on `audit_events` from `opspilot_app`. T5 therefore depends on a separately reviewed audit migration; the gap is not closed by documentation.

Recommend ZITADEL Cloud as first due-diligence candidate, not selected: public pricing currently lists Free 100 DAU and Pro starting $100/month with 25,000 DAU included. Auth0 Free lists up to 25,000 MAU and five orgs but feature packaging varies; Clerk Free includes bounded B2B organizations and Pro includes an enterprise connection, though its frontend/session defaults are less aligned with FastAPI ownership; Cognito has a 10,000 direct/social MAU Lite/Essentials free tier but 50 MAU for SAML/OIDC federation; WorkOS AuthKit is free up to 1M MAU with SSO/SCIM priced per connection; Keycloak has no software license fee but UTS owns operations. Recheck official pages and features before procurement. ZITADEL region, DPA, subprocessors, support/SLA, SSO/SCIM pricing and exit must be contractually checked. No registration, purchase, or dependency is authorized.

UTS management decisions: provider and legal terms, region/residency, budget/usage forecast, bootstrap owner, permission matrix, invitation delivery, session durations/reauthentication, audit retention/export, MFA/SSO/org-creation release gates, and acceptance of the custom-GUC/application-compromise residual.

### Migration and legacy compatibility

Do not edit migrations 0001/0002. Add auth schema/tables/functions/grants/RLS and nullable membership account link; preserve `identity_subject`. Inventory every legacy row: duplicate subject across organizations, role/status, blank values, orphans, ambiguity. No subject or email auto-link. Unverified rows remain quarantined and cannot authenticate. Mapping requires verified identity proof plus accountable approval with recorded evidence. Dry-run empty and representative synthetic databases; require `source rows = mapped + quarantined + explicitly excluded`, zero unexplained rows, no privilege elevation, referential integrity, unique issuer/subject and tenant/account membership. Keep legacy columns for one reconciliation window; later removal needs separate reviewed migration.

Migration ledger/advisory lock refuses duplicate application and checks schema drift. Rollback is feature disablement to safe deny, forward fix, or approved restore from verified backup. No destructive automatic downgrade or revert to caller-selected tenant context. Test backup restore and schema rollback separately on disposable synthetic data.

### QA linkage and approval status

`docs/quality/QA-001-test-strategy.md` now contains the measurable R0.2 security matrix. Assign every criterion a test ID, API route/permission, schema/policy change and evidence artifact. Every Must passes; no unresolved Critical/High finding; no secret leakage; route inventory complete; migration/recovery evidence reproducible; deterministic browser E2E passes. FAIL, BLOCKED, or NOT VERIFIED is not acceptance. The R0.1 reconciliation records the MD's published-release declaration while preserving QA's OPEN / NOT APPROVED assessment and blocked-browser evidence; neither historical fact is overwritten.

### Fresh-review disposition

The second independent Security, Backend/API, Database, and QA reviews were performed against this proposed closure revision. Their findings are recorded in the Operations Director's closure report. Changes made in this revision supersede the earlier review-only gates where a concrete proposed contract now exists. Any Critical/High finding not explicitly closed below, or any reviewer verdict of not-ready, keeps this plan **NOT READY** for implementation. This section is not approval to code.

## 15. Platform Control Plane minimum foundation — work packages

UTS has approved the Platform Control Plane as a first-class Release 0.2 component ([ADR-006](../architecture/ADR-006-platform-control-plane.md), [platform architecture](../architecture/platform-control-plane-architecture.md)). Release 0.2 delivers only the **minimum foundation**; advanced commercial/MSP modules are later releases.

**Status:** Not implemented. No platform schema, route, permission, or audit capability exists. The identity/session migrations `0003_identity_session_foundation.sql` and `0004_oidc_transaction_store.sql` are unapproved and contain no platform tables; the superseded draft `0003_identity_control_plane.sql` is archived unapproved. Every package below is a **future engineering task**, not a claim of work completed.

**Hard dependency:** PCP packages depend on the Release 0.2A identity/session boundary (T3/T4) being implemented, verified, and independently reviewed. Do not build platform authorization on the archived draft migration, on the current unapproved identity/session migrations, or on the health-only portion of the API.

### 15.1 Work packages

| Package | Scope | Components | Depends on | Acceptance criteria | Required tests |
|---|---|---|---|---|---|
| PCP-1 Platform identity and role binding | Platform staff record, activation/disablement, platform role bindings, server-side resolution | FastAPI auth/platform module; reviewed platform schema; platform audit | R0.2A identity/session | Active platform staff + named role resolved on every request; inactive/unknown staff denied; no client claim trusted | PCP-AUTH-01..04; inactive staff; forged role claim; session revocation |
| PCP-2 Permission catalogue and route register | Fixed `platform.*` permission catalogue; every route mapped to one permission; default deny | FastAPI dependency; docs/QA register | PCP-1 | 100% of platform routes mapped; unlisted action denies; no `organisation.*` implication | PCP-RBAC-01..03; route inventory check |
| PCP-3 Platform staff management | Create/suspend platform staff; assign/remove platform roles; last-admin protection | Platform API; platform schema; audit | PCP-1, PCP-2 | No self-elevation; no last-admin removal without transfer; every change audited | PCP-STAFF-01..04; privilege escalation; audit event |
| PCP-4 Tenant lifecycle | Create/activate/suspend organisation; lifecycle history | Platform API; organisation registry; audit | PCP-2; tenant schema review | Suspension blocks API access immediately; transitions idempotent and audited; no hard delete | PCP-TEN-01..03; suspended tenant denial; session invalidation |
| PCP-5 Global platform audit | Append-only platform/security audit; actor/permission/target/outcome; redaction | Audit schema/functions; FastAPI audit service; controlled reader | PCP-1, PCP-2 | No update/delete by runtime; no secrets; DB timestamp; atomic with sensitive mutation | PCP-AUD-01..03; redaction; audit failure rollback |
| PCP-6 Support grants | Request/approve/revoke; purpose/scope/expiry; no self-approval; break-glass separate | Platform API; grant schema; tenant audit | PCP-2, PCP-5 | Customer data access only with active grant; expired/revoked denied; every action attributed | PCP-SUP-01..05; expired/revoked; self-approval; break-glass |
| PCP-7 Operational overview | Read-only tenant counts, health, alerts, entitlement summary | Platform API; read model | PCP-4, PCP-5 | Read-only; no tenant operational data; no secrets | PCP-OPS-01..02; no tenant data leakage |
| PCP-8 Integrations/flags/operations read | Read-only integration status, feature flags, system operations | Platform API; read model | PCP-2, PCP-5 | Secrets redacted; read-only; audited access | PCP-OPS-03..04; secret redaction |
| PCP-9 Frontend platform shell | Platform navigation, route guards (UX only), denied/expired/no-grant states | Next.js; proxy allowlist | PCP-2..PCP-7 | API remains authoritative; no protected data in denied state; direct API denial works | PCP-WEB-01..03; proxy; CSRF; direct API |

### 15.2 Sequencing

Prerequisite (blocking, in order): (1) finalise identity/session database design; (2) redesign and independently review migration and role provisioning; (3) review and correct RLS policy composition and database privileges; (4) implement the FastAPI identity/session boundary; (5) verify authentication, session lifecycle, CSRF, and tenant isolation; (6) independently review the completed identity/session boundary. Only then:

1. PCP-1 and PCP-2 (identity/roles + permission catalogue from `platform-control-plane-architecture.md` §6.4).
2. PCP-5 (audit) in parallel with PCP-3/PCP-4, because sensitive mutations require atomic audit.
3. PCP-6 (support grants) after PCP-5.
4. PCP-7/PCP-8 (read models) and PCP-9 (frontend shell) last.

Each package must be independently reviewable and must ship with its own tests and evidence. Do not bundle the whole control plane into one task. Control-plane tables ship in their own scoped migrations; do not extend any identity/session migration to carry platform tables, and do not start PCP work against the archived draft migration or before the identity/session boundary is independently reviewed.

### 15.3 Explicit non-goals for Release 0.2

- Billing, invoicing, payment processing.
- Advanced subscription plans, usage metering/analytics.
- Advanced feature-flag targeting.
- MSP commercial management and delegated MSP administration.
- Advanced incident management.
- Enterprise federation, SCIM, advanced policy administration.
- Autonomous remediation.

### 15.4 Open decisions affecting these packages

- Platform operator access scope and support-approval policy.
- Break-glass governance and notification.
- Audit retention/export and reader role.
- Final platform role catalogue and whether `platform_support` is distinct.
- Whether the control plane is feature-gated in R0.2 acceptance.
