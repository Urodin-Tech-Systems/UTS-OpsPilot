# Sprint 3 plan

> **Historical sprint plan.** Sprint 3 work has been consolidated into the merged MVP 3 baseline. This is not an active task list. See [current product scope](MVP-SCOPE.md) and [MVP 3 acceptance](../quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md).

- **Status:** `IN PROGRESS / NOT APPROVED`.
- **Date:** 2026-12-07 (original plan 2026-12-01).
- **Baseline:** S3.0 committed at `bfedb22b50770ae25db0de9a91fc002aca1cef89`
  on `main`; S3.1-S3.4 are committed on `release/0.2a-verification` at
  `3860273` (pull request #1, still draft).
- **Release effect:** Release 0.2A remains **NOT READY**. This plan sequences
  work; it does not approve any gate.

## 1. Objective

Move from the current unapproved identity/session slice to a defensible first
operational capability (Inventory Core) **without** pretending the release is
ready. The plan is deliberately gate-first:

1. make the current state reviewable and reproducible;
2. close the identity/session wiring and evidence gaps;
3. establish browser E2E evidence;
4. then implement and verify Inventory Core;
5. submit the evidence for independent review and MD disposition.

## 2. Current baseline

| Item | State |
|---|---|
| Branch/base | `main` at `bfedb22`; S3.1-S3.4 committed on `release/0.2a-verification` (`3860273`), PR #1 draft. |
| Identity/session implementation | Present, non-production only; unapproved. |
| Session rotation API | **COMMITTED + CI EVIDENCE / REVIEW OPEN**; `POST /api/v1/auth/renew`, API tests and browser rotation test pass locally and in CI run `47622254409`. |
| Tenant authorization wiring | **COMMITTED + CI EVIDENCE / REVIEW OPEN**; `GET /api/v1/organisations/{organisation_id}/inventory/access` uses `authorize_organisation()` and is covered by API and browser tests. |
| Route-to-permission register | **COMMITTED / PENDING REVIEW**; see [ROUTE-PERMISSION-REGISTER.md](../quality/ROUTE-PERMISSION-REGISTER.md). |
| Browser E2E | **COMMITTED + CI EVIDENCE; QA REVIEW OPEN**; Playwright harness and OIDC stub; `43 passed (1.9m)` in CI run `47622254409` (29 auth/tenant + 14 inventory), including `E2E-ERROR-002`. |
| Inventory Core DB/API | **COMMITTED + CI EVIDENCE; REVIEW OPEN**; migration, store and routes pass local and CI tests. |
| Inventory Core UI (S3.4) | **COMMITTED + CI EVIDENCE; REVIEW OPEN**; organisation inventory page, forms, read-only/denied states and 14 browser tests across 13 IDs; reviewed screenshots in `docs/quality/evidence/s3.4/`. |
| Deployment/proxy foundation | **COMMITTED (LOCAL EVIDENCE)**; Nginx local proxy, TLS and docs. Production hosting `NOT IMPLEMENTED`. |
| CI | Run `47622254409` passed all three jobs on `3860273`; branch protection remains open. |
| Independent review | Security, Database, Backend/API and QA closure remain open. |

Fresh local evidence on 2026-12-06 against the S3.1/S3.2/S3.3/S3.4 worktree
plus remediation (now committed): default backend suite `118 passed, 43
skipped`;
inventory API and constraint mapping `22 passed`; inventory store/DB `5 passed`
(including both deterministic site-lock serialisation tests);
tenant RLS suite `6 passed`; identity database suite `32 passed`; browser E2E
`43 passed` (29 auth/tenant + 14 inventory, including `E2E-ERROR-002`); backend
lint and frontend lint/typecheck/build passed. Nginx local `nginx -t` passed and
health/readiness returned `200`. The E2E runner now pins
`ghcr.io/astral-sh/uv:python3.13-bookworm-slim`, waits on real database
queries and fails the run with container logs on error. The CI `Browser E2E
checks` job ran green on 2026-12-06 (run `47622254409`, `43 passed (1.9m)`).
Historical 2026-11-30
evidence remains `78 passed, 34 skipped`, `29 passed` and `5 passed`. See
[QA-001](../quality/QA-001-test-strategy.md) and the
[gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md). These
are local and CI results for an unreviewed implementation, not independent
review or release approval.

## 3. Increment order

### Phase S3.0 - Documentation and CI foundation (S3.0 baseline)

**Status:** committed and pushed as `bfedb22`; CI run `46661290922` passed both
backend and frontend jobs. Branch protection/review settings remain open.

Scope:

- documentation index, conventions and contribution checklist;
- gate reconciliation preserving non-production acceptance and NOT READY;
- command catalogue with stable IDs and verification status;
- GitHub Actions CI for lint, unit tests, tenant RLS integration, identity
  database integration and frontend checks;
- browser E2E plan;
- corrected Inventory Core design and permission matrix;
- this revised plan.

Exit criteria:

- files review cleanly and links resolve;
- YAML is syntactically valid and the first remote run is recorded;
- no command or check is marked tested without evidence;
- no application code, migration or security behaviour changed.

**Not an exit criterion:** passing CI. CI does not close a release gate without
review.

### Phase S3.1 - Identity/session gate closure

**Status:** local implementation complete for S3.1-A/B/C and the evidence rerun;
commit, fresh CI and independent review remain open.

Work packages:

1. **S3.1-A Session rotation route** - add an approved `/api/v1/auth/renew`
   (or equivalent) using the existing `rotate_session` boundary, with session,
   CSRF, Origin and old-cookie replay tests.
2. **S3.1-B Tenant authorization route** - wire `authorize_organisation()` to a
   minimal, reviewed tenant-scoped route (recommended:
   `GET /api/v1/organisations/{organisation_id}` requiring
   `organisation.read`) before Inventory. This proves the chain
   account -> membership -> permission -> transaction-local tenant context.
3. **S3.1-C Route-permission register** - map every existing and new route to
   permission, requirement, fixture, test ID and evidence. Include anonymous and
   proxy routes explicitly.
4. **S3.1-D Database/security review** - obtain fresh independent review of
   effective grants, function ownership, forced RLS, policies and negative-test
   coverage.
5. **S3.1-E Evidence rerun** - rerun the backend, identity, RLS and frontend
   checks on the commit under review; record commands and sanitized evidence.

Completed locally on 2026-12-02 (uncommitted): renewal route and tests; tenant
authorization route and tests; updated route register; backend default suite,
identity database suite, tenant RLS suite, lint/typecheck and browser E2E all
passed. Fresh CI, sanitized evidence and independent review are still required.

Exit criteria:

- rotation is exposed and tested, or is explicitly deferred by the accountable
  authority with a recorded rationale;
- a real tenant route rejects forged selectors and missing permissions with no
  tenant context or data leak;
- route register is complete for the current surface;
- no unresolved Critical/High finding from the applicable reviewers;
- evidence is fresh for the reviewed commit.

**Gate:** S3.1 is the critical path for any Inventory schema/API work.

### Phase S3.2 - Browser E2E foundation

**Status:** local harness implemented; `43 passed` on 2026-12-06 (29 auth/tenant
+ 14 inventory). Commit, CI, sanitized evidence retention and QA review remain
open.

Work packages:

1. `[x]` Add Playwright/axe dependencies, scripts and configuration.
2. `[x]` Implement the test-only OIDC fixture and synthetic seed/cleanup.
3. `[x]` Implement current-flow scenarios.
4. `[x]` Add rotation and tenant-route scenarios after S3.1-A/B existed.
5. `[~]` Run twice for determinism (done); sanitize evidence and submit for QA
   review (outstanding).

Exit criteria:

- all currently implementable required scenarios have executed browser evidence;
- evidence paths and fixture IDs are recorded;
- `BLOCKED`/`NOT VERIFIED` rows are not converted to pass;
- the browser gate reconciliation is updated.

### Phase S3.3 - Inventory Core database and API

**Status:** `IMPLEMENTED / LOCAL EVIDENCE / UNCOMMITTED; REVIEW OPEN`. Work
proceeded on the uncommitted S3.1/S3.2 worktree (extended by S3.4) under the
MD-approved permission
matrix. Independent Database/Backend/Security/QA review, fresh CI and the
remaining field/lifecycle/audit approvals are still open.

Prerequisites:

- S3.1 exit criteria met;
- MD-approved `inventory.read`/`write`/`manage` entitlement matrix recorded
  2026-12-01; remaining field/lifecycle/audit approvals are still required;
- approval of fields, lifecycle invariants and audit actions;
- reviewed migration number/runner and database design.

Work packages:

1. `[x]` Migration `0005_inventory_core.sql` for sites/assets, constraints,
   indexes, forced RLS and least-privilege grants (review open).
2. `[x]` Store/service layer using parameterized SQL and a single transaction
   boundary (`inventory_store.py`).
3. `[x]` API routes with `inventory.read/write/manage`, CSRF/Origin, tenant
   selector validation and the error contract (`inventory.py`).
4. `[x]` Audit events and fail-closed behaviour for sensitive mutations.
5. `[x]` API/database tests for auth, RBAC, tenant isolation, RLS, archive
   invariants, validation and audit.
6. `[ ]` Independent database/backend/security review and CI evidence.

Exit criteria:

- catalog assertions prove forced RLS, policies and grants;
- cross-tenant and missing-permission tests fail closed;
- archive never hard-deletes and site archival respects active assets;
- audit events are correct and contain no secrets;
- independent database/backend review passes or findings are dispositioned.

### Phase S3.4 - Inventory Core web experience

**Status:** `IMPLEMENTED / LOCAL EVIDENCE / UNCOMMITTED; REVIEW OPEN`. The
organisation inventory page, permission-aware controls, read-only/denied states
and browser coverage exist locally. S3.3 review, commit, fresh CI and independent
QA review remain open.

Work packages:

1. `[x]` Approved organisation inventory page and navigation entry.
2. `[x]` Loading, empty, denied, error/retry and read-only states.
3. `[x]` Create/edit and archive/restore flows with permission-aware controls and
   server-confirmed state.
4. `[x]` Keyboard/accessibility checks (desktop and 390x844 mobile).
5. `[x]` Browser E2E for member/admin/owner/viewer and tenant-boundary cases
   (`apps/web/e2e/inventory.spec.ts`, 14 passed locally).

Exit criteria:

- no protected data appears in a denied/expired state;
- viewer cannot mutate through UI or direct API;
- member cannot archive/restore unless the approved matrix changes;
- browser evidence is recorded and reviewed.

### Phase S3.5 - Release evidence and disposition

**Status:** not started.

Work packages:

1. Rerun all applicable checks on the release candidate.
2. Update the gate reconciliation and QA evidence log.
3. Obtain Security, Database, Backend/API and QA dispositions.
4. Present the complete evidence package to the MD.
5. Update the release notes with only verified claims.

Exit criteria:

- every Must criterion has reproducible evidence;
- zero unresolved Critical/High findings;
- browser E2E passes;
- route-permission register is complete;
- migration/recovery evidence is reproducible;
- MD records an explicit go/no-go.

## 4. Dependency map

```text
S3.0 Documentation/CI
        |
        v
S3.1 Identity/session gate closure ---- S3.2 Browser E2E foundation
        |                                      |
        +------------------+-------------------+
                           v
                 S3.3 Inventory DB/API
                           |
                           v
                 S3.4 Inventory web/E2E
                           |
                           v
                 S3.5 Review and disposition
```

S3.2 now covers the rotation and tenant-authorization flows because S3.1-A/B
are committed on the release branch. The evidence is local and CI, not
independent review.

## 5. Now-unblocked versus gate-blocked work

| Work | Status | Reason |
|---|---|---|
| Documentation index, gate reconciliation, command catalogue | **Unblocked, present** | Documentation only. |
| CI workflow | **CI VERIFIED (`3860273`)** | Run `47622254409` passed all three jobs on `3860273`; branch protection/review settings remain open. |
| Browser E2E harness | **Committed, CI-verified** | Playwright + OIDC stub; `43 passed (1.9m)` in CI (29 auth/tenant + 14 inventory); QA review open. |
| Inventory design and implementation | **Committed, CI-verified** | Migration `0005`, store/API, tests and the S3.4 UI exist and pass local/CI checks; independent Database/Backend/Security/QA review open. |
| Inventory schema/API | **Committed, CI-verified** | Migration/store/routes and tests pass locally and in CI; independent review open. |
| Inventory UI | **Committed, CI-verified** | Inventory page and 14 browser tests across 13 IDs pass locally and in CI; reviewed screenshots captured; S3.3 review and QA review open. |
| Nginx reverse-proxy foundation | **Committed (local evidence)** | Local TLS/headers/routing verified; production TLS/DNS `NOT IMPLEMENTED`. |
| Central hosting / geographic recovery / customer-hosted / managed support | **Design only** | ADR/direction recorded; infrastructure and implementation `NOT IMPLEMENTED`. |
| Session renewal route | **Committed, CI-verified** | API and browser tests pass; independent review required. |
| Tenant authorization route | **Committed, CI-verified** | API and browser tests pass; independent review required. |
| Live provider/production deployment | **Blocked** | Provider, hosting, budget, DPA/residency and production-risk decisions. |
| Platform Control Plane implementation | **Blocked** | Mandatory identity/session review sequence; not Sprint 3 scope. |

## 6. Risks and controls

| Risk | Control |
|---|---|
| Documentation claims outrun evidence | Status labels, dated evidence, gate reconciliation, no `BLOCKED` as pass. |
| CI green is mistaken for release approval | CI states checks only; independent review remains separate. |
| Permission matrix drifts from the MD-approved definition | MD-approved matrix; any change requires approval and action-to-permission tests. |
| Inventory scope expands into monitoring/CMDB | Explicit non-goals; reject out-of-scope fields and workflows. |
| Local Windows tests fail due Application Control | Use Linux runner; never patch compiled extensions or skip DB tests. |
| Browser E2E depends on a real provider | Deterministic test-only OIDC fixture; no real credentials. |
| Archive becomes destructive | No delete route; lifecycle invariants and audit. |
| Unreviewed migration reaches an existing database | Reviewed numbering/runner, backup, forward correction; no automatic destructive rollback. |
| Stale architecture/status text | Link to the gate reconciliation and update on change. |

## 7. Decisions required

1. Inventory permission matrix: **approved by MD on 2026-12-01**; field,
   lifecycle and audit details remain to be approved.
2. Approval to add a session renewal route and a minimal tenant authorization
   route, with their exact contracts.
3. Review/approval of the implemented Playwright harness and test-only OIDC
   fixture, plus sanitized evidence retention and a CI browser-job decision.
4. Migration numbering/runner and database review process.
5. Audit action names, detail bounds and retention/export policy.
6. Production provider, hosting/region, budget, DPA/data handling and production
   risk disposition (not required to start S3.1, required before production).

## 8. Sprint 3 definition of done

Sprint 3 is complete only when the approved scope has:

- fresh, reproducible evidence for the reviewed commit;
- a complete route-permission register;
- passed browser E2E for the required scenarios;
- database catalog evidence for RLS/grants/policies;
- independent Security, Database, Backend/API and QA dispositions;
- an updated gate reconciliation and release notes;
- an explicit MD release decision.

Documentation completion, a CI green run or a passing build alone is not Sprint 3
completion.
