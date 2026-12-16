# OpsPilot MVP Product Definition

## Amendment — Release 0.1 / 0.2 scope mapping (2026-11-24)

**Decision authority:** Managing Director (explicit decision recorded in this session).

The Managing Director decided that authentication and authorization are scoped to Release 0.2 and are not Release 0.1 acceptance gates. This amendment supersedes the MVP's Release 0.1 Must mapping for identity, session, authentication, RBAC, and organization workflows. These remain product and security requirements in scope for Release 0.2; they are deferred from Release 0.1 acceptance.

Database schema and migration requirements, including database row-level security (RLS) checks, remain Release 0.1 gates. This amendment changes release mapping only: the existing stories and acceptance criteria below are preserved as requirements and evidence targets for the applicable release. This amendment does not mark the MVP complete or approved; stakeholder validation and approval remain unrecorded.

| Field | Value |
|---|---|
| Work item | PM-001 |
| Level | L1 — Draft |
| Status | Proposed; stakeholder validation and approval not recorded |
| Product | UTS OpsPilot |
| Scope | Application foundation milestone |
| Product owner | Urodin Tech Systems (UTS) |

## 1. Product outcome

Deliver a locally runnable, maintainable OpsPilot foundation that demonstrates a real frontend and API working together, proves the API can reach PostgreSQL, establishes the first organization-scoped domain, and provides a minimal authentication and organization setup path. It must be safe to demonstrate with synthetic data and give engineering a verifiable base for later operational modules.

This milestone establishes a foundation; it does not claim commercial launch readiness, production readiness, or validation by customers or stakeholders.

## 2. Users and value

| User | Need in this milestone | Value |
|---|---|---|
| UTS platform operator / developer | Start and inspect the application stack; see whether API and database dependencies are available | Faster local setup and clearer diagnosis of foundation failures |
| Organization administrator (initial user) | Sign in and establish or access an organization context | Demonstrates the first organization-scoped product workflow |
| Organization member (later in foundation) | Authenticate within an organization and receive only authorized access | Provides the identity boundary required by future modules |
| Product/engineering reviewer | Verify a working application, API, persistence and defined domain | Reduces uncertainty before investment in operational features |

## 3. MVP boundary

### Included

- Next.js and TypeScript application shell with a useful home or sign-in state, loading/error states, and API connection feedback.
- FastAPI application with a documented liveness endpoint and a database-aware readiness check.
- PostgreSQL connection through configuration supplied outside source code; a reproducible schema migration path.
- Initial domain entities for user, organization, membership/role, and audit event, with explicit relationships and ownership boundaries.
- Minimal authentication sufficient for the foundation workflow, secure password handling if passwords are used, and server-side authorization checks.
- Organization context derived from the authenticated principal and membership; never trust a client-supplied organization identifier as proof of access.
- A first-run/demo path using synthetic data only. Clearly label any seeded/demo account and keep credentials out of tracked files.
- Automated checks for critical authentication, authorization, database persistence, and organization isolation behavior.
- Local development guidance sufficient to start the app and dependencies and verify the foundation.

### Excluded from this MVP

- Production remediation, remote command execution, autonomous or AI-triggered changes, runbooks, and privileged infrastructure actions.
- Real client, patient, or production data; live customer integrations or access to customer infrastructure.
- Asset inventory, service monitoring, event ingestion, incident/problem/change management, knowledge base, backup management, and operational reporting.
- AI assistant, model/provider integration, vector search, or AI data ingestion.
- Billing, subscriptions, payments, pricing commitments, customer onboarding at commercial scale, MSP/white-label features, SLAs, and support operations.
- Production deployment, production security certification, regulatory/compliance claims, and availability commitments.
- Optional infrastructure such as Redis, PostGIS, or pgvector unless an approved requirement demonstrates a foundation dependency.

## 4. Modules and ownership boundaries

