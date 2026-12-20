# Phase 1 MVP readiness assessment

> **Historical Phase 1 assessment.** This assessment predates the merged MVP 2 and MVP 3 work. It is retained as a milestone record, not a current release verdict. See [MVP 3 acceptance](../quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md).

- **Date:** 2026-12-14
- **Branch:** `feat/p0.6-demo-documentation`
- **Baseline commit:** `3956de4` (RP-initiated Keycloak logout and account
  switching), present locally and on `origin/feat/p0.6-demo-documentation`
  (verified by `git fetch` 2026-12-14), plus the custodian-label fix in the
  commit that carries this document.
- **Scope of this assessment:** source inspection, locally executed test
  suites, live HTTP checks through Nginx, and a live authenticated browser
  probe (Playwright/Chromium, `ignoreHTTPSErrors` for the local self-signed
  certificate) against the running demo stack on 2026-12-14. Items that
  could not be executed are marked **NOT VERIFIED**, never PASS.
- **Companion documents:**
  [Open decisions and resolutions](OPEN-DECISIONS-AND-RESOLUTIONS.md),
  [Inventory UX assessment](../quality/INVENTORY-UX-ASSESSMENT.md),
  [Release 0.2A gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md).

## Bottom line

**Phase 1 MVP is demo-ready, subject to the integration steps in §5. It is
not production-ready, and nothing in this assessment changes that.**

The cumulative P0.1–P0.6 implementation (identity/session boundary,
organisation and member administration, inventory, asset transfers, audit
viewer/CSV, reproducible demo environment) is implemented, locally tested
on 2026-12-14, and demonstrated live through the Nginx/Keycloak demo stack.
The previously open product blockers R-05, WEB-01, SEC-01 and SEC-02 are
resolved in code (see the decisions document). G-18 (Platform Control
Plane) is **deferred past Phase 1 by UTS management decision on 2026-12-14**
(ADR-006 remains `Proposed`), and Phase 1 integration received UTS management
**CONDITIONAL GO** the same day: a single draft PR to `main` is authorised
for preparation/validation, with CI required to pass and merge gated on
satisfactory evidence plus final PR review. Release classification:
**Phase 1 non-production MVP / demonstration release** (no
production-readiness claim is authorised).

What still stands between this branch and `main` is process, not features:
there is **no CI run on any `feat/p0.3`–`feat/p0.6` commit** (the workflow
triggers only on `main`, `release/**`, pull requests to `main`, and manual
dispatch — `.github/workflows/ci.yml`), no pull request exists for the
P0.6 stack yet, and the independent review gates G-13/G-14/G-15/G-16 remain
open. Those reviews are production-readiness gates; they do not block a
clearly-labelled non-production MVP demonstration, but they must not be
represented as satisfied.

## MVP demonstration-ready vs production-ready

| | Phase 1 MVP (demo) | Production SaaS |
|---|---|---|
| Data | Synthetic demo data only (`.invalid` identities) | Real tenant data — not approved |
| Identity provider | Local Keycloak realm (`opspilot-demo`) | Approved provider/region/DPA — **G-12 open** |
| Hosting | Developer workstation, Docker Compose, self-signed cert | Approved hosting/TLS — not implemented |
| Reviews | Independent reviews outstanding (G-13–G-16) | Required before any production tenant |
| Residual risks | SEC-001 tenant-GUC accepted for non-production only | Must be dispositioned/closed |
| Support model | Operator runbooks + seed script | Platform Control Plane (G-18) required |

## 1. Current repository state (verified 2026-12-14)

| Item | State |
|---|---|
| Working branch / HEAD | `feat/p0.6-demo-documentation` @ `3956de4` (+ this commit) |
| Upstream | `origin/feat/p0.6-demo-documentation` @ `3956de4`; `git fetch` succeeded, local == remote |
| `main` | `bfedb22` (unchanged); tag `v0.1.0` |
| Working tree | Clean except preserved untracked files (`.postman/`, `postman/`, `err1.txt`, `err2.txt`) — untouched |
| Stacked branches | Linear ancestry: `684d829` (P0.3) → `6608be7` (P0.4) → `fbcd144` (P0.5) → `10a6dd6`, `8552010`, `3956de4` (P0.6 + logout fix). All branch tips are ancestors of P0.6 HEAD; no divergent stacked work |
| Existing PR | PR #1 (draft, `release/0.2a-verification` → `main`, MERGEABLE) predates P0.3–P0.6 and is superseded by the cumulative P0.6 branch; see §5 |
| CI on P0.3–P0.6 | **None.** `gh run list --branch feat/p0.6-demo-documentation` returns `[]`; workflow does not trigger on `feat/**` pushes |
| Demo stack | Running and healthy 2026-12-14: db, api, web, nginx (8080/8443), keycloak (8081) |

