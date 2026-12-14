# OpsPilot evidence index

One page that links the implementation notes, test evidence, security and
architecture records, screenshots and demo instructions for the current MVP.
Statuses use the vocabulary in [docs/README.md](../README.md): `IMPLEMENTED`
means code exists, `VERIFIED` means a stated check passed for a stated
commit/environment, and neither means independently approved or
production-ready. Release 0.2A remains **NOT READY**; independent Security,
Database, Backend/API and QA reviews are still open.

## Milestones

| Milestone | What shipped | Implementation record | Status |
|---|---|---|---|
| P0.1 — demo foundation | Reproducible `opspilot-demo` Compose profile (PostgreSQL, Keycloak realm, API, web, Nginx TLS), synthetic seed | [Demo environment](../demo/DEMO-ENVIRONMENT.md); commit `0c1a662` | IMPLEMENTED, locally verified (live demo E2E) |
| P0.3 — member administration | Organisation/membership API + UI: invite (unlinked `invited` membership, no email), role change, suspend/reactivate, remove-as-status; last-owner and self-modification guards | [Route register](ROUTE-PERMISSION-REGISTER.md); commit `684d829` | IMPLEMENTED, locally verified |
| P0.4 — asset transfers | Custodian foreign key (migration `0011`), initiate/complete/cancel lifecycle with destination re-validation and atomic audit | [Route register](ROUTE-PERMISSION-REGISTER.md); commit `6608be7` | IMPLEMENTED, locally verified |
| P0.5 — audit viewer | Organisation-scoped audit events/summary/CSV export behind `audit.read`; formula-injection guard; sensitive-key stripping | [Route register](ROUTE-PERMISSION-REGISTER.md); commit `fbcd144` | IMPLEMENTED, locally verified |
| P0.6 — documentation & guided demo | This package: walkthrough, live-stack screenshots, evidence index, README refresh | [Guided demo](../demo/GUIDED-DEMO.md); this index | Documentation; validated against the live stack |

## Test evidence

| Layer | Where | Latest recorded result |
|---|---|---|
| Backend unit/contract (`pytest`, Ruff) | `apps/api/tests/`, `tests/` | P0.5: 258 passed, Ruff clean (see README evidence tables for per-milestone detail) |
| PostgreSQL integration (opt-in disposable suites) | `tests/test_*_database.py` | Identity/RLS/inventory suites recorded in [Local setup](../setup/README.md) and README |
| Frontend typecheck/lint/unit | `apps/web` (`npm run typecheck|lint|test:unit`) | P0.5: clean; 45 unit tests |
| Browser E2E against OIDC stub | `apps/web/e2e/{auth,tenant-security,inventory,nginx-proxy}.spec.ts`, `scripts/e2e/run-e2e.ps1` | 43 passed in CI run `47622254409` (historical, stub stack) |
| Live demo-stack Playwright (opt-in) | `apps/web/e2e/{demo,members,transfers,audit}.spec.ts` | Sequential runs: demo, members, transfers, audit specs pass against `https://localhost:8443` (see README P0.3–P0.5 tables) |

Run the demo specs one file at a time: they share the persistent demo
database, and parallel runs race on role/transfer state.

## Architecture and security records

- [Modular monolith ADR](../architecture/ADR-001-modular-monolith.md),
  [verified tenant context & RBAC ADR](../architecture/ADR-002-verified-tenant-context-and-rbac.md),
  [PostgreSQL & migrations ADR](../architecture/ADR-003-postgresql-and-migrations.md),
  [identity/session ADR](../architecture/ADR-005-identity-provider-and-session-boundary.md),
  [Nginx proxy ADR](../architecture/ADR-007-nginx-reverse-proxy.md)
- [Foundation architecture](../architecture/foundation-architecture.md) and
  [identity & access architecture](../architecture/identity-access-architecture.md)
- [Route-to-permission register](ROUTE-PERMISSION-REGISTER.md) — every API and
  web route, required permission, tenant boundary and covering test
- [Security review package](../security/SECURITY-REVIEW-PACKAGE-R0.2A.md) and
  [SEC-001 tenant-GUC residual risk](../security/SEC-001-tenant-guc-residual-risk.md)
  (accepted for non-production only)
- [Release 0.2A gate reconciliation](RELEASE-0.2A-GATE-RECONCILIATION.md) —
  current gate status; the release is **NOT READY**
- [QA-001 test strategy](QA-001-test-strategy.md) and
  [browser E2E plan](BROWSER-E2E-PLAN.md)
- [Operational readiness](../operations/OPERATIONAL-READINESS.md) and
  [CI operations](../operations/CI.md)

## Screenshots (genuine captures, synthetic data)

- Guided-demo captures from the live demo stack:
  [inventory sites](../quality/evidence/p0.6/inventory-sites.png),
  [inventory assets](../quality/evidence/p0.6/inventory-assets.png),
  [asset transfers](../quality/evidence/p0.6/asset-transfers.png),
  [members workspace](../quality/evidence/p0.6/members-workspace.png),
  [audit dashboard](../quality/evidence/p0.6/audit-dashboard.png),
  [audit filtered](../quality/evidence/p0.6/audit-filtered.png)
- Phase 1 readiness live probes (2026-12-14, Playwright vs demo stack
  through Nginx; see [Phase 1 MVP readiness](../release/PHASE-1-MVP-READINESS.md)):
  [inventory sites live](../quality/evidence/p0.6/phase1-inventory-live.png),
  [site created live](../quality/evidence/p0.6/phase1-site-created-live.png),
  [custodian label live](../quality/evidence/p0.6/phase1-custodian-label-live.png)
- Earlier stub-stack captures (including mobile and denied states) under
  [`evidence/s3.4/`](evidence/s3.4/); referenced from the README.

## Demo and setup

- [Guided demo walkthrough](../demo/GUIDED-DEMO.md) — the 15-minute end-to-end story
- [Demo environment](../demo/DEMO-ENVIRONMENT.md) — stack topology, accounts, commands, limitations
- [Local setup](../setup/README.md) — host development path, environment variables, migrations
- [Database setup and roles](../../infra/db/README.md) — roles, RLS contract, migration runner
- [Command catalogue](../setup/COMMAND-CATALOGUE.md) — stable command IDs and verification status

## Implemented vs planned vs deferred

| Category | Items |
|---|---|
| Implemented & locally tested | OIDC session boundary, tenant-derived RBAC, inventory sites/assets, member administration, asset transfer accountability, audit viewer/dashboard/CSV export, reproducible demo stack |
| Implemented, review open | Release 0.2A identity/session + Inventory Core on the release branch (independent reviews outstanding) |
| Planned (design only) | Platform Control Plane (ADR-006), customer-hosted packaging, geographic resilience |
| Deferred (P1+) | Infrastructure monitoring/alerting, incident workflows, provider integrations, AI-assisted operations, production IdP/hosting selection |

## SEC-001 production hardening (2026-12-14)

- [SEC-001 production remediation](../security/SEC-001-PRODUCTION-REMEDIATION.md) - options A-D comparison, threat model, recommendation (Option D hybrid, ADR-010 Proposed)
- [Adversarial test plan](SEC-001-ADVERSARIAL-TEST-PLAN.md) and [PoC output](evidence/sec001/sec001-poc-output.txt) - 9/9 PASS, disposable PostgreSQL, synthetic data, 2026-12-14
- [Migration plan](../architecture/TENANT-ISOLATION-MIGRATION-PLAN.md); review packages G-13/G-14/G-15 and [G-16 matrix](QA-ACCEPTANCE-MATRIX.md) - prepared, independent reviews outstanding (not self-certified)