| Module | MVP responsibility | Boundary / later capability |
|---|---|---|
| Web application | App shell, sign-in/setup affordance, session-aware navigation, API status/error feedback | Operational dashboards and domain workflows are later |
| API/application | Versioned API boundary, configuration, structured errors/logging, health/readiness | Business modules are added behind this boundary |
| Identity and access | Authenticate user, resolve membership and role, authorize server-side | Enterprise SSO, MFA, fine-grained permission editor are later enhancements |
| Organization | Create or establish a synthetic/demo organization and resolve active membership | Multi-organization administration, invitations, self-service onboarding are later |
| Foundation domain | Persist user, organization, membership/role and audit-relevant events | Assets, incidents, integrations and commercial records are later |
| Persistence | PostgreSQL connectivity, migrations, durable records, safe configuration | High availability, data warehouse and advanced spatial/vector storage are later |
| Verification | Automated critical-path checks and repeatable local verification | Full release qualification, load and external penetration testing are later |

## 5. Priority and release classification

Priority uses Must / Should / Could / Later. MVP acceptance requires every Must. Should items are included only if they do not delay or weaken Must criteria; otherwise they move to a follow-up. No Could or Later item is a release gate.

| Priority | Capability |
|---|---|
| Must | Runnable frontend and FastAPI backend; API liveness and database-aware readiness; PostgreSQL persistence and migration; initial user/organization/membership model; authentication; server-side authorization and organization scoping; synthetic data; critical-path automated checks and setup instructions |
| Should | Minimal organization creation/setup flow; basic audit events for authentication and organization membership actions; clear empty, loading and recoverable error states |
| Could | Basic profile display; configurable local demo seed command; lightweight organization switcher when a user belongs to multiple organizations |
| Later | All operational, AI, integration, billing, MSP, production operations and advanced identity capabilities listed in exclusions |

## 6. User journeys

### J1 — Start and verify the foundation (operator/developer)

1. Operator follows the local setup guide and supplies configuration without committing secrets.
2. Operator starts the web app, API and PostgreSQL using the documented development workflow.
3. Operator checks API liveness and readiness.
4. Operator sees the app load and receive a clear API/dependency status.
5. If PostgreSQL is unavailable, readiness reports a safe failure and the interface gives a useful recoverable message; no secret or database detail is exposed.

**Successful outcome:** the stack can be started and dependency connectivity can be distinguished from process liveness.

### J2 — Authenticate and reach an organization context (organization administrator/member)

1. User opens the app and submits valid credentials or uses the documented synthetic demo route.
2. API validates credentials and returns/establishes an authenticated session using the selected implementation's secure controls.
3. The server resolves the user's active organization membership and role.
4. The app displays the signed-in state and organization context.
5. An unauthenticated request is rejected; a user without membership cannot access organization-scoped resources.

**Successful outcome:** the user can prove identity and the server, rather than a browser parameter, determines the allowed organization context.

### J3 — Establish the first organization (first-run setup, if organization creation is in MVP)

1. An authorized first-run user submits an organization name.
2. The API validates the input and creates the organization and initial administrator membership atomically.
3. The app confirms the organization context.
4. A second submission does not create an unintended duplicate for the same operation.
5. An unauthorized user cannot create or administer an organization through a forged request.

**Successful outcome:** an organization administrator can begin with a persistent organization and correctly scoped membership. If the implementation provides only a synthetic seeded organization in the first slice, retain organization creation as Should and document the seed path.

## 7. Epics and user stories

### EPIC-01 — Run and understand the application foundation (P0 / Must)

**Outcome:** An operator can start the product shell and identify application and dependency health.

- **US-01.1 (P0):** As an operator, I want a running web app and API so that I can verify the product is an application rather than a static mockup.
  - **Acceptance:** Given valid local configuration and available dependencies, when I follow the setup guide, then the frontend and API start and the frontend can make a request to the API.
  - **Acceptance:** Given the API is unreachable, when the app loads, then it shows a recoverable connection error without a blank page or leaked internal details.
- **US-01.2 (P0):** As an operator, I want separate liveness and readiness signals so that I can distinguish a running process from a usable database-backed service.
  - **Acceptance:** Liveness returns success while the API process is running, independent of database connectivity.
  - **Acceptance:** Readiness returns success only when the configured PostgreSQL connection can be established; on failure it returns a non-success status and a stable, non-sensitive response.
- **US-01.3 (P0):** As an operator, I want configuration and schema setup documented so that a clean local environment can be reproduced.
  - **Acceptance:** Required settings, migration command and startup steps are documented; no credential value is required to be committed.

### EPIC-02 — Persist the first domain records (P0 / Must)

**Outcome:** Core identity and organization records survive application restarts and have an explicit schema evolution path.

