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
| Real open-source target exercise | `apps/web/e2e/real-keycloak-acceptance.spec.ts` | 1 passed against real Keycloak 26.3.2; current OpsPilot code ran on disposable E2E tenant; controlled synthetic critical event, incident lifecycle and recovery verified. See [exercise report](REAL-OPEN-SOURCE-SYSTEM-TEST-KEYCLOAK.md). |
| Manual full-product acceptance | [MVP 1–3 manual guide](MVP3-MANUAL-ACCEPTANCE-TEST-GUIDE.md) | Prepared for user execution; not yet manually executed. |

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

## Phase 1 MVP completion (feat/p1-mvp-completion, 2026-12-14)

- [QA acceptance matrix](QA-ACCEPTANCE-MATRIX.md) — per-criterion PASS /
  CODE+TESTS / NOT VERIFIED for search (F-02), transfer-panel layout
  (F-03) and pagination totals (F-04).
- Executed: backend suite 281 passed, Ruff clean, frontend unit 46
  passed, typecheck/lint clean. Not executed: disposable-PostgreSQL
  suites, browser E2E, live demo role/health checks, clean-environment
  bootstrap — recorded honestly in the matrix, not claimed as passed.

## SEC-001 tenant isolation (feat/sec001-tenant-isolation, 2026-12-15)

- Adversarial DB suite `tests/test_tenant_isolation_database.py`: 13 passed
  on disposable PostgreSQL (AT-03..AT-11 analogues, migration, concurrency,
  pool exhaustion). Broker unit tests in backend suite (295 passed).
- Existing DB suites: RLS+inventory 12 passed; identity 43 passed with one
  role-set and one membership assertion updated for the new control roles
  (44 passed on rerun).
- Stub browser E2E (`scripts/e2e/run-e2e.ps1`): 47 passed, 8 skipped by
  design (demo-stack-gated specs), 0 failed — after fixing one genuine
  mobile colour-contrast defect (INV-013) found by the run.
- Runbook: [Tenant isolation runbook](../operations/TENANT-ISOLATION-RUNBOOK.md).
- G-13/G-14/G-15 independent review and G-16 acceptance remain deferred.

## MVP 2A — Service Registry and Monitoring Foundation (2026-12-15)

- Design/contract: [Service Registry and Monitoring Foundation](../product/SERVICE-REGISTRY-MONITORING.md);
  routes/permissions in [Route-to-permission register](ROUTE-PERMISSION-REGISTER.md) (MVP 2A section).
- Schema: migration `0014_service_monitoring.sql` (shared/control DB) and
  `tenant_schema_0002_services.sql` (per-tenant DBs, applied idempotently
  by provisioning); `migrate_tenant_data` extended to the four new tables.
- Tests: `apps/api/tests/test_services.py` (API contracts),
  `tests/test_services_database.py` (disposable-PostgreSQL adversarial),
  `apps/web/e2e/services.spec.ts` (`E2E-SVC-001`–`006`),
  `apps/web/src/lib/services.unit.spec.ts`. Exact local counts and the
  0014 migration defect/fix are recorded in
  [QA acceptance matrix](QA-ACCEPTANCE-MATRIX.md) section `M2A-QA-*`.
- Preserved from `docs/production-readiness-sec001`: the SEC-001 PoC
  (`scripts/security/sec001_poc.py`, output under `evidence/sec001/`) —
  the only files unique to that branch; the branch itself is retained.
- Status: IMPLEMENTED / merged into `main` by PR #8; integrated CI verified in run `49738163338`. G-13/G-14/G-15 and
  G-16 remain deferred; not production-approved.

## MVP 2B — Incident Management (2026-12-15)

- Schema: migration `0015_incident_management.sql` and per-tenant
  `tenant_schema_0003_incidents.sql`; provisioning/migration extended.
- Tests: `apps/api/tests/test_incidents.py`, `tests/test_incidents_database.py`
  (4 passed on disposable PostgreSQL), `apps/web/e2e/incidents.spec.ts`,
  `apps/web/src/lib/incidents.unit.spec.ts`. Counts in QA matrix `M2B-QA-*`.
- Status: IMPLEMENTED / merged into `main` by PR #8; integrated CI verified in run `49738163338`. G-13/G-14/G-15/G-16 remain deferred; not production-approved.

## MVP 2C evidence

| Artefact | Location |
| --- | --- |
| Product design | `docs/product/NOTIFICATIONS-REPORTING.md` |
| Migrations | `infra/db/migrations/0016_notifications_reporting.sql`, `infra/db/tenant/tenant_schema_0004_notifications.sql` |
| Backend tests | `apps/api/tests/test_notifications.py`, `apps/api/tests/test_reports.py` |
| Database tests | `tests/test_mvp2c_database.py` (opt-in `RUN_MVP2C_DATABASE_INTEGRATION=1`) |
| Frontend tests | `apps/web/src/lib/mvp2c.unit.spec.ts` |

## MVP 2D evidence

