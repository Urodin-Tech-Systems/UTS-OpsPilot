# OpsPilot evidence index

This index points to the current acceptance record and the older evidence that explains how the product was built. Older milestone results are historical; do not use their test counts as current totals.

## Current baseline

MVP 1–3 are merged into `main` at `b64bdf7` (PR #13). The final CI run [#50511006992](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/50511006992) passed all four jobs: backend, frontend, browser E2E and Nginx E2E.

The [MVP 3 final acceptance report](MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md) is the authority for the latest recorded automated and integrated acceptance results.

## Current test evidence

| Layer | Recorded result | Notes |
|---|---:|---|
| Backend unit/API | 439 passed | Ruff clean |
| PostgreSQL integration | 132 passed | Disposable databases |
| Frontend unit | 97 passed | TypeScript and ESLint clean |
| Browser E2E | 84 passed, 9 skipped | Playwright |
| Production build | Passed | Next.js |
| Real Keycloak login | 1 passed | Local demo Keycloak |
| Real Keycloak service workflow | 1 passed | Isolated OpsPilot test database; controlled synthetic events |
| Live SMTP adapter delivery | Passed | Provider accepted the message; inbox receipt confirmed |
| GitHub Actions | 4/4 jobs passed | Final run linked above |
| Backup/restore | Passed | Disposable restore drill, not production recovery |

See the report for exact environment, test scope and caveats.

## Architecture and security

- [Current architecture overview](../architecture/README.md)
- [ADR-010 tenant database isolation](../architecture/ADR-010-tenant-database-isolation.md)
- [Security model and limitations](../security/README.md)
- [Route-to-permission register](ROUTE-PERMISSION-REGISTER.md)
- [SEC-001 residual risk](../security/SEC-001-tenant-guc-residual-risk.md)

## Product and operations

- [Product scope and MVP 4 direction](../product/MVP-SCOPE.md)
- [Service registry and monitoring intake](../product/SERVICE-REGISTRY-MONITORING.md)
- [Customer onboarding readiness](../product/CUSTOMER-ONBOARDING-READINESS.md)
- [Worker runbook](../operations/RUNBOOK-004-background-worker.md)
- [Email provider setup](../operations/EMAIL-PROVIDER-SETUP.md)
- [Operational readiness](../operations/OPERATIONAL-READINESS.md)

## Historical material

The following documents remain useful as records of earlier work, review preparation or decisions. They are not current release verdicts:

- Release 0.2A gate reconciliation and architecture closure.
- Phase 1 readiness and Release 0.2 implementation plans.
- Sprint 3 plan and early QA matrices.
- G-13/G-14/G-15 review packages.
- Earlier P0 and S3.4 manual acceptance guides and screenshots.

Independent security, database and backend/API reviews are not signed off in this repository. No production deployment or customer acceptance is claimed.
