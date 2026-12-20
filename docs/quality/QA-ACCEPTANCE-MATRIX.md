# QA acceptance matrix — Phase 1 MVP completion

> **Historical Phase 1 acceptance matrix.** Test counts and gate statuses are tied to the earlier milestone. Current MVP 3 results are in the [final acceptance report](MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md).

- Branch: `feat/p1-mvp-completion` (based on `feat/p0.6-demo-documentation` @ `04c441b`)
- Date: 2026-12-14
- Status key: PASS = executed in this pass; CODE+TESTS = implemented with
  tests written but not executed here; NOT VERIFIED = not executed.

| ID | Criterion | Evidence | Result |
|---|---|---|---|
| QA-01 | Backend suite (`pytest apps/api/tests`) | Local run, `.venv-p05` | **PASS — 281 passed** |
| QA-02 | Ruff (`ruff check apps/api tests/test_inventory_database.py`) | Local run | **PASS — all checks passed** |
| QA-03 | Frontend unit (`npm run test:unit`) | Local run, incl. new `inventory-search.unit.spec.ts` | **PASS — 46 passed** |
| QA-04 | TypeScript + lint | `tsc --noEmit`, `eslint .` | **PASS — clean** |
| QA-05 | Asset search is tenant-scoped, case-insensitive, literal (`%`/`_` escaped) | `tests/test_inventory_database.py::test_asset_search_is_tenant_scoped_case_insensitive_and_literal` | CODE+TESTS — not executed (needs disposable PostgreSQL) |
| QA-06 | Search param trimming/limits; totals in API shape | `test_inventory.py` search/total tests (in QA-01) | **PASS** (API layer); DB semantics per QA-05 |
| QA-07 | Pagination totals assets/sites/members; correct page text | API tests + panels render total only when ready | **PASS** (API/unit); live UI not probed |
| QA-08 | Transfer review-before-confirm; viewer sees no initiate/review/confirm | `transfers.spec.ts` updated (owner + viewer) | CODE+TESTS — E2E not executed |
| QA-09 | Browser E2E (stub stack: inventory incl. E2E-INV-014 search) | `inventory.spec.ts`, `demo.spec.ts` updated | NOT VERIFIED — not run in this pass |
| QA-10 | Live role checks owner/admin/member/viewer; health/readiness; console errors | Demo stack rebuild aborted at operator request before completion | **NOT VERIFIED** — remaining work |
| QA-11 | Clean-environment bootstrap in isolated disposable env | Not attempted (would need isolated compose project/volumes) | **NOT VERIFIED** — precisely: no fresh-volume `up`+migrate+seed was run; existing demo volumes untouched by design |
| QA-12 | Responsive (desktop/tablet/mobile) | CSS: transfer panel full-width, form grid collapses <=760px; prior s3.4 captures | CODE only; no new live viewport probe — NOT VERIFIED live |
| QA-13 | Audit/transfer workflows unchanged | No lifecycle/audit code changed; backend suite incl. transfer/audit tests (QA-01) | **PASS** at unit/API level; live workflow not probed |

Remaining MVP gaps before full Phase 1 verification: execute QA-05
(PostgreSQL suite), QA-08/QA-09 (E2E), QA-10 (live roles + health +
console) and QA-12 (live responsive) on a rebuilt stack, and QA-11 if a
disposable isolated bootstrap is sanctioned. None of these is claimed as
passed. Production-readiness limitations unchanged: SEC-001 blocks
production; PR #2 untouched.

## SEC-001 implementation pass (2026-12-15, `feat/sec001-tenant-isolation`)

Status key additions: DB-TESTED = executed against disposable PostgreSQL;
LIVE = executed/recorded below. G-13/G-14/G-15 independent reviews and
G-16 acceptance: DEFERRED (not claimed).

