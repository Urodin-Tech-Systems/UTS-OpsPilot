# Release 0.2A gate reconciliation

- **Status:** Current reconciliation record. **Release 0.2A remains NOT READY.**
- **Date:** 2026-12-01
- **Baseline commit:** `ba3f19835e98947b9600e5f654bf0f71057388fa`
- **Baseline state:** `main`, clean worktree before this documentation/CI task,
  local `main` equal to `origin/main`, tag `v0.1.0` present.
- **Scope of this reconciliation:** repository and document inspection plus the
  documentation/CI changes made on 2026-12-01. No application code, migration,
  role, policy or security behaviour was changed. No test was rerun for this
  record unless explicitly stated.

## Bottom line

Two statements must be retained together:

1. An independent dynamic audit at `ba3f198` concluded **ACCEPT WITH CONDITIONS
   for non-production implementation**. That finding is implementation evidence
   and conditional risk acceptance. It is not a release approval.
2. The project release gate remains **NOT READY**. Protected-route activation,
   Release 0.2A acceptance and production use are not approved.

These are not contradictory. The first is a bounded, non-production
implementation disposition. The second is the release authority's current
readiness verdict. Neither statement overwrites the other.

## Preserved authorities

| Authority | Record | What it does and does not mean |
|---|---|---|
| Managing Director (MD) | R0.1 release declaration and R0.2A non-production risk acceptance in [SEC-001](../security/SEC-001-tenant-guc-residual-risk.md) | The MD retains final release authority. The accepted tenant-GUC residual is scoped to non-production and is not production acceptance. |
| Independent dynamic audit | `ACCEPT WITH CONDITIONS for non-production` at `ba3f198` | Conditions are mandatory. The audit does not approve release, production, browser E2E, or independent specialist review closure. |
| QA-001 | [QA-001](QA-001-test-strategy.md) | R0.1 QA remains OPEN / NOT APPROVED; R0.2A remains NOT READY. Historical executed checks are implementation evidence only. |
| Architecture closure | [Release 0.2A architecture closure](../architecture/RELEASE-0.2A-ARCHITECTURE-CLOSURE.md) | Design and required controls. Its dated body contains historical snapshots; the current status is not cleared by document completion. |
| Security package | [Security review package](../security/SECURITY-REVIEW-PACKAGE-R0.2A.md) | Prepared for independent review. It is not a security approval. |
| Repository inspection | This document and source inspection on 2026-12-01 | Establishes file/route/command presence and absence. It does not establish runtime correctness or security acceptance. |

## Current gate register

Status values are intentionally strict:

- `VERIFIED` - executed evidence exists for the stated scope and date.
- `HISTORICAL EVIDENCE` - previously reported executed evidence, not rerun by
  this task, and not independently revalidated here.
- `IMPLEMENTED / UNVERIFIED` - source exists, but the required end-to-end or
  independent evidence does not.
- `NOT IMPLEMENTED` - the required capability is absent from the inspected
  source.
- `BLOCKED` - execution cannot proceed until a prerequisite is supplied.
- `OPEN` - evidence or a decision is still outstanding.