| Artefact | Location |
| --- | --- |
| Product design | `docs/product/INTEGRATIONS-AUTOMATION.md` |
| Migrations | `infra/db/migrations/0017_integrations_automation.sql`, `infra/db/tenant/tenant_schema_0005_integrations.sql` |
| Backend tests | `apps/api/tests/test_integrations.py` |
| Database tests | `tests/test_mvp2d_database.py` (opt-in `RUN_MVP2D_DATABASE_INTEGRATION=1`; CI gate) |
| Frontend tests | `apps/web/src/lib/mvp2d.unit.spec.ts`, proxy `route.unit.spec.ts` MVP 2D block |
| Browser E2E | `apps/web/e2e/mvp2d.spec.ts` (CI) |
| Local verification (2026-12-15) | Backend pytest 384 passed (apps/api/tests + project contracts, incl. authz updates), ruff clean; frontend typecheck + lint clean, frontend unit 84 passed. PostgreSQL/Docker unavailable locally, so DB/E2E evidence is CI-only and must not be reported as locally verified. |

## MVP 2 Integrated verification evidence (2026-12-16)

| Artefact | Location |
| --- | --- |
| Integrated database tests (2) | tests/test_mvp2_integrated_database.py (opt-in RUN_MVP2_INTEGRATED_DATABASE_INTEGRATION=1; CI gate in Backend checks) |
| Browser journey E2E (E2E-2I-001) | apps/web/e2e/mvp2-integrated.spec.ts (CI Browser E2E) |
| QA rows | docs/quality/QA-ACCEPTANCE-MATRIX.md section MVP 2 Integrated verification (M2I-QA-01..11) |
| Local verification (2026-12-16) | ruff clean on new suite; pytest collect: 2 skipped locally (no disposable PostgreSQL in dev environment - not passed); frontend typecheck clean, eslint clean. DB/E2E execution evidence is CI-only (run 49728016295). Local integrated DB tests: 2 skipped (no PostgreSQL) - not passed. |
| CI | PR #7 Backend checks (DB suites incl. integrated, no skips allowed) and Browser E2E checks; CI run 49728016295 at HEAD 485b5e3: Backend checks pass (1m8s, disposable-PostgreSQL suites incl. integrated tests, no skips), Browser E2E checks pass (4m59s, incl. E2E-2I-001), Frontend checks pass (41s), Nginx E2E checks pass (1m36s). |

G-13/G-14/G-15 and G-16 remain deferred. This section does not claim
production readiness or production email/outbound delivery verification.
Outbound processing remains API-driven via process-due (worker required in
MVP 3 or MVP 4); see INTEGRATIONS-AUTOMATION.md limitations.

## MVP 2 final consolidation into main (2026-12-16)

- **Integration point:** `main` at `008a952` — merge of PR #8, consolidating
  the complete MVP 2A–2D implementation.
- **Final CI:** run `49738163338` on the exact integrated head `e7d89a8`;
  Backend, Frontend, Browser E2E and Nginx E2E all passed. Browser E2E
  completed 4m12s; disposable PostgreSQL suites ran without skips.
- **Product scope:** service registry/monitoring, incident management,
  notifications/reporting, inbound/outbound webhook integrations and
  bounded automation. See the four `docs/product/` design records and
  QA matrix sections `M2A-QA-*`, `M2B-QA-*`, `M2C-QA-*`, `M2D-QA-*` and
  `M2I-QA-*`.
- **Known limitations:** outbound delivery is persisted but API-triggered
  via `process-due`; a continuously running worker remains MVP 3/4 work.
  Production email delivery is not verified. G-13/G-14/G-15 reviews and
  G-16 acceptance remain deferred; production readiness is not claimed.
- **Repository cleanup:** merged MVP 2 feature branches were removed after
  verifying their commits/merge parents are present in `main`. The
  `docs/production-readiness-sec001` branch and
  `v0.3.0-mvp1-internal.1` tag remain preserved.

## MVP 3 integrated operational acceptance — 17 December 2026

- **Milestone tag:** `v0.4.0-mvp3-internal.1` at `70cc5a9` on `feat/mvp3.5-customer-onboarding-readiness`; PR #13 remains open and unmerged.
- [MVP 3 operational acceptance report](MVP3-OPERATIONAL-ACCEPTANCE.md): local browser, PostgreSQL, tenant-isolation, worker/email, migration, frontend and backup/restore evidence; explicit live-provider and production-release blockers.
- [Full manual acceptance guide](MVP3-MANUAL-ACCEPTANCE-TEST-GUIDE.md): first end-to-end user pass across MVP 1–3; prepared, not yet executed by the user.
- [Real Keycloak target-system exercise](REAL-OPEN-SOURCE-SYSTEM-TEST-KEYCLOAK.md): 1 passed; real Keycloak discovery, authenticated monitoring events, duplicate replay, invalid-token rejection, incident lifecycle and recovery on disposable E2E tenant.
- [Transactional email provider setup](../operations/EMAIL-PROVIDER-SETUP.md): Brevo/Resend configuration, sender-domain prerequisites, quota notes and safe live-delivery procedure.