- **US-02.1 (P0):** As an engineer, I want user, organization and membership/role records represented in PostgreSQL so that the product has a durable organization-scoped domain.
  - **Acceptance:** Migrations create the agreed initial entities and relationships on a clean database.
  - **Acceptance:** A valid record can be persisted, read back, and remains present after the application reconnects.
- **US-02.2 (P0):** As an operator, I want schema changes applied through migrations so that environments can be initialized and upgraded consistently.
  - **Acceptance:** A documented migration command applies the schema to an empty database and reports failure clearly when it cannot complete.

### EPIC-03 — Authenticate users safely (P0 / Must)

**Outcome:** A user can establish identity, and unauthenticated access is rejected.

- **US-03.1 (P0):** As a user, I want to authenticate so that the app can provide an identity-bound session.
  - **Acceptance:** Valid credentials establish the configured session; invalid credentials fail with a generic response that does not reveal whether an account exists.
  - **Acceptance:** Protected API routes reject requests without a valid authenticated principal.
- **US-03.2 (P0):** As a user, I want to end my session so that access from this session is revoked.
  - **Acceptance:** After sign-out, subsequent requests using the ended session are rejected.
- **US-03.3 (P0):** As an administrator, I want demo access to use synthetic identities and controlled credentials so that demonstrations do not expose real accounts or secrets.
  - **Acceptance:** Demo records are explicitly synthetic; credentials are provided through an untracked local mechanism or a safe setup flow, never source code or committed configuration.

### EPIC-04 — Resolve organization membership and enforce boundaries (P0 / Must)

**Outcome:** Authenticated actions are authorized against the user's server-resolved organization membership.

- **US-04.1 (P0):** As a member, I want the server to resolve my organization context from my authenticated identity so that browser input cannot switch my authority.
  - **Acceptance:** A request carrying a different organization identifier cannot grant access without a matching authorized membership.
  - **Acceptance:** A user with no membership receives a denied response for organization-scoped resources.
- **US-04.2 (P0):** As an organization administrator, I want to establish or use my organization so that the initial workflow has a clear owner.
  - **Acceptance:** When organization creation is enabled, successful creation persists the organization and initial admin membership together; invalid input creates neither.
  - **Acceptance:** When the first slice uses seeded synthetic data, only the documented synthetic organization and member are available and their setup is repeatable.
- **US-04.3 (P0):** As a platform reviewer, I want tests for cross-organization access so that the fundamental isolation boundary is checked.
  - **Acceptance:** Automated tests prove that a principal from organization A cannot read or mutate organization B-scoped records, including by changing request parameters.

### EPIC-05 — Make foundation behavior reviewable (P0 / Must)

**Outcome:** Reviewers can trace behavior to outcomes and observe key failure states without relying on unsupported claims.

- **US-05.1 (P0):** As a reviewer, I want critical foundation behavior covered by automated checks so that acceptance can be based on evidence.
  - **Acceptance:** Automated checks cover health/readiness, persistence, valid/invalid authentication, protected routes, and organization isolation.
- **US-05.2 (P1 / Should):** As an organization administrator, I want important identity and organization actions recorded so that setup activity can be reviewed.
  - **Acceptance:** Successful sign-in/sign-out and organization creation or membership changes produce an audit record with actor, action, timestamp and organization where applicable; secrets are excluded.

## 8. Measurable MVP acceptance scorecard

The targets below are proposed release gates for this local foundation milestone, not observed performance or external commitments.

| Measure | Target / pass condition | Evidence |
|---|---|---|
| Local startup | 1 documented clean setup path starts frontend, API and PostgreSQL without undocumented manual database edits | Setup guide and recorded execution by implementer/reviewer |
| API availability semantics | Liveness succeeds with API process up; readiness succeeds with reachable database and fails when database is unavailable | API checks for both dependency states |
| Database operation | 100% of foundation migrations apply to an empty PostgreSQL database; a user, organization and membership can be persisted and read back | Migration and integration checks |
| Authentication | Valid credentials authenticate; invalid credentials and unauthenticated protected requests are rejected | Automated API checks |
| Organization isolation | 0 successful unauthorized cross-organization reads or writes across the defined test cases | Automated authorization/isolation checks |
| Demo data safety | 100% of seeded/demo identities and organization records are synthetic; no real client data or tracked credentials | Seed review and repository/configuration review |
| Frontend flow | Sign-in or documented demo entry, authenticated organization context, and API/dependency failure state are reachable and render without an uncaught fatal UI error | UI walkthrough or automated UI check |
| Traceability | Every Must story maps to at least one acceptance check or explicit review step | Story-to-evidence mapping in this document or release record |