| ID | Gate | Current status | Evidence / gap | Required to clear |
|---|---|---|---|---|
| G-01 | Base commit and worktree integrity | **VERIFIED at baseline** | `ba3f198...`; clean tree before this task; local `main` equal to `origin/main`; tag `v0.1.0` present. | Any later status must cite the commit under review. |
| G-02 | Non-production implementation disposition | **ACCEPT WITH CONDITIONS, NON-PRODUCTION** | Independent dynamic audit at `ba3f198`. Conditions remain outstanding. | Explicit disposition of every audit condition by the accountable authority. |
| G-03 | Backend unit/API/contract suite | **HISTORICAL EVIDENCE** | Reported 2026-11-30: `78 passed, 34 skipped`; skipped tests were opt-in PostgreSQL suites. | Fresh reproducible run on the commit under review, with command and sanitized evidence. |
| G-04 | Identity/session PostgreSQL suite | **HISTORICAL EVIDENCE** | Reported 2026-11-30: `29 passed` against disposable `postgres:16-alpine`. | Fresh run, including any post-audit changes; independent review of fixtures and assertions. |
| G-05 | Tenant RLS PostgreSQL suite | **HISTORICAL EVIDENCE** | Reported 2026-11-30: `5 passed` against a provisioned disposable database as `opspilot_app`. | Fresh run plus catalog/ACL verification by the Database reviewer. |
| G-06 | CI workflow | **IMPLEMENTED / UNVERIFIED** | `.github/workflows/ci.yml` added 2026-12-01; no remote run exists yet. See [CI guide](../operations/CI.md). | First green run on GitHub Actions, then required branch protection / review policy. |
| G-07 | Session rotation exposed through API | **NOT IMPLEMENTED** | `AuthStore.rotate_session` and `auth.rotate_session` exist and are database-tested, but no `/api/v1/auth/renew` route exists. | Reviewed route/wiring, CSRF/Origin/session checks, tests for old-session replay and concurrent rotation, updated route register. |
| G-08 | `authorize_organisation()` wired to an operational route | **NOT IMPLEMENTED** | The authorization helper and unit tests exist; no tenant-scoped operational route calls it. Current protected routes are `/api/v1/me` and `/api/v1/me/organisations`, not organisation-operational routes. | A real tenant-scoped route (for example Inventory Core) wired through the helper, with cross-tenant and permission-negative tests. |
| G-09 | Complete route-to-permission and QA trace register | **OPEN** | Current route inventory exists only in scattered documentation. No row-level register maps every route to permission, requirement, fixture, test ID and evidence. | Reviewed register covering anonymous, session, tenant and future platform routes; automated policy check where practical. |
| G-10 | Browser E2E | **BLOCKED / NOT EXECUTED** | No browser test runner, deterministic browser identity fixture or executed evidence exists. A plan is recorded in [BROWSER-E2E-PLAN.md](BROWSER-E2E-PLAN.md). | Implemented harness, isolated environment, executed scenarios with fixture IDs, command and sanitized evidence path. |
| G-11 | Browser/proxy cookie and header preservation | **NOT EXECUTED** | Proxy source exists; automated browser evidence for multiple `Set-Cookie`, spoofed identity headers, CORS and direct API denial does not. | Executed browser/proxy evidence meeting QA-001 `WEB-02` / `PCP-WEB-02`. |
| G-12 | Live/production identity provider | **NOT IMPLEMENTED** | No real identity provider is selected or configured. Unit evidence uses an in-process controlled issuer. | Approved provider, region, DPA/data handling, budget and production configuration; independent verification. |
| G-13 | Independent Security review of current implementation | **OPEN** | Security review package is prepared; no approval recorded. | Fresh independent review verdict with findings dispositioned. |
| G-14 | Independent Database review of SQL, ACLs and RLS | **OPEN** | Tests exist; no fresh approval of effective grants, function ownership and policy composition recorded. | Catalog-backed review and verdict for migrations `0001`-`0004` and role provisioning. |
| G-15 | Independent Backend/API review | **OPEN** | Authorization/session boundary not approved. | Review of FastAPI boundary, error contracts, route protection and tenant context. |
| G-16 | QA acceptance of executable evidence | **OPEN** | QA-001 remains OPEN/NOT APPROVED; browser and traceability gaps remain. | QA disposition against reproducible evidence; no `BLOCKED`/`NOT VERIFIED` row converted to pass. |
| G-17 | Inventory Core design | **PROPOSED** | Corrected design at [INVENTORY-CORE-DESIGN.md](../product/INVENTORY-CORE-DESIGN.md); no schema, migration, API or UI exists. | MD approval of scope and permission matrix; G-07/G-08/G-09 closure; reviewed migration/API plan. |
| G-18 | Platform Control Plane minimum foundation | **NOT IMPLEMENTED** | No platform schema, route, permission, audit or test. | The mandatory identity/session prerequisite sequence, then scoped PCP packages. |
| G-19 | Release-owner go/no-go | **OPEN** | MD retains final release authority. | Complete gate evidence and an explicit MD disposition. |

## Current implemented route surface

This table is a source inspection, not a full permission register. It exists to
prevent the current surface from being overstated.

| Method | Route | Protection | Permission | Notes |
|---|---|---|---|---|
| GET | `/api/v1/health/live` | Anonymous | n/a | Process liveness; no database probe. |
| GET | `/api/v1/health/ready` | Anonymous | n/a | Database readiness; 503 when unavailable. |
| GET | `/api/v1/auth/oidc/start` | Anonymous | n/a | 503 `AUTH_NOT_CONFIGURED` when OIDC is not configured. |
| GET | `/api/v1/auth/oidc/callback` | Anonymous transaction | n/a | Single-use state/nonce/PKCE validation. |
| GET | `/api/v1/auth/session` | Optional session | n/a | Reports safe session state; returns CSRF token when authenticated. |
| POST | `/api/v1/auth/logout` | Optional session; Origin always; CSRF when authenticated | n/a | Idempotent sign-out. |
| GET | `/api/v1/me` | Required session | n/a | Account metadata only. |
| GET | `/api/v1/me/organisations` | Required session | n/a | Active memberships only. |
| GET | `/api/v1/health/ready` | Next.js same-origin proxy | n/a | Forwards readiness; not a business route. |
| Any | `/api/v1/{allowlisted path}` | Next.js same-origin proxy | n/a | Transport only; no identity injection. |

There is **no** tenant-scoped operational route yet. Consequently there is no
route that currently proves the `authorize_organisation()` browser/API path
end-to-end.

## What the 2026-11-30 evidence does and does not prove

The historical evidence supports:

- the listed unit/API checks passed in the recorded environment;
- the identity/session database functions and session lifecycle behaved as
  asserted in the disposable PostgreSQL suite;
- the tenant RLS suite observed scoped reads, cross-tenant denials, missing
  context denial and transaction-local GUC cleanup under `opspilot_app`;
- lint/typecheck/build passed for the recorded web revision;
- no browser E2E, live identity provider or production environment was used.

It does not prove:

- release readiness or production suitability;
- that every protected route is correctly protected;
- that browser login, expiry, logout, CSRF or denied-state UX work;
- that the Next.js proxy preserves all cookies/headers in a real browser;
- that independent Security, Database, Backend/API or QA review has passed;
- that the non-production acceptable residual risk is acceptable in production.

## Reconciliation rules

- The audit's non-production acceptance and the release gate's NOT READY verdict
  are retained in all future summaries.
- A later green CI run does not close a gate by itself; the relevant reviewer must
  assess the evidence. CI is necessary but not sufficient.
- No historical result is relabelled as a fresh result. A fresh run must record
  its own command, commit, environment, date and sanitized evidence.
- Any document that says Release 0.2A is ready without the above gates must be
  treated as incorrect until reconciled here and by the MD.