### Implementation state of P0.1–P0.6

| Phase | Content | State |
|---|---|---|
| P0.1 | Foundation (main): modular monolith, health endpoints, migrations 0001–0002 | MERGED to `main` (`bfedb22`) |
| P0.2 / 0.2A | OIDC session boundary, tenant RBAC/RLS, Inventory Core; the UTS G-19 GO decision 2026-12-12 for restricted non-production scope at `13527aa` | Implemented on `release/0.2a-verification`, ancestor of P0.6; prior CI evidence at `48ddd29` (run 48858535393) |
| P0.3 | Organisation & member administration (`684d829`) | Implemented; **not CI-verified** |
| P0.4 | Asset accountability transfers (`6608be7`) | Implemented; **not CI-verified** |
| P0.5 | Audit viewer, dashboard, CSV export (`fbcd144`) | Implemented; **not CI-verified** |
| P0.6 | Demo environment, guided demo, manual test guide (`10a6dd6`, `8552010`) | Implemented |
| Logout fix | RP-initiated Keycloak logout + account switching, migration 0012 (`3956de4`) | Implemented; account switching **manually verified by the release owner** per task brief; **not CI-verified** |

Stale-issue check: no source-level residue was found for R-05, WEB-01,
SEC-01 or SEC-02 (details in the decisions document). Historical gate rows
in the 0.2A reconciliation that describe those items as open are superseded
for Phase 1 purposes by this assessment + the decisions document; the
historical record itself is retained unchanged.

## 2. Evidence produced 2026-12-14

| Check | Command / method | Result |
|---|---|---|
| Backend unit/API suite | `pytest apps/api/tests -q` (temp venv, frozen lockfile + dev extra) | **279 passed** |
| Backend targeted (inventory + transfers) after custodian-label fix | `pytest apps/api/tests/test_inventory.py apps/api/tests/test_transfers.py -q` | **39 passed** |
| Backend lint | `ruff check apps/api` | **All checks passed** |
| Frontend unit suite | `npm run test:unit` (Playwright unit config) | **45 passed** |
| Frontend typecheck | `npm run typecheck` (`tsc --noEmit`) | **Clean** |
| HTTP through Nginx | `curl -k https://localhost:8443/nginx-health`, `/api/v1/health/ready`, `/`, HTTP→HTTPS 308 | **200 / ready / 200 / 308** |
| Live authenticated write (WEB-01) | Playwright/Chromium vs demo stack: Keycloak login as `demo.admin`, organisation select, **create site via UI through Nginx** | **PASS** — site created and rendered, "Site created." confirmation, zero console errors. Screenshots: `docs/quality/evidence/p0.6/phase1-inventory-live.png`, `phase1-site-created-live.png` |
| Live custodian label | Same probe after rebuild | Recorded in §3 row "Asset accountability display" |
| Database-backed suites (`tests/`: identity/RLS/inventory Postgres) | Not rerun 2026-12-14 (requires disposable-PostgreSQL harness) | **NOT VERIFIED today**; last evidence CI run 48858535393 at `48ddd29` |
| Browser E2E suite (43 tests, OIDC stub) | Not rerun 2026-12-14 | **NOT VERIFIED today**; last evidence CI run 47622254409 at `3860273` |

Environment note: the repository `.venv` is a broken junction-only stub;
tests were run with `UV_PROJECT_ENVIRONMENT` pointing at a temporary venv
synced from the frozen lockfile, so no repository dependency state changed.

## 3. Phase 1 acceptance checklist

Status key: **PASS** = executed evidence on 2026-12-14 (or live probe);
**IMPLEMENTED** = code + prior evidence, not re-executed today;
**NOT VERIFIED** = no executed evidence for this commit.

