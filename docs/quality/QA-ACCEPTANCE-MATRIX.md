# QA acceptance matrix — Phase 1 MVP completion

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
