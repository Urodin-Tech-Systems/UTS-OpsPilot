# Sprint 3 plan

- **Status:** `PROPOSED / NOT APPROVED`.
- **Date:** 2026-12-01
- **Baseline:** `ba3f19835e98947b9600e5f654bf0f71057388fa` plus the
  documentation/CI worktree changes from 2026-12-01.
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
| Branch/base | `main` at `ba3f198`; documentation/CI changes uncommitted in the worktree. |
| Identity/session implementation | Present, non-production only; unapproved. |
| Session rotation API | **NOT IMPLEMENTED** (`AuthStore.rotate_session` exists; no renewal route). |
| Tenant authorization wiring | **NOT IMPLEMENTED** on a real operational route. |
| Route-to-permission register | **INCOMPLETE**. |
| Browser E2E | **BLOCKED / NOT EXECUTED**; plan exists. |
| Inventory Core | **PROPOSED** design only; no code, migration or UI. |
| CI | Workflow present; first remote run pending. |
| Independent review | Security, Database, Backend/API and QA closure remain open. |

Historical executed evidence (not rerun by the documentation/CI task): default
backend suite `78 passed, 34 skipped`; identity database suite `29 passed`;
tenant RLS suite `5 passed` (2026-11-30). See
[QA-001](../quality/QA-001-test-strategy.md) and the
[gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md).

## 3. Increment order

### Phase S3.0 - Documentation and CI foundation (this task)

**Status:** documentation and CI files present in the worktree; verification and
review pending. No application code or migration was changed.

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

**Status:** blocked on decisions and review; not started.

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

**Status:** proposed; can begin for existing flows once tooling is approved.

Work packages:

1. Approve Playwright (or an alternative) and add dependencies/scripts in a
   reviewed change.
2. Implement the test-only OIDC fixture and synthetic seed/cleanup.
3. Implement current-flow scenarios: unauthenticated state, successful login,
   callback failures, logout/back replay, no-membership state, API unavailable,
   CSRF/Origin rejection.
4. Add rotation scenarios only after S3.1-A exists.
5. Run twice for determinism, sanitize evidence and submit for QA review.

Exit criteria:

- all currently implementable required scenarios have executed browser evidence;
- evidence paths and fixture IDs are recorded;
- `BLOCKED`/`NOT VERIFIED` rows are not converted to pass;
- the browser gate reconciliation is updated.

### Phase S3.3 - Inventory Core database and API

**Status:** not started; blocked on S3.1 and approval of the remaining Inventory fields, lifecycle and audit details.

Prerequisites:

- S3.1 exit criteria met;
- MD-approved `inventory.read`/`write`/`manage` entitlement matrix recorded
  2026-12-01; remaining field/lifecycle/audit approvals are still required;
- approval of fields, lifecycle invariants and audit actions;
- reviewed migration number/runner and database design.

Work packages:

1. Reviewed migration for sites/assets, constraints, indexes, forced RLS and
   least-privilege grants (suggested number `0005`, not created).
2. Repository/service layer using parameterized SQL and a single transaction
   boundary.
3. API routes with `inventory.read/write/manage`, CSRF/Origin, tenant selector
   validation and the error contract in the
   [Inventory design](INVENTORY-CORE-DESIGN.md).
4. Audit events and fail-closed behaviour for sensitive mutations.
5. API/database tests for auth, RBAC, tenant isolation, RLS, archive invariants,
   validation and audit.

Exit criteria:

- catalog assertions prove forced RLS, policies and grants;
- cross-tenant and missing-permission tests fail closed;
- archive never hard-deletes and site archival respects active assets;
- audit events are correct and contain no secrets;
- independent database/backend review passes or findings are dispositioned.

### Phase S3.4 - Inventory Core web experience

**Status:** not started; blocked on S3.3.

Work packages:

1. Approved organisation inventory page and navigation entry.
2. Loading, empty, denied, error/retry and read-only states.
3. Create/edit and archive/restore flows with permission-aware controls and
   server-confirmed state.
4. Keyboard/accessibility checks.
5. Browser E2E for member/admin/viewer and tenant-boundary cases.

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

S3.2 can start in parallel only for flows that do not require S3.1-A/B. Browser
evidence for rotation and tenant authorization is blocked until those routes
exist.

## 5. Now-unblocked versus gate-blocked work

| Work | Status | Reason |
|---|---|---|
| Documentation index, gate reconciliation, command catalogue | **Unblocked, present** | Documentation only. |
| CI workflow | **Unblocked, unverified** | Uses disposable services; first remote run pending. |
| Browser E2E plan | **Unblocked, proposed** | Planning only. |
| Inventory design correction | **Unblocked, proposed** | Design only; no schema/code. |
| Inventory schema/API/UI | **Blocked** | Permission approval, S3.1 route wiring, route register and DB review. |
| Session renewal route | **Blocked pending approval** | Changes security behaviour; requires review and tests. |
| Tenant authorization route | **Blocked pending approval** | Changes protected-route surface; requires route register and tests. |
| Live provider/production deployment | **Blocked** | Provider, hosting, budget, DPA/residency and production-risk decisions. |
| Platform Control Plane implementation | **Blocked** | Mandatory identity/session review sequence; not Sprint 3 scope. |

## 6. Risks and controls

| Risk | Control |
|---|---|
| Documentation claims outrun evidence | Status labels, dated evidence, gate reconciliation, no `BLOCKED` as pass. |
| CI green is mistaken for release approval | CI states checks only; independent review remains separate. |
| Permission matrix remains ambiguous | MD-approved matrix; any change requires approval and action-to-permission tests. |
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
3. Approval of the browser E2E tool and test-only OIDC fixture approach.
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