| # | Criterion | Test / evidence | Result | Remaining work |
|---|---|---|---|---|
| 1 | Demo environment repeatable startup | `scripts/demo/demo.sh up` (idempotent provision/migrate/seed); stack live 2026-12-14 | **PASS** (stack running; startup script previously exercised) | None for MVP |
| 2 | Authentication, logout, account switching | RP-initiated logout + encrypted `id_token_hint` (migration 0012) at `3956de4`; E2E in `auth.spec.ts`; MD manual verification per brief; live login probe 2026-12-14 | **PASS for login; logout/account-switching IMPLEMENTED + MD-manual-verified, not re-probed today** | CI run on the PR (see §5) |
| 3 | Organisation & member management | P0.3 (`684d829`); members workspace screenshot (2026-12-13); backend suite 279 passed includes members API tests | **IMPLEMENTED** (live member write not probed today) | Live member invite/role-change probe, or CI E2E |
| 4 | Role-based permissions | Route-permission register; authz roles owner/admin/member/viewer; permission-denied screenshot `evidence/s3.4/inventory-access-denied.png`; 403 handling in panels (`onAccessLost`) | **IMPLEMENTED** | Viewer-role live probe recommended before demo |
| 5 | Inventory & asset lifecycle | Sites/assets CRUD + archive/restore; live site-create probe 2026-12-14; inventory DB tests (prior CI) | **PASS (site create live); asset CRUD IMPLEMENTED** | Asset create/edit live probe (same pattern as site) |
| 6 | Transfers & accountability | P0.4 (`6608be7`); transfer lifecycle screenshots 2026-12-13; **custodian-label fix in this commit** (collapsed rows showed generic "Assigned member" — see UX assessment) | **PASS after fix** (targeted tests 39 passed; live check §2) | None for MVP |
| 7 | Audit viewer, filters, CSV | P0.5 (`fbcd144`); dashboard/filtered screenshots 2026-12-13; export allowlisted in proxy unit tests (45 passed) | **IMPLEMENTED** | Live CSV download probe recommended |
| 8 | Tenant isolation & DB security | RLS + forced RLS, tenant context derived server-side; migrations 0001–0012; SEC-001 residual documented | **IMPLEMENTED / NOT VERIFIED today** (Postgres suites not rerun) | CI database suites on PR run; G-14 review for production |
| 9 | Error handling & usability | Loading/error/empty/denied states in inventory/members/audit panels; session-expiry and DB-outage E2E (prior CI) | **IMPLEMENTED** | See UX assessment §4 for prioritised refinements |
| 10 | Documentation & manual testing | Guided demo, manual test guide, demo environment docs, this assessment | **PASS** (docs committed with the features) | Keep evidence index current (done in this commit) |

## 4. Remaining blockers and gates

**Phase 1 (MVP integration) blockers — process only:**

1. No CI evidence exists for `684d829`…`3956de4`. A pull request to `main`
   (or a manual `workflow_dispatch` run) must produce a green run on the
   exact HEAD before merge. This is the single largest evidence gap.
2. ~~A new MD G-19 disposition is required for integrating the cumulative
   P0.3–P0.6 stack to `main`.~~ **Recorded 2026-12-14: MD CONDITIONAL GO**
   authorises preparing and validating integration via a single draft PR.
   Conditions: CI must execute against the cumulative branch and pass; any
   failures/newly discovered defects resolved and documented; existing
   security/database/backend/QA review requirements remain visible; no
   production-readiness claim; actual merge requires satisfactory
   integration evidence and final PR review. The P0.3–P0.6 feature
   branches must be preserved until integration is completed and verified.
3. PR #1 must be dispositioned (see §5) so there is exactly one integration
   path to `main`.

**Production-readiness gates (not Phase 1 MVP blockers; must stay visibly
open):** G-12 live production IdP selection, G-13 independent Security
review, G-14 independent Database review, G-15 independent Backend/API
review, G-16 QA acceptance, G-18 Platform Control Plane (deferred, see the
decisions document), production hosting/TLS/backup/PITR. No independent
sign-off is claimed or implied by this document.

**Known defects found and fixed in this assessment:**

- Collapsed asset rows displayed the generic text "Assigned member"
  instead of the custodian's name (accountability clarity). Fixed by
  exposing `custodian_label` on the asset read path; regression test added.

## 5. Recommended integration sequence (no merge performed)