The MVP is accepted only when all Must targets have evidence. A passing build alone does not satisfy these criteria. No evidence is recorded here because this document defines the target, not implementation results.

## 9. Commercial viability and sequencing

This milestone creates the minimum reusable foundation needed to add organization-scoped capabilities without committing early to pricing, payment providers, or an operating model. Its business value is reduced rework in identity, persistence, and tenant boundaries before asset, monitoring, and incident workflows are built. Commercial hypotheses such as target segment, packaging, pricing, deployment model, support burden, and willingness to pay remain unvalidated and are not MVP acceptance claims.

Recommended next product increments after this foundation is accepted:

1. Organization administration and member lifecycle.
2. Asset inventory and service relationships.
3. Monitoring integration and event intake.
4. Incident workflow and operational reporting.
5. AI-assisted diagnostics with explicit access controls.
6. Commercial packaging and production operations after customer and cost evidence.

Production remediation and autonomous production actions remain excluded; any future controlled actions require a separately defined human approval and audit model.

## 10. Assumptions and decisions still open

- MVP authentication mechanism and session transport are implementation decisions; whichever is selected must meet the security acceptance criteria.
- Organization creation may be a minimal first-run workflow or a deterministic synthetic seed in the earliest slice. The chosen behavior must be explicit and repeatable.
- A single initial role (organization administrator) may be enough for the first slice; role extensibility and enforced server-side checks are still required.
- No stakeholder interviews, pricing research, customer validation, architecture approval, or release acceptance are asserted by this draft.
- The official architecture specification is a broader roadmap; this MVP definition intentionally prioritizes the foundation milestone stated in the project instructions.

## 11. Definition of done

- All P0 stories are implemented and their acceptance conditions have evidence.
- The local setup and demo path use synthetic data and do not require committed secrets.
- Health semantics distinguish process liveness from dependency readiness.
- Database migrations and persistence work on a clean local database.
- Authentication and server-side organization authorization pass the defined automated checks.
- Known limitations and any deferred Should items are recorded in the release notes or follow-up backlog.
- Product/stakeholder approval remains pending until explicitly recorded by an authorized reviewer.

## Amendment — MVP 1 merged and MVP 2A scope (2026-12-15)

This is a dated amendment; the historical Release 0.1/0.2 mapping above is
preserved unchanged.

- **MVP 1 (complete, merged):** identity/sessions, member administration,
  Inventory Core, asset transfers, audit viewer/export — plus SEC-001
  per-tenant PostgreSQL isolation (ADR-010) — integrated into `main` by
  PR #3 (merge `d02f21e`); milestone tag `v0.3.0-mvp1-internal.1` at
  `b16494b`. Classification recorded in
  [PHASE-1-MVP-READINESS.md](../release/PHASE-1-MVP-READINESS.md):
  demo-ready and internally verified; **not** production-approved.
  G-13/G-14/G-15 independent reviews and G-16 acceptance remain deferred.
- **MVP 2A — Service Registry and Monitoring Foundation (this branch):**
  organisation-scoped service registry linked to existing members, sites
  and assets; token-authenticated monitoring-event ingestion with
  idempotent replay; derived health (healthy/degraded/unavailable/
  unknown/stale — absence of events is never "healthy"); tenant-scoped
  workspace UI and audit. See
  [SERVICE-REGISTRY-MONITORING.md](SERVICE-REGISTRY-MONITORING.md).
  No incidents workflow, worker, alerting, auto-remediation or AI actions
  are in scope yet.

## Amendment — MVP 2B Incident Management (2026-12-15)

Built on the MVP 2A PR #4 head (`a14552d`) on branch
`feat/mvp2b-incident-management` (separate PR targeting the MVP 2A branch,
not `main`):

- **MVP 2B — Incident Management:** incident lifecycle
  `open -> acknowledged -> investigating -> resolved -> closed` with
  reopen (`resolved -> investigating`); manual creation and creation from
  monitoring events; one active incident per service (repeat
  warning/critical events associate with the existing incident and only
  escalate severity upward); `ok` events are recorded as recovery signals
  but never auto-resolve an incident. Investigation notes, assignment,
  severity change, resolution summary, activity history and audit events
  in the same transaction. Permissions: viewer `incidents.read`; member
  adds `incidents.write`; owner/admin add `incidents.manage`.
