# G-16 QA acceptance matrix

- **Date prepared:** 2026-12-14 · **Gate:** G-16 APPROVED TO PROCEED (MD, 2026-12-14)
- **Status:** STRUCTURED PROGRAMME PREPARED — independent QA acceptance NOT performed. Automated results, internal manual testing and independent QA are recorded separately and never conflated.

| # | Area / case | Expected result | Status | Evidence | Outstanding defect |
|---|---|---|---|---|---|
| QA-01 | Phase 1 functional (inventory, members, transfers, audit/CSV) | Workflows pass end-to-end via Nginx | AUTOMATED PASS (CI 49305930045, PR #2 HEAD 04c441b) + internal manual live probes 2026-12-14 | CI run; PHASE-1-MVP-READINESS.md | Independent QA acceptance pending |
| QA-02 | Tenant A vs B isolation (API) | Cross-tenant access denied | AUTOMATED PASS (DB suites in CI) | CI; RLS suites | SEC-001 arbitrary-SQL caveat (AT-02) |
| QA-03 | Owner/admin/member/viewer permissions | Least-privilege enforcement, 403s | AUTOMATED PASS; internal manual partial | Route register; denied-state screenshots | Independent negative-authorisation pass pending |
| QA-04 | Auth, logout, account switching | Works via Keycloak RP-initiated logout | PASS (MD manual verification + E2E) | Migration 0012; auth.spec | None known |
| QA-05 | Session renewal/revocation | Expired/revoked sessions denied | AUTOMATED PASS (prior + CI) | Browser E2E | Independent retest pending |
| QA-06 | Asset accountability/transfers | Atomic lifecycle + audit | AUTOMATED PASS (39 targeted) | Transfers suites | None known |
| QA-07 | Audit records + CSV export | Complete, tamper-evident export, injection-guarded | AUTOMATED PASS | Audit suites | Independent CSV inspection pending |
| QA-08 | Negative authorisation scenarios | All denied, no data leak | PARTIAL (suites exist) | — | Full independent matrix pending |
| QA-09 | Browser + API behaviour | Consistent via Nginx origin | AUTOMATED PASS (Browser/Nginx E2E in CI) | CI jobs | — |
| QA-10 | Error states/usability | Clear empty/error/denied states | INTERNAL MANUAL PASS (UX assessment) | INVENTORY-UX-ASSESSMENT.md | F-02…F-04 refinements deferred |
| QA-11 | Concurrency/data integrity | No lost updates/duplicates under contention | PARTIAL — DB suites only | — | Dedicated concurrency programme NOT VERIFIED |
| QA-12 | SEC-001 adversarial (AT-01…AT-12) | Target design denies cross-tenant at DB boundary | POC PASS 9/9 isolated (design); app-level AT-09/AT-10 NOT VERIFIED | evidence/sec001/ | Implementation pending (ADR-010) |

## Closure

Independent QA sign-off per row (or MD-recorded acceptance of residual), with defect retest. Until then G-16 stays OPEN.