1. Push this commit to `feat/p0.6-demo-documentation`.
2. Open a **new** draft PR `feat/p0.6-demo-documentation` → `main`
   (PR #1's head `release/0.2a-verification` is an ancestor and cannot be
   retargeted to carry P0.3–P0.6 content; a new PR is cleaner than trying
   to update PR #1). Title the PR as the cumulative Phase 1 MVP stack and
   link this assessment.
3. Let CI run on the PR (triggers on pull requests to `main`): Backend,
   Frontend, Nginx E2E, Browser E2E jobs, including the disposable-
   PostgreSQL suites. Record the run ID on the PR.
4. Close PR #1 as superseded (do not merge both; P0.6 contains PR #1's
   head commit `0c1a662` as an ancestor) — after the new PR's CI is green.
5. ~~Obtain the UTS G-19 disposition~~ — **recorded 2026-12-14 as
   CONDITIONAL GO (see §4 item 2)**; UTS retains final merge review
   required before merging.
6. Only after satisfactory CI evidence and final PR review: mark PR ready,
   merge `feat/p0.6-demo-documentation` → `main` (merge commit, preserving
   the stacked history). **Do not delete any P0.3–P0.6 feature branches
   until integration is completed and verified** (the UTS instruction
   2026-12-14); delete the stacked branches and `release/0.2a-verification`
   only afterwards, after verifying no unmerged commits remain
   (`git branch --merged origin/main`).
7. Configure branch protection on `main` before the merge: require the
   four CI jobs, require PR review, dismiss stale approvals. (Settings
   change — requires repo admin; not performed here.)

Do not tag or release from this sequence without a separate UTS management decision.

## 6. MVP completion addendum (feat/p1-mvp-completion, 2026-12-14)

On branch `feat/p1-mvp-completion` (based on `04c441b`): asset search
(F-02), full-width transfer panel with review-before-confirm (F-03) and
accurate pagination totals for assets/sites/members (F-04) are
implemented with backend, DB-level and E2E test code. Executed evidence:
backend suite **281 passed**, Ruff clean, frontend unit **46 passed**,
typecheck and lint clean. **Not executed in this pass:** disposable-
PostgreSQL suites, stub browser E2E, live demo role-based checks,
health/readiness through the rebuilt stack, and clean-environment
bootstrap (a live rebuild was aborted at the operator's request; no
demo volumes or data were reset or discarded). These remain required
before the Phase 1 completion claim is treated as fully verified.
PR #2 and branch `docs/production-readiness-sec001` (@ `a13ec53`) are
untouched. This remains a non-production MVP; SEC-001 still blocks any
production-readiness claim.

## SEC-001 implementation update (2026-12-15, `feat/sec001-tenant-isolation`)

The not-executed items above were addressed in the SEC-001 pass:
disposable-PostgreSQL suites executed (RLS+inventory 12 passed, identity
43 passed with one role-set assertion updated, new tenant-isolation
adversarial suite 13 passed), backend suite 295 passed, Ruff/typecheck/
lint/frontend-unit clean. SEC-001 Option D implemented (control plane +
per-tenant databases); production settings now reject shared mode.
Browser E2E and live demo results are recorded in the QA matrix
(`SEC-QA-07`..`SEC-QA-10`). Classification: **demo-ready and internally
verified production-capable MVP 1 candidate — not formally accepted**:
independent G-13/G-14/G-15 reviews and G-16 acceptance remain deferred,
and no production tenant data may be onboarded on the shared layout.

## Postscript — MVP 2A build (2026-12-15)

MVP 1 above was consolidated: PR #3 merged into `main` (merge commit
`d02f21e`) and milestone tag `v0.3.0-mvp1-internal.1` (`b16494b`) created.
MVP 2A (Service Registry and Monitoring Foundation) is implemented on
`feat/mvp2-service-monitoring-core` from that `main`; see
[SERVICE-REGISTRY-MONITORING.md](../product/SERVICE-REGISTRY-MONITORING.md)
and the MVP 2A section of the
[QA acceptance matrix](../quality/QA-ACCEPTANCE-MATRIX.md). The MVP 1
classification is unchanged by MVP 2A: internally verified, demonstrably
not yet independently reviewed or formally accepted, and not approved for
production tenant onboarding.
