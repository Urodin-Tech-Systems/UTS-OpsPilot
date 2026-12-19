# Quality and acceptance evidence

This section separates current test evidence from historical plans and review packages.

## Current acceptance record

The [MVP 3 final acceptance report](MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md) is the current summary for the code merged to `main` on 19 December 2026. It records backend, PostgreSQL, frontend, browser, build, Keycloak and live SMTP checks, together with their limits.

The recorded automated results include 439 backend tests, 132 PostgreSQL integration tests, 97 frontend unit tests and 84 browser E2E tests passed with 9 skipped. The final GitHub Actions run passed all four jobs. Refer to the report for exact environments and evidence boundaries.

## Useful documents

- [MVP 3 acceptance report](MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md) — current milestone result.
- [Evidence index](EVIDENCE-INDEX.md) — evidence catalogue; older entries are historical.
- [Route and permission register](ROUTE-PERMISSION-REGISTER.md) — API route/permission reference; verify against code when changing routes.
- [QA-001 test strategy](QA-001-test-strategy.md) — test policy and requirements history.
- [Browser E2E plan](BROWSER-E2E-PLAN.md) — browser test approach.
- [Manual acceptance guide](MVP3-MANUAL-ACCEPTANCE-TEST-GUIDE.md) — operator walkthrough, not a substitute for automated results.
- [Real Keycloak exercise](REAL-OPEN-SOURCE-SYSTEM-TEST-KEYCLOAK.md) — target-system test evidence.

## Historical review packages

The G-13 security, G-14 database and G-15 backend/API packages were prepared as independent-review inputs. They are not signed approvals. G-16 formal acceptance has not been recorded. Old release 0.2A reconciliation documents remain historical and should not be used as the current product status.

## Evidence rules

Every result must name its scope, command or workflow, commit, environment and date. Do not turn an unrun test into a pass. Do not copy historical counts into current status summaries. Keep credentials, personal information and customer data out of test evidence.
