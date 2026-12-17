# UTS OpsPilot

[![CI](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/workflows/ci.yml)

**A multi-tenant IT operations and infrastructure management platform, built as a security-first modular monolith.**

UTS OpsPilot is an actively developed engineering project from [Urodin Tech Systems](https://github.com/Urodin-Tech-Systems). It combines a Next.js operations workspace, a FastAPI application boundary and PostgreSQL-backed tenant isolation in a multi-tenant IT operations platform. The foundation covers identity, sessions, authorisation, inventory and auditability; MVP 2 adds service monitoring, incident management, notifications, reporting, webhook integrations and limited automation.

> **Current status: MVP 1 and MVP 2 are merged into `main`; MVP 3 local integrated acceptance is complete and tagged `v0.4.0-mvp3-internal.1` on the current feature branch. PR #13 remains open and unmerged. A real Keycloak target-system exercise passed on the disposable E2E stack. Live-provider email delivery remains unverified, and production release is not approved.** MVP 2 (Service Registry & Monitoring, Incident Management, Notifications & Reporting, Integrations & Automation) was consolidated through [PR #8](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/pull/8), merge `008a952`. The integrated CI run `49738163338` passed Backend, Frontend, Browser E2E and Nginx E2E checks. This is internal engineering verification, **not production approval**.
> MVP 1 remains demo-ready and internally verified, not production-approved. Independent G-13/G-14/G-15 reviews and G-16 acceptance remain deferred. See [Phase 1 readiness](docs/release/PHASE-1-MVP-READINESS.md), [MVP scope](docs/product/MVP-SCOPE.md), the [QA matrix](docs/quality/QA-ACCEPTANCE-MATRIX.md) and [evidence index](docs/quality/EVIDENCE-INDEX.md).
> MVP 3 adds a continuous background worker, email provider administration/delivery, onboarding readiness and Brevo/Resend adapters. The free-provider adapters are deterministically tested; real sender-domain verification and live delivery are not yet verified. Production hosting/identity-provider setup and formal release acceptance remain outstanding.
> Local evidence: 439 backend tests, 102 PostgreSQL integration tests, 78 browser E2E tests (7 skipped), 9 onboarding lifecycle tests, 97 frontend unit tests, 35 Brevo/Resend adapter/API tests, Nginx E2E, production build, tenant migrations and logical backup/restore drill passed. See the [MVP 3 operational acceptance report](docs/quality/MVP3-OPERATIONAL-ACCEPTANCE.md), [full manual acceptance guide](docs/quality/MVP3-MANUAL-ACCEPTANCE-TEST-GUIDE.md), [real Keycloak system exercise](docs/quality/REAL-OPEN-SOURCE-SYSTEM-TEST-KEYCLOAK.md) and [email provider setup](docs/operations/EMAIL-PROVIDER-SETUP.md).

## Why I built this

Small IT teams usually know roughly what equipment they own, but struggle to
answer three questions with confidence: *who in which organisation is allowed
to see and change this record, who is accountable for this asset right now,
and what exactly happened to it?* Spreadsheets and shared drives answer none
of those reliably, and they make tenant boundaries a matter of convention
rather than enforcement.

OpsPilot is my attempt to build that foundation properly and show the
working: a multi-tenant operations workspace where the organisation acts as
a hard server-side boundary, membership and roles are administered by the
organisation itself, asset custody changes go through an explicit transfer
record instead of an untracked edit, and every mutation leaves an audit
event you can filter, summarise and export. It is aimed at the kind of
internal IT / infrastructure team (or the managed-service provider serving
several of them) that needs accountability before relying on operational
automation. MVP 2 extends the foundation with service health, incident
workflows, reporting and controlled webhook automation. AI-assisted
investigation, unrestricted remote administration and automatic production
changes remain outside the current scope.

## What this project demonstrates

- A server-enforced multi-tenant trust boundary rather than client-side tenant selection.
- OIDC Authorization Code + PKCE with strict discovery, state, nonce, signature and browser-binding validation.
- PostgreSQL row-level security used as defence in depth alongside explicit FastAPI authorisation.
- An organisation-scoped Inventory Core domain with permissions, archive/restore lifecycle rules and concurrency protection.
- A frontend-to-API same-origin boundary that avoids exposing identity or provider tokens to browser JavaScript.
- Repeatable engineering evidence: migrations, API/contract tests, disposable-PostgreSQL integration suites, Playwright browser tests and GitHub Actions.
- Explicit release gates instead of presenting unapproved work as production-ready.

## Product context

The product direction is a multi-tenant platform for managing infrastructure and IT operations. The repository now implements the foundation and MVP 2 operational workflows; broader integrations, continuous background processing, AI assistance and production operations remain follow-on work.

| Area | Current state |
|---|---|
| Web application | Next.js 15 and React 19 workspace with session-aware UI, health feedback and an organisation inventory experience. |
| API | FastAPI modular monolith with versioned `/api/v1` routes, typed request/response models and structured errors. |
| Identity | Provider-neutral OIDC Authorization Code + PKCE login foundation. Login stays disabled until issuer and client settings are supplied. |
| Sessions | Opaque 256-bit PostgreSQL-backed sessions, digest-only storage, idle/absolute expiry, rotation, revocation, CSRF and exact Origin checks. |
| Tenancy | Per-tenant PostgreSQL databases with tenant-specific LOGIN credentials behind a shared control plane (ADR-010/SEC-001, merged in MVP 1). Server-derived tenant context from verified session + active membership; forced RLS is defence in depth. Shared GUC mode is demo/development only and rejected by production settings. |
| Service Registry and Monitoring (MVP 2A) | Organisation-scoped services linked to existing members, sites and assets; per-service ingestion tokens (hashed at rest, shown once); idempotent monitoring-event ingestion; derived health (healthy/degraded/unavailable/not monitored/stale). **Implemented and merged into `main` (MVP 2 / PR #8).** See [MVP 2A design](docs/product/SERVICE-REGISTRY-MONITORING.md). |
| Inventory Core | Organisation-scoped sites and assets with archive/restore, bounded pagination, permission checks and audit events. |
| Member administration (P0.3) | Organisation profile and membership management on the server: list members, invite (creates an `invited`, unlinked membership; no email is sent and acceptance is not implied), change roles, suspend/reactivate and remove members. Admins manage only member/viewer accounts, nobody can modify their own membership through the API, and the last active owner cannot be demoted, suspended or removed. Every mutation writes its audit row in the same transaction. |
| Asset accountability and transfers (P0.4) | Each asset can carry a custodian — an active member of the same organisation — and custody or site changes move through a controlled transfer lifecycle: initiate, then complete or cancel. Only one transfer per asset may be pending at a time; completion re-validates the destination and applies the asset update, the transfer record and its audit event in one transaction. Requires `inventory.manage`; viewers see the recorded history read-only. |
| Audit viewer, dashboard and CSV export (P0.5) | Owners and admins (`audit.read`) can browse the organisation's recorded audit events — member administration, inventory changes and asset transfers — with action/resource/actor/date filters, bounded pagination, a summary dashboard (totals, last-24h/7d/30d counts, breakdowns by action, resource type and actor), and a CSV export capped at 1,000 rows. Records are read-only and tenant-scoped server-side under the existing forced-RLS `audit_events` table; sensitive detail keys are stripped and CSV cells are neutralised against spreadsheet formula injection. |
| Platform Control Plane | **Foundation implemented (SEC-001):** `control.tenants` registry, routing metadata and provisioning status exist; the broader platform-administration product (ADR-006) remains deferred. |
| Incident response and automation | **MVP 2 implemented:** incident lifecycle, notifications, operational reporting, inbound/outbound webhooks and limited automation rules. Continuous outbound worker and AI-assisted operations remain follow-on work. |
| Customer onboarding and readiness (MVP 3.5) | Organisation-scoped onboarding checklist computed from current profile, team, service, monitoring, email, integration and scheduled-report facts. The owner can record or reopen a persisted, audited completion acknowledgement; regressions surface as `needs_attention`. See [onboarding design](docs/product/CUSTOMER-ONBOARDING-READINESS.md). |

## Current milestone and roadmap

**Current milestone: MVP 3 local integrated acceptance passed.** The remaining external gate is real Brevo/Resend delivery using a verified sender domain and approved recipient; independent reviews and production release approval remain outstanding.

| Milestone | Status |
|---|---|
| MVP 1 — identity/session foundation, tenant isolation, member administration, inventory, transfers and audit | **Merged into `main`** (PR #3); internal demo verification recorded. Tag `v0.3.0-mvp1-internal.1` is preserved. |
| MVP 2A — Service Registry & Monitoring | **Merged into `main`** (PR #8). |
| MVP 2B — Incident Management | **Merged into `main`** (PR #8). |
| MVP 2C — Notifications & Operational Reporting | **Merged into `main`** (PR #8). Email delivery is not verified with a production provider. |
| MVP 2D — Integrations & Automation Foundations | **Merged into `main`** (PR #8). Outbound delivery is persisted and retryable but currently API-triggered; a background worker remains outstanding. |
| MVP 3.5 — customer onboarding and readiness | **Implemented on feature branch; local integrated acceptance passed; PR #13 CI passed all four jobs on d925403; PR remains open:** computed readiness checklist and audited completion acknowledgement. |
| MVP 3/4 — operational maturity | Follow-on: continuous outbound worker, production delivery configuration, stronger operational controls and customer/pilot readiness, sequenced by validated need. |
| AI-assisted investigation and remediation | Deferred; any future actions must remain bounded, auditable and subject to explicit authorization. |

`main` is the canonical integration branch. The MVP 1 milestone tag must not be moved. G-13/G-14/G-15 independent reviews and G-16 formal acceptance remain deferred; production readiness is not claimed.

## Engineering highlights

### Identity and session security

- OIDC Authorization Code flow with PKCE `S256`.
- Discovery must advertise `S256`; missing, malformed or non-S256 metadata fails closed.
- Exact configured issuer, audience, callback and discovery URL; no request-supplied provider URL.
- Single-use `state` and `nonce`, encrypted PKCE verifier and a browser-binding cookie.
- ID-token signature, issuer, audience/authorized party, expiry, issued-at and nonce validation.
- Asymmetric signing algorithms only; JWKS cache with bounded refresh for key rotation.

### Multi-tenant authorisation

- FastAPI is the enforcement point; the browser and Next.js proxy are not security authorities.
- Tenant context is derived from the verified identity plus an active membership row, never from a request selector.
- Named permissions such as `inventory.read`, `inventory.write` and `inventory.manage` are checked server-side.
- PostgreSQL RLS adds defence in depth using transaction-local context.
- Separate runtime, auth and function-owner database roles reduce standing privilege.
- In production mode each tenant lives in its own PostgreSQL database with its own LOGIN role (ADR-010), so caller-settable GUCs cannot cross tenants; shared GUC mode remains non-production/demo only.

### Service Registry and Monitoring (MVP 2A)

- Services: organisation-scoped records (unique identifier, category, environment, criticality, optional owner member and primary site) with composite-FK links to existing members/sites/assets, archive/restore lifecycle, `services.read`/`write`/`manage` permissions and same-transaction audit events. Archiving revokes ingestion sources.
- Ingestion is a token-only boundary (`POST /api/v1/services/{id}/monitoring-events`, 202): tokens are stored only as SHA-256 hashes, shown once, bound to one service, body-capped at 16,384 bytes, replay-idempotent, and deliberately not exposed through the browser proxy. Tenant resolution is server-side from the token hash; no caller-supplied organisation/database selector is authority.
- Health derives from the latest event by `occurred_at`: ok = healthy, warning = degraded, critical = unavailable, none = **Not monitored**, older than 30 minutes = **Stale**. Absence of failures is never healthy. See the [MVP 2A design](docs/product/SERVICE-REGISTRY-MONITORING.md).

### Inventory Core

- Organisation-scoped **sites** and **infrastructure assets**.
- Optional asset-to-site association constrained within the same tenant.
- Archive/restore instead of hard delete; assets cannot be restored under an archived site.
- Deterministic row locking protects the asset-write versus site-archive race.
- Bounded pagination, status/site filters and conflict handling.
- Audit events for inventory mutations.

### Organisation and member administration (P0.3)

- Server-enforced permission matrix: `members.read`, `members.invite` and `members.manage` are checked after membership validation, before tenant context is set.
- Admins may invite and manage only `member`/`viewer` accounts and assign only `member`/`viewer` roles; owners may manage any membership except their own through this API, and the last active owner is protected under a row lock.
- Removal is a terminal `removed` status update (migration `0010`), never a delete, so audit history keeps referencing the membership row.
- An invitation records an `invited` membership only. Linking a verified sign-in account stays an operator provisioning action; the UI labels such rows "Invited" and "Not linked yet" rather than claiming delivery or acceptance.
- Each member/organisation mutation writes one audit event in the same transaction, so an audit failure rolls the mutation back.
- The browser reaches these routes through the same Next.js same-origin proxy allowlist as inventory; proxy unit tests pin the allowed member-administration shapes and reject lookalike paths.

### Asset accountability and transfers (P0.4)

- Assets gained a `custodian_member_id` (migration `0011`), constrained by a composite foreign key to `organisation_members` so a custodian is always a member of the asset's own organisation.
- A transfer records from/to custodian and site snapshots plus who initiated, completed or cancelled it. Initiation requires `inventory.manage`, an actual change, and no other pending transfer for the asset (enforced by a partial unique index as well as a locked check).
- Completion locks the asset and transfer, verifies the snapshots still match reality, and re-validates the destination — custodian must still be an active member of the organisation, site must still be active — before applying anything. Asset update, transfer completion and the `asset.transfer.completed` audit event commit together or not at all.
- Explicit `null` in a transfer request clears the custodian or site; omitting the field keeps the current value. The choices are distinguished server-side rather than by sentinel values.
- `asset_transfers` has forced row-level security with the same tenant-isolation policy shape as `assets`; the runtime role has no DELETE grant on it.
- The inventory UI shows each asset's current custodian and its transfer history. Users without `inventory.manage` see the history read-only — no initiate, complete or cancel controls are rendered.

### Audit viewer, dashboard and CSV export (P0.5)

- The viewer reuses the existing append-only `audit_events` table and its forced row-level-security policy — no duplicate audit system and no schema change. Member, inventory and transfer writes already record one audit row per mutation in the same transaction; P0.5 makes that trail readable.
- Access requires the existing `audit.read` permission (organisation owner/admin). Members and viewers see a denied state with no data, and the server enforces the same check on every events, summary and export request — the browser gate is cosmetic only.
- Filtering supports action, resource type, resource id, actor, and occurred-from/until timestamps, validated server-side, with bounded pagination (limit 1–100). The summary dashboard reports total events, activity in the last 24 hours / 7 / 30 days, distinct actions, and the most common actions, resource types and actors, all calculated from the validated tenant's rows.
- CSV export applies the same filters, is capped at 1,000 rows, sends `Cache-Control: no-store` with an attachment disposition, and neutralises cells beginning with `=`, `+`, `-` or `@` (including after leading whitespace) so exported labels cannot become spreadsheet formulas. Credential-like detail keys (`password`, `token`, `session`, `secret`, …) are stripped recursively before data reaches the API or the export.
- There is deliberately no route to create, edit or delete audit records: the store issues only SELECTs against `audit_events`, and the runtime role never held UPDATE/DELETE grants on it.
- The browser reaches the audit routes through the same Next.js same-origin proxy allowlist (events/summary/export shapes only); proxy unit tests pin those shapes and reject record-level or lookalike audit paths.

### Delivery engineering

- PostgreSQL 16 with ordered SQL migrations and provisioned roles.
- Docker Compose for local PostgreSQL; local Nginx HTTPS proxy foundation.
- Playwright/Chromium browser E2E with a deterministic OIDC stub and synthetic fixtures.
- GitHub Actions runs separate backend (including PostgreSQL integration), frontend and browser E2E jobs.
- Backend lint and tests use `uv`; frontend uses locked npm dependencies.

## Architecture overview

```mermaid
flowchart LR
  Browser[Browser] -->|HTTPS + host-only session cookie| Web[Next.js 15 web application]
  Web -->|same-origin /api/v1 proxy| API[FastAPI modular monolith]
  API --> Identity[OIDC + session + CSRF boundary]
  API --> Authz[Authorisation + tenant context]
  Authz --> DB[(PostgreSQL 16<br/>RLS + least-privilege roles)]
  Identity --> AuthDB[(Auth schema<br/>opaque sessions + one-time OIDC transactions)]
  API --> Audit[Audit events]
  Identity -.->|configured issuer only| IdP[External OIDC provider<br/>not selected or deployed]
```

**Trust boundary:** FastAPI authenticates and authorises every protected request, including direct API calls. The Next.js proxy forwards an explicit allowlist and never injects identity headers. PostgreSQL RLS is a second layer, not a substitute for application authorisation.

More detail:

- [Identity and access architecture](docs/architecture/identity-access-architecture.md)
- [Modular monolith ADR](docs/architecture/ADR-001-modular-monolith.md)
- [Verified tenant context and RBAC ADR](docs/architecture/ADR-002-verified-tenant-context-and-rbac.md)
- [Identity provider and session boundary ADR](docs/architecture/ADR-005-identity-provider-and-session-boundary.md)
- [Release 0.2A architecture closure](docs/architecture/RELEASE-0.2A-ARCHITECTURE-CLOSURE.md)

## Security and engineering principles

- **Server-side authority.** The browser is untrusted; no tenant, role or identity decision is accepted from client input.
- **Fail closed.** Missing configuration, invalid discovery metadata, invalid sessions, replayed state and authorisation errors deny access.
- **Least privilege.** Runtime database roles cannot read auth tables directly or assume function-owner privileges.
- **No token exposure.** Provider tokens and raw session values are never returned to browser JavaScript or written to logs.
- **Synthetic data only.** Local demos, fixtures and screenshots use reserved domains and made-up organisations.
- **Human-controlled operations.** Autonomous production remediation is explicitly out of scope.
- **Migrations and tests are part of the product.** Schema, roles, policies and negative security cases are reviewed and exercised.
- **Evidence before claims.** A green check is evidence for a specific commit and scope, not release approval.

The current residual tenant-GUC risk and its non-production scope are recorded in [SEC-001](docs/security/SEC-001-tenant-guc-residual-risk.md). The independent-review package is in [SECURITY-REVIEW-PACKAGE-R0.2A.md](docs/security/SECURITY-REVIEW-PACKAGE-R0.2A.md).

## Screenshots

The images below are genuine captures from the local Playwright/Chromium stack using synthetic `E2E` fixtures. They contain no customer, patient or production data.

<table>
  <tr>
    <td width="50%">
      <img src="docs/quality/evidence/s3.4/inventory-sites-desktop.png" alt="Inventory sites view with synthetic data">
      <br><em>Inventory sites: permission-aware workspace with archive/restore.</em>
    </td>
    <td width="50%">
      <img src="docs/quality/evidence/s3.4/inventory-assets-desktop.png" alt="Inventory assets view with synthetic data">
      <br><em>Inventory assets: tenant-scoped records and lifecycle actions.</em>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/quality/evidence/s3.4/inventory-site-form-desktop.png" alt="Inventory site form with synthetic data">
      <br><em>Validated site form with synthetic input.</em>
    </td>
    <td width="50%">
      <img src="docs/quality/evidence/s3.4/inventory-access-denied.png" alt="Access denied state for inventory">
      <br><em>Denied state without protected data.</em>
    </td>
    <td width="50%">
      <img src="docs/quality/evidence/s3.4/audit-viewer-desktop.png" alt="Audit trail viewer with summary dashboard and recorded events">
      <br><em>Audit trail (P0.5): summary dashboard, filters and recorded member/transfer events; synthetic demo data.</em>
    </td>
  </tr>
</table>

Additional reviewed screenshots, including mobile accessibility evidence, are under [`docs/quality/evidence/s3.4/`](docs/quality/evidence/s3.4/). These captures are implementation evidence, not independent QA acceptance.

### Guided-demo screenshots (P0.6)

Captured from the running demo stack (synthetic `UTS Demo Organisation`) for
the [guided walkthrough](docs/demo/GUIDED-DEMO.md):

<table>
  <tr>
    <td width="50%">
      <img src="docs/quality/evidence/p0.6/members-workspace.png" alt="Organisation members workspace with synthetic demo members">
      <br><em>Members: roles, statuses and an invited (unlinked) membership.</em>
    </td>
    <td width="50%">
      <img src="docs/quality/evidence/p0.6/asset-transfers.png" alt="Asset transfer panel open with completed transfer history">
      <br><em>Transfers: initiate form above completed custody history.</em>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/quality/evidence/p0.6/audit-dashboard.png" alt="Audit activity summary dashboard">
      <br><em>Audit dashboard: totals and breakdowns from recorded events.</em>
    </td>
    <td width="50%">
      <img src="docs/quality/evidence/p0.6/audit-filtered.png" alt="Audit events filtered to member.updated">
      <br><em>Audit filtered to <code>member.updated</code>; export uses the same filters.</em>
    </td>
  </tr>
</table>

## Testing and CI evidence

The repository uses layered checks rather than a single green build:

| Layer | What it covers |
|---|---|
| Backend lint | Ruff over API code and tests. |
| Default backend suite | OIDC, sessions, CSRF/Origin, authorisation, health, inventory contracts and project configuration checks. Opt-in database suites are skipped in this mode. |
| PostgreSQL integration | Identity/session, tenant RLS and Inventory Core store tests against disposable PostgreSQL 16; CI fails if these suites are skipped. |
| Frontend checks | ESLint, TypeScript and production Next.js build. |
| Browser E2E | Playwright/Chromium with a deterministic OIDC stub, synthetic fixtures, session/CSRF/tenant cases, inventory flows, denied states, mobile accessibility and database-outage recovery. |

Recorded local evidence on 2026-12-08:

| Check | Result |
|---|---|
| `uv run pytest -q` | **143 passed, 45 skipped** (skips are the opt-in database suites) |
| Targeted auth/contract suite | **89 passed** |
| `RUN_IDENTITY_DATABASE_INTEGRATION=1` identity suite | **34 passed** against disposable PostgreSQL 16 |
| `uv run ruff check apps/api tests` | **All checks passed** |

P0.3 local evidence on 2026-12-13 (feature branch, live demo stack):

| Check | Result |
|---|---|
| `uv run --extra dev pytest apps/api/tests -q` | **214 passed** (includes `test_members.py` member/organisation, permission-boundary, self-management, last-owner and cross-tenant cases) |
| `uv run --extra dev ruff check apps/api tests` | **All checks passed** |
| Frontend `typecheck`, `lint`, `test:unit` | **Typecheck and lint clean; 29 unit tests passed** (including proxy allowlist tests for the member-administration paths) |
| Live demo-stack Playwright (`members.spec.ts`, `demo.spec.ts`) | **3 passed**: owner lists members, changes a role member to viewer and back, invites a new member; viewer without `members.read` sees the denied state; the P0.1 demo inventory flow still passes |

P0.4 local evidence on 2026-12-13 (feature branch, live demo stack; migration `0011` applied to the demo database and RLS verified on `asset_transfers`):

| Check | Result |
|---|---|
| `uv run --extra dev pytest apps/api/tests -q` | **235 passed** (includes 21 new cases in `test_transfers.py`: API contracts plus store-level lifecycle, stale-snapshot, destination re-validation, permission and cross-tenant denial cases) |
| Ruff on the API package and tests | **All checks passed** |
| Frontend `typecheck`, `lint`, `test:unit` | **Typecheck and lint clean; 36 unit tests passed** (including proxy allowlist tests for the transfer paths, rejecting bare transfer IDs and lookalike actions) |
| Live demo-stack Playwright (`transfers.spec.ts`) | **2 passed**: owner initiates a custody transfer to another member and completes it (custodian label and completed-by audit trail update); viewer sees history read-only with no manage controls |
| Regression re-run (`members.spec.ts`, `demo.spec.ts`) | **3 passed** against the same live stack |

P0.5 local evidence on 2026-12-13 (feature branch, live demo stack; no schema change — the viewer reads the existing forced-RLS `audit_events` table):

| Check | Result |
|---|---|
| `uv run --extra dev pytest apps/api/tests -q` | **258 passed** (includes 23 new cases in `test_audit.py`: API contracts, CSV formula-injection and sensitive-key stripping, store-level tenant scoping, `audit.read` owner/admin boundary, filtering/pagination, cross-tenant denial and empty-dataset cases) |
| Ruff on the API package and tests | **All checks passed** |
| Frontend `typecheck`, `lint`, `test:unit` | **Typecheck and lint clean; 45 unit tests passed** (including 9 new proxy allowlist tests for the audit events/summary/export shapes, rejecting record-level and lookalike audit paths) |
| Live demo-stack Playwright (`audit.spec.ts`) | **2 passed**: owner generates member-activity events through the members UI, then sees the summary dashboard, filters to `member.updated`, and downloads `opspilot-audit-export.csv` with the expected header and no formula-leading cells; viewer without `audit.read` sees the denied state with no events or export button |
| Regression re-run (`members.spec.ts`, `demo.spec.ts`, `transfers.spec.ts`, run sequentially against the same live stack) | **5 passed** (P0.1 demo inventory flow, P0.3 member administration, P0.4 asset transfers) |

P0.6 documentation evidence on 2026-12-13 (feature branch, live demo stack; docs and one demo E2E re-runnability fix, no product code changes):

| Check | Result |
|---|---|
| `bash scripts/demo/demo.sh health` | **All checks OK** — Keycloak discovery, Nginx health, API ready via Nginx, web home |
| Live demo-stack Playwright, run sequentially (`demo.spec.ts`, `members.spec.ts`, `transfers.spec.ts`, `audit.spec.ts`) | **7 passed** — P0.1 demo login/inventory, P0.3 member role round-trip + invite + viewer denial, P0.4 transfer initiate/complete + viewer read-only, P0.5 audit summary/filter/CSV + viewer denial. The members invite now uses a per-run synthetic identity so the spec is re-runnable against the persistent demo database (previously the fixed invitee collided with the prior run's row, HTTP 409). |
| Documentation link/path check | **85 relative links/images checked across README and the updated docs; all resolve** |
| Screenshots | Genuine captures from the live stack under `docs/quality/evidence/p0.6/` (inventory, members, transfers, audit dashboard, audit filtered); no mockups, no secrets, synthetic data only |

CI evidence:

- GitHub Actions run [`48067488238`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48067488238) on `b0b091a`: Backend, Frontend and Browser E2E jobs all **success**.
- GitHub Actions run [`48066871011`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48066871011) on `52cb553`: Backend, Frontend and Browser E2E jobs all **success**.
- The documented browser suite at `3860273` ran **43 Playwright tests** (29 auth/tenant + 14 inventory), including `E2E-ERROR-002` database-outage recovery.

CI is necessary but not sufficient. The current gate status, exact evidence and remaining approvals are tracked in the [gate reconciliation](docs/quality/RELEASE-0.2A-GATE-RECONCILIATION.md) and [QA-001](docs/quality/QA-001-test-strategy.md).

MVP 2A local evidence on 2026-12-15 (Windows host, disposable PostgreSQL 16; detail in the QA matrix `M2A-QA-*`) records the component-level backend, database, frontend and build checks. This is historical slice evidence; the final integrated MVP 2 gate is PR #8 CI run `49738163338`, which passed Backend, Frontend, Browser E2E and Nginx E2E.

## Project structure

```text
apps/
  api/                 FastAPI application, auth/session boundary, authorisation and inventory services
  web/                 Next.js application, same-origin API proxy, inventory UI, Playwright E2E
infra/
  db/                  Ordered migrations, role provisioning, runbooks and database documentation
  nginx/               Local HTTPS reverse-proxy foundation
docs/
  architecture/        ADRs, identity/access design, tenant model and platform-control-plane design
  security/            Security review package and documented residual risks
  quality/             Test strategy, route register, gate reconciliation and reviewed screenshots
  product/             MVP scope, implementation plan and Inventory Core design
  operations/          CI, operational readiness and administrator runbooks
scripts/
  e2e/                 Disposable local browser-E2E stack
  proxy/               Local Nginx/certificate helpers
tests/
  e2e/                 Deterministic OIDC stub and synthetic fixtures
  test_*_database.py   Opt-in PostgreSQL integration suites
```

## Local development

Full instructions are in [Local setup](docs/setup/README.md). The short path is:

### Prerequisites

- Python 3.11 or later.
- Node.js and npm (Node.js 20+ recommended; the repository does not pin a Node version).
- Docker Compose for local PostgreSQL.

### 1. Configure the environment

```powershell
Copy-Item .env.example .env
```

Replace the local database password placeholders in `.env` with distinct random values. Never commit `.env`; it is ignored by Git.

### 2. Start PostgreSQL and apply migrations

```powershell
docker compose up -d db
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0001_organisation_members.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0002_runtime_role_privileges.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0003_identity_session_foundation.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0004_oidc_transaction_store.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0005_inventory_core.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0006_oidc_browser_binding.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0007_oidc_transaction_retention.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0008_revoke_tenant_runtime_delete.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0009_oidc_transaction_prune_skip_locked.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0010_member_removed_status.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0011_asset_transfers.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0012_oidc_logout_hint.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0013_control_plane_tenant_registry.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0014_service_monitoring.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0015_incident_management.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0016_notifications_reporting.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0017_integrations_automation.sql
```

The API must connect with `opspilot_app` and `opspilot_auth_login`, never the migration/admin role. See [database setup](infra/db/README.md).

### 3. Run the API

```powershell
uv sync --locked --extra dev
uv run uvicorn opspilot_api.main:app --app-dir apps/api --reload
```

Health and API documentation:

- `GET http://localhost:8000/api/v1/health/live`
- `GET http://localhost:8000/api/v1/health/ready`
- `http://localhost:8000/docs`

OIDC login remains disabled until `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` and `OIDC_CALLBACK_URL` are configured. No real provider is included or selected.

### 4. Run the web application

```powershell
Set-Location apps/web
npm ci
Copy-Item .env.example .env.local
npm run dev
```

The web application calls FastAPI through its same-origin `/api/v1` proxy. No provider or session tokens are exposed to browser JavaScript.

### 5. Run checks

```powershell
uv run ruff check apps/api tests
uv run pytest -q
```

Opt-in database suites and browser E2E commands are documented in [Local setup](docs/setup/README.md), [CI](docs/operations/CI.md) and [Command catalogue](docs/setup/COMMAND-CATALOGUE.md).

## Documentation

Start here:

- [Documentation index](docs/README.md)
- [Guided demo walkthrough](docs/demo/GUIDED-DEMO.md) — the 15-minute end-to-end tour
- [Evidence index](docs/quality/EVIDENCE-INDEX.md) — milestones, tests, screenshots and status in one place
- [Local setup](docs/setup/README.md)
- [Release 0.2A gate reconciliation](docs/quality/RELEASE-0.2A-GATE-RECONCILIATION.md)
- [QA test strategy](docs/quality/QA-001-test-strategy.md)
- [Route-to-permission register](docs/quality/ROUTE-PERMISSION-REGISTER.md)
- [Security review package](docs/security/SECURITY-REVIEW-PACKAGE-R0.2A.md)
- [Inventory Core design](docs/product/INVENTORY-CORE-DESIGN.md)
- [Release 0.2 implementation plan](docs/product/RELEASE-0.2-IMPLEMENTATION-PLAN.md)
- [Platform Control Plane architecture](docs/architecture/platform-control-plane-architecture.md) — design only, not implemented
- [Long-range system architecture](docs/architecture/UTS%20OpsPilot%20Official%20System%20Architecture.md) — product direction, not current implementation status

## Public repository and data handling

- `.env` is git-ignored; `.env.example` contains placeholders only.
- Test fixtures use reserved `.invalid` email addresses and synthetic organisations.
- CI uses disposable, job-local database credentials for ephemeral runners; these are test values, not production secrets.
- Screenshots and browser evidence use synthetic data.
- No private keys, cloud access tokens or real provider credentials are tracked.
- Do not open issues containing secrets, customer data or vulnerability details. Report security concerns privately to the repository owner.

## Licensing

No `LICENSE` file has been selected or approved for this repository. Public visibility does not grant permission to copy, redistribute or use the project outside applicable copyright law. The licensing position is a pending owner decision; a licence should be chosen deliberately before external contribution or reuse is invited.

## Project guidance

- [Project instructions](AGENTS.md)
- [Long-range system architecture](docs/architecture/UTS%20OpsPilot%20Official%20System%20Architecture.md)

Use synthetic data only for local demonstrations. Do not put credentials in source control.

## MVP 2 — operational capabilities (merged into `main`)

MVP 2A–2D are consolidated by [PR #8](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/pull/8), merge `008a952`:

- **2A — Service Registry & Monitoring:** tenant-scoped services, ingestion sources/tokens, idempotent monitoring events and derived health.
- **2B — Incident Management:** incident lifecycle, monitoring-event association, assignment, investigation, resolution, activity and audit.
- **2C — Notifications & Operational Reporting:** in-app notifications/preferences, transactional outbox, operational metrics and protected CSV export. Production email delivery is not verified.
- **2D — Integrations & Automation:** inbound/outbound webhook registry, signed and bounded delivery, retry history, SSRF safeguards and limited auditable automation rules.

The outbound outbox is already implemented. Delivery is currently initiated through `process-due`; a continuously running background worker is a follow-on MVP 3/4 requirement, not a missing MVP 2 merge item. See [MVP scope](docs/product/MVP-SCOPE.md), [notifications/reporting](docs/product/NOTIFICATIONS-REPORTING.md) and [integrations/automation](docs/product/INTEGRATIONS-AUTOMATION.md).