| ID | Criterion | Evidence | Result |
|---|---|---|---|
| SEC-QA-01 | Backend full suite | `pytest apps/api/tests -q` | **PASS — 295 passed** (incl. new tenant-routing + config fail-closed tests) |
| SEC-QA-02 | Ruff | `ruff check apps/api tests scripts/security` | **PASS — clean** |
| SEC-QA-03 | Tenant isolation adversarial DB suite | `tests/test_tenant_isolation_database.py` (disposable PG, 13 tests) | **PASS — 13 passed** |
| SEC-QA-04 | Existing DB suites (RLS, inventory, identity) | `test_database_rls`+`test_inventory_database` 12 passed; `test_identity_database` 44 passed (one role-set + one membership assertion updated for the new control roles, rerun passed) | **PASS — 12 + 44** |
| SEC-QA-05 | Frontend unit / TS / ESLint | `test:unit` 46 passed; `tsc --noEmit` clean; `eslint .` clean | **PASS** |
| SEC-QA-06 | Provisioning + migration | Idempotent provision, suspend, rotate, copy/reconcile in SEC-QA-03 suite | **DB-TESTED PASS** |
| SEC-QA-07 | Browser E2E (stub stack) | `scripts/e2e/run-e2e.ps1` disposable stack: **47 passed, 8 skipped** (demo/nginx/members/audit specs gated to demo stack), 0 failed. Includes inventory search (INV-014), transfers, tenant-security, CSRF/proxy and mobile layout (INV-013, after a colour-contrast fix #6b7972→#5e6a63). Fresh DB boot applies all 13 migrations (bootstrap evidence) | **PASS** |
| SEC-QA-08 | Live demo role checks (owner/admin/member/viewer), health, console | Demo api/web rebuilt (existing volumes untouched); nginx restarted to refresh upstream; `/health/live`+`/ready` 200 via https://localhost:8443; live demo E2E (`e2e/demo.spec.ts`, Keycloak owner login, sites, pagination totals, serial search) **1 passed, console errors []**. Admin/member/viewer permission semantics browser-tested on stub stack (INV-003/004/005/012) | **LIVE PASS (owner workflow, health, console)**; admin/member/viewer live-per-user **NOT VERIFIED individually** (stub-browser-tested only) |
| SEC-QA-09 | Responsive desktop/tablet/mobile | Desktop Chromium project + in-suite mobile layout/a11y test (INV-013) PASS; no dedicated tablet-viewport project exists | **PARTIAL — desktop+mobile PASS; tablet NOT VERIFIED** (no tablet project) |
| SEC-QA-10 | Fresh-environment bootstrap | Disposable E2E stack boots fresh DB + all 13 migrations | **DB-TESTED** via E2E runner (see SEC-QA-07) |

## MVP 2A — Service Registry and Monitoring Foundation (2026-12-15, `feat/mvp2-service-monitoring-core`)

Base: `main` @ `d02f21e` (PR #3 merged; tag `v0.3.0-mvp1-internal.1` at
`b16494b` preserved). Status key as above. G-13/G-14/G-15 independent
reviews and G-16 acceptance: **DEFERRED** (not claimed). Production
readiness is **not** claimed.

| ID | Criterion | Evidence | Result |
|---|---|---|---|
| M2A-QA-01 | Backend default suite | `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider` (Windows host) | **PASS — 341 passed, 72 skipped** (skips are the opt-in DB suites, run enabled in M2A-QA-03/04) |
| M2A-QA-02 | Ruff | `.venv\Scripts\python.exe -m ruff check apps/api tests` | **PASS — all checks passed** |
| M2A-QA-03 | PostgreSQL DB suites, no skips (RLS, inventory, tenant isolation, services) | Disposable `postgres:16-alpine` container (127.0.0.1:55445), roles provisioned, migrations 0001–0014 applied clean (ledger verified), `RUN_*_INTEGRATION=1`: `pytest tests/test_database_rls.py tests/test_inventory_database.py tests/test_tenant_isolation_database.py tests/test_services_database.py` | **PASS — 28 passed, 0 skipped** |
| M2A-QA-04 | Identity/session DB suite | Same disposable approach (suite starts its own containers); run escalated for Docker CLI access | **PASS — 44 passed** |
| M2A-QA-05 | Services DB adversarial coverage | `tests/test_services_database.py` in M2A-QA-03: lifecycle/RBAC, cross-tenant denial, foreign site/asset rejection, idempotent ingestion replay, out-of-order ordering, stale derivation, token binding/rotation/revocation, archived-service rejection, audit counts | **PASS (DB-TESTED)** |
| M2A-QA-06 | Frontend unit + TypeScript + ESLint + build | `npm run test:unit` **58 passed** (incl. `services.unit.spec.ts` and 10 new proxy allowlist cases); `npm run typecheck` clean; `npm run lint` clean; `npm run build` **PASS** (escalated; sandbox build fails with EPERM on the host lockfile outside the workspace — environment artefact, not a code failure) | **PASS** |
| M2A-QA-07 | Browser E2E incl. new `services.spec.ts` (E2E-SVC-001–006) | `scripts/e2e/run-e2e.ps1` disposable stack, final run 2026-12-15 | **PASS — 53 passed, 8 skipped (demo-stack-gated specs), 0 failed.** First run found two genuine defects (M2A-QA-09): services workspace access gate and a detail-panel locator; ingestion `duplicate` flag was also missing from the API response and was added. All fixed and re-verified in the final run |
| M2A-QA-08 | Fresh-environment bootstrap | Disposable DB container above applied all 14 migrations from empty; E2E stack boots a fresh DB likewise | **DB-TESTED PASS** |
| M2A-QA-09 | Defects found and fixed | (1) 0014 `SET LOCAL ROLE opspilot_migrator` has no CREATE on `public` in the control DB (0005 pattern does not set role) — fixed 0014 + lookup owner policies/grants in 0014/tenant 0002; clean re-apply passes. (2) First E2E run: services workspace gated on `inventory/access` (`inventory.*` only) so `services.read` denied every authorised user — fixed with a dedicated `GET /organisations/{id}/services/access` endpoint (+ proxy/unit tests). (3) Ingestion 202 response omitted `duplicate` — now explicit in `IngestionEventResponse`. Existing tenant DBs upgrade via provisioning (ledger-gated 0002) | **FIXED + DB/E2E-TESTED** |
| M2A-QA-10 | Live demo-stack role checks for services | Demo volumes/data not touched by this pass (per instructions); services exercised on the disposable E2E stack instead | **NOT VERIFIED on live demo stack** — run after merge decision if demo upgrade is wanted |

Honest limitations: no live demo verification of the new workspace,
no tablet-viewport project, no load/concurrency run beyond the existing
tenant-isolation DB suite, ingestion rate limiting limited to body-size
cap + token binding. CI on the PR is the mandatory gate before merge;
this branch must not be merged on local evidence alone.

## MVP 2B — Incident Management (2026-12-15)

Base: MVP 2A PR #4 head `a14552d`; branch `feat/mvp2b-incident-management`.
G-13/G-14/G-15 and G-16 remain **DEFERRED**; production readiness not claimed.

| ID | Criterion | Evidence | Result |
|---|---|---|---|
| M2B-QA-01 | Backend default suite | `.venv\Scripts\python.exe -m pytest -q` | **PASS — 354 passed, 76 skipped** (opt-in DB suites run in M2B-QA-03) |
| M2B-QA-02 | Ruff | `.venv\Scripts\python.exe -m ruff check apps/api` | **PASS — all checks passed** |
| M2B-QA-03 | Incident DB integration | Disposable `opspilot-mvp2b-db` (127.0.0.1:55446), `RUN_INCIDENTS_DATABASE_INTEGRATION=1`: `pytest tests/test_incidents_database.py -q` | **PASS — 4 passed** |
| M2B-QA-04 | Frontend unit + TypeScript + ESLint | `npm run test:unit` **72 passed**; `npm run typecheck` clean; `npm run lint` clean | **PASS** |
| M2B-QA-05 | Lifecycle / RBAC / cross-tenant adversarial | `apps/api/tests/test_incidents.py` + DB suite: invalid transitions rejected, viewer read-only, member write, admin manage-only severity/close, cross-tenant incident/service/event/assignee denied, one active incident per service with severity escalation-only, `ok` never auto-resolves, audit+activity in same transaction | **PASS (unit + DB-tested)** |
| M2B-QA-06 | Browser E2E incl. `incidents.spec.ts` (E2E-INC-001..005) | `scripts/e2e/run-e2e.ps1` disposable stack, final run 2026-12-15 | **PASS — 58 passed, 8 skipped (demo-stack-gated), 0 failed.** Defects found/fixed during verification: (1) seeded active incident correctly absorbs the INC-005 critical event (single-active-per-service design) — test now resolves the seeded incident via UI first, then proves auto-creation; (2) resolution-draft race: incidents workspace `loadDetail` reset the resolution draft, so a background reload after typing re-disabled Resolve — drafts now cleared only on successful submit (mirrors notes pattern), unit/typecheck re-verified; (3) two strict-mode locator fixes in specs |
| M2B-QA-07 | Live demo-stack role checks | Demo volumes not touched | **NOT VERIFIED on live demo stack** |

Honest limitations: no live demo verification, no load/concurrency run
beyond existing suites. CI on the dependent PR is the mandatory gate.

## MVP 2C QA rows

| ID | Check | Evidence |
| --- | --- | --- |
| M2C-QA-01 | Notification generation per trigger, dedupe on replay | `apps/api/tests/test_notifications.py`, `tests/test_mvp2c_database.py` |
| M2C-QA-02 | Preference suppression + defaults | `test_notifications.py`, `test_mvp2c_database.py` |
| M2C-QA-03 | Mark read / read-all, recipient scoping, cross-tenant denial | `test_notifications.py`, `test_mvp2c_database.py` |
| M2C-QA-04 | Report current-state vs period calculations, date boundaries | `apps/api/tests/test_reports.py`, `tests/test_mvp2c_database.py` |
| M2C-QA-05 | CSV export filtering + formula-injection sanitisation, viewer denial | `test_reports.py` |
| M2C-QA-06 | Email outbox skipped when SMTP unconfigured; not claimed delivered | `test_mvp2c_database.py` |
| M2C-QA-07 | Frontend notification centre + reports workspace unit tests | `apps/web/src/lib/mvp2c.unit.spec.ts` |

Independent reviews G-13/G-14/G-15 and G-16 acceptance remain deferred. Email delivery is unverified (no real provider).

## MVP 2D QA rows

| ID | Check | Evidence |
| --- | --- | --- |
| M2D-QA-01 | Integration CRUD/lifecycle, secret shown once, rotation revokes old secret | `apps/api/tests/test_integrations.py`, `tests/test_mvp2d_database.py` |
| M2D-QA-02 | Role permissions + cross-tenant denial (registry, rules, deliveries) | `test_integrations.py`, `test_mvp2d_database.py`, `apps/web/e2e/mvp2d.spec.ts` |
| M2D-QA-03 | Inbound auth/signature, oversized/non-JSON rejection, replay duplicate handling | `test_integrations.py`, `test_mvp2d_database.py` |
| M2D-QA-04 | Outbound signing, bounded retry, duplicate prevention, delivery history | `test_integrations.py`, `test_mvp2d_database.py` |
| M2D-QA-05 | SSRF/unsafe URL rejection (loopback/private/mixed DNS/http by default) | `test_integrations.py`, `test_mvp2d_database.py` |
| M2D-QA-06 | Automation trigger/condition/action, idempotent execution, loop prevention | `test_mvp2d_database.py` |
| M2D-QA-07 | Event mapping into monitoring/incident/notification via existing services | `test_mvp2d_database.py` |
| M2D-QA-08 | Frontend workspace + proxy allowlist (inbound ingestion never proxied) | `apps/web/src/lib/mvp2d.unit.spec.ts`, `route.unit.spec.ts`, `e2e/mvp2d.spec.ts` |

Database and browser suites run in CI on disposable PostgreSQL; locally unverified (no PostgreSQL/Docker in the dev environment). No third-party integration or production delivery is claimed.

## MVP 2 Integrated verification rows (2026-12-16)

Base: MVP 2D branch feat/mvp2d-integrations-automation, PR #7 stacked on PR #6 (2C) / #5 (2B) / #4 (2A). This was the pre-consolidation snapshot. MVP 2 was subsequently consolidated into `main` by PR #8 (merge `008a952`); final integrated CI evidence is recorded in the MVP 2 consolidation amendment and EVIDENCE-INDEX. G-13/G-14/G-15 independent reviews and G-16 formal acceptance remain DEFERRED. Production readiness is NOT claimed.

| ID | Scenario | Expected outcome | Evidence | Result |
|---|---|---|---|---|
| M2I-QA-01 | Service registration, monitoring source, event ingestion and derived health | Warning degrades health, critical escalates, ok restores healthy without resolving the incident | tests/test_mvp2_integrated_database.py::test_mvp2_full_operational_lifecycle; apps/web/e2e/mvp2-integrated.spec.ts (E2E-2I-001) | Pass (CI run 49728016295, Backend checks disposable-PostgreSQL no-skip gate + Browser E2E). Locally 2 skipped (no PostgreSQL) - not counted as passed |
| M2I-QA-02 | Monitoring idempotency, single active incident, severity escalation-only | Replay is a duplicate with no new incident/severity change; new critical event associates with the same incident and escalates severity | test_mvp2_full_operational_lifecycle | Pass (CI run 49728016295, Backend checks). Locally skipped (no PostgreSQL) - not counted as passed |
| M2I-QA-03 | Incident lifecycle acknowledge/investigate/assign/resolve/close, invalid transition and viewer/foreign-assignee denial | Valid transitions succeed in order; viewer write and cross-organisation assignee rejected; acknowledge after resolve rejected as conflict | test_mvp2_full_operational_lifecycle; E2E-2I-001 browser lifecycle | Pass (CI run 49728016295, Backend checks). Locally skipped (no PostgreSQL) - not counted as passed |
| M2I-QA-04 | Notifications generation, recipient scoping, mark-read scoping, preference suppression | Owner audience and assignee notified; cross-recipient mark-read is invisible (404-class); disabled incidents preference suppresses owner notification on resolve while assignee still receives it | test_mvp2_full_operational_lifecycle; E2E-2I-001 notifications page | Pass (CI run 49728016295, Backend checks). Locally skipped (no PostgreSQL) - not counted as passed |
| M2I-QA-05 | Reporting period boundaries and export | Created/resolved counted in [from,to) window; empty prior window counts zero; export returns the incident reference | test_mvp2_full_operational_lifecycle; E2E-2I-001 reports page | Pass (CI run 49728016295, Backend checks). Locally skipped (no PostgreSQL) - not counted as passed |
| M2I-QA-06 | Inbound integration authentication, signed mapping into monitoring/incident, replay idempotency | Bad signature rejected; valid signed monitoring.event processed via existing services (monitoring + automation incidents); replay returns duplicate and creates no new incident/execution | tests/test_mvp2_integrated_database.py::test_mvp2_integration_automation_outbound_lifecycle; E2E-2I-001 signed inbound POST + replay | Pass (CI run 49728016295, Backend checks). Locally skipped (no PostgreSQL) - not counted as passed |
| M2I-QA-07 | Automation permitted actions only, idempotent execution | Critical rule executes exactly once (create_incident); replay and retries create no duplicate incidents or executions | test_mvp2_integration_automation_outbound_lifecycle | Pass (CI run 49728016295, Backend checks). Locally skipped (no PostgreSQL) - not counted as passed |
| M2I-QA-08 | Outbound delivery signing, failure, manual retry, duplicate prevention; SSRF rejection | 500 marks deliveries failed with signed requests; retry then succeeds; delivered rows never resent; private-network destination URL rejected at configuration | test_mvp2_integration_automation_outbound_lifecycle | Pass (CI run 49728016295, Backend checks). Locally skipped (no PostgreSQL) - not counted as passed |
| M2I-QA-09 | Disabled integration failure isolation; secret non-exposure; cross-tenant denial | Disabled inbound token rejected while direct monitoring ingestion and ordinary incident listing keep working; secret absent from record/config serialisation; viewer writes and outsider reads denied | test_mvp2_integration_automation_outbound_lifecycle | Pass (CI run 49728016295, Backend checks). Locally skipped (no PostgreSQL) - not counted as passed |
| M2I-QA-10 | Audit trail across increments | incident.* audit actions recorded for acknowledge/investigate/assign/resolve/close and integration.* management actions | test_mvp2_full_operational_lifecycle; test_mvp2_integration_automation_outbound_lifecycle; E2E-2I-001 audit count check | Pass (CI run 49728016295, Backend checks). Locally skipped (no PostgreSQL) - not counted as passed |
| M2I-QA-11 | Fresh provisioning / migration fan-out 0014-0017, tenant schemas 0002-0005, forced RLS | Existing migration + provisioning CI steps and tenant-isolation suites pass unchanged | CI Backend checks job (provision roles, apply migrations, verify ledger, DB suites) | Pass (CI run 49728016295, Backend checks job) |

Operational limitation (explicit): outbound delivery is processed through the
process-due API, not a continuously running background worker. A scheduled
worker that periodically claims due deliveries, honours bounded backoff and
records outcomes is required in MVP 3 or MVP 4 before unattended production
delivery can be claimed. No queue infrastructure was added in this increment.

Defect found and fixed during integrated verification (2026-12-16): the
incidents access payload filtered permissions to the incidents. prefix, so
members.read was never surfaced and the incident assignee picker never
loaded members for owner/admin users. get_incidents_access now includes
members.read when the role grants it (tenant_store extra_permissions);
E2E-2I-001 exercises the picker in the browser journey and the integrated
DB suite asserts owner vs viewer access metadata.
