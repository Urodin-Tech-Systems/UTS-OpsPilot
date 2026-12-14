# Tenant isolation migration plan (SEC-001, recommended Option D)

- **Date:** 2026-12-14
- **Status:** PLAN ONLY — nothing implemented; no migration 0001-0012 change. Current shared design remains non-production.
- **Design:** [SEC-001 production remediation](../security/SEC-001-PRODUCTION-REMEDIATION.md), [ADR-010](ADR-010-tenant-database-isolation.md).

## Principles

Preserve data, audit integrity, authentication boundaries; never weaken RLS or broaden grants; every stage independently testable and reversible until cutover; synthetic data until production gates close.

## Stages

| Stage | Work | Exit evidence |
|---|---|---|
| 0. Freeze | Keep shared design demo-only; record SEC-001 as production blocker | MD acceptance of ADR-010 (or amendment) |
| 1. Provisioning | Control-plane tenant registry; automated per-tenant DB + LOGIN role creation, credential rotation, NOLOGIN suspension; secrets via env/secret store (never repo) | Provision/suspend/rotate runbook exercised on disposable PG |
| 2. Multi-DB migrations | Extend forward-only runner to fan out tenant schema to each tenant DB; control-plane schema stays shared; per-DB version table | Fresh tenant DB passes existing DB suites |
| 3. Routing | FastAPI resolves tenant DB credential from verified session via control plane; per-tenant bounded pools / PgBouncer; remove GUC-as-authority | Adversarial test plan AT-01 to AT-12 pass against staging build |
| 4. Data migration | Copy tenant rows per tenant with row-count and audit checksums; dual-run read validation; cutover per tenant | Reconciliation report per tenant; rollback rehearsed |
| 5. Credential hardening | Short-lived/scoped DB credentials where feasible, least-privilege grants, rotation runbook | G-14 database review retest |
| 6. Ops | Per-tenant backup/restore/PITR runbooks, restore drill, suspension/reactivation | Drill evidence |
| 7. Reviews | G-13/G-14/G-15 independent retest of implemented design before production tenants | Independent findings closed or formally accepted |

## Deferred (advanced-stage decisions)

Hosting/provider/region, PgBouncer vs direct pools at 1,000 tenants, PITR/RPO values, cross-tenant analytics store, Platform Control Plane operator model (G-18 minimum before production onboarding).

## Risks

Pool exhaustion at many tenants (PgBouncer + caps); migration fan-out drift (version table + failure isolation); credential store criticality (least privilege + rotation + audit).