- Schema: migration `0015_incident_management.sql` plus per-tenant
  `tenant_schema_0003_incidents.sql`, applied by provisioning.
- No auto-remediation, shell execution, AI actions or clinical data.

## MVP 2C � Notifications & Operational Reporting (implemented, stacked on MVP 2B)

- In-app notification centre: per-recipient notifications for incident creation, acknowledgement, assignment/reassignment, severity escalation, resolution, reopening, closure, and significant service-health transitions. Unread badge/count, mark read / mark all read, user preferences (incidents/assignments/health, default on), deduplication by unique key, outbox delivery rows (`in_app` delivered; `email` only when SMTP configured � email delivery NOT verified, no provider configured).
- Operational reporting workspace: current-state metrics (services total/monitored, health distribution derived from valid events, active incidents, by severity/status, unassigned) kept distinct from period metrics (created/resolved in `[from,to)`, resolution duration, daily trend, per-service counts). Server-side validated filters (date range max 366 days, service, site, severity, status) and CSV export (1000-row cap, formula-injection sanitisation). See `docs/product/NOTIFICATIONS-REPORTING.md`.
- Permissions: `notifications.read`/`notifications.write` all roles; `reports.read` all roles; `reports.export` owner/administrator/member (viewer denied).

## MVP 2D - Integrations & Automation Foundations (implemented, stacked on MVP 2C)

- Tenant-scoped integration registry (inbound/outbound webhooks) with one-time secrets, hash/Fernet-protected storage, rotation, enable/disable, health timestamps and audit.
- Secure inbound ingestion (token + optional HMAC signature, size/content-type/timestamp checks, idempotent dedupe) mapped into existing monitoring/incident services; signed outbound delivery outbox with bounded retries and SSRF protection.
- Narrow automation rules (trigger + conditions -> create_incident/notify_admins) with idempotent, auditable execution history and loop prevention. No workflow engine, arbitrary code/HTTP, marketplace or third-party integrations.
- Permissions: integrations.read/integrations.write, automations.read/automations.write (viewer read-only).
- Schema: migration 0017_integrations_automation.sql plus per-tenant tenant_schema_0005_integrations.sql. See docs/product/INTEGRATIONS-AUTOMATION.md.

## Amendment - MVP 2 Integrated Verification (2026-12-16)

Final integrated verification on the MVP 2D branch (PR #7, stacked on
PR #6/PR #5/PR #4): a cross-feature lifecycle test exercises service
registration, monitoring ingestion/health, single-active-incident
association and escalation, incident lifecycle, notifications and
preferences, reporting period boundaries, inbound integration mapping,
automation idempotency, signed outbound delivery with retry, failure
isolation for disabled integrations, and audit evidence. See
QA-ACCEPTANCE-MATRIX M2I-QA-01..11. Recommendation recorded there is
completed: PR #7 CI run 49728016295 at HEAD 485b5e3 - Backend, Browser E2E, Frontend and Nginx E2E checks all pass. G-13/G-14/G-15 and
G-16 remain deferred; production readiness is not claimed. Outbound
delivery remains process-due API-driven; a background worker is an
MVP 3/4 requirement.

## Amendment — MVP 2 consolidated into main (2026-12-16)

MVP 2A–2D are complete and consolidated into `main` by PR #8, merge
`008a952`. The final PR CI run `49738163338` passed Backend, Frontend,
Browser E2E and Nginx E2E checks. The four intermediate MVP 2 feature
branches have been removed after their commits were verified in the main
history. The MVP 1 tag remains unchanged.

The MVP 2 scope includes service registry and monitoring ingestion/health,
incident lifecycle and audit, in-app notifications/preferences, operational
reporting/CSV, inbound and outbound webhooks, and bounded automation rules.
It does not include a continuously running outbound delivery worker.
Outbound deliveries are persisted and processed through the `process-due`
API path today; a background worker is a follow-on MVP 3/4 requirement.
Production email delivery, independent G-13/G-14/G-15 reviews and G-16
acceptance remain unverified/deferred. This amendment does not claim
production readiness.