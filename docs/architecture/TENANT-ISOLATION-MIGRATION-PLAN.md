# Tenant isolation migration plan (SEC-001, recommended Option D)

> **Historical implementation plan.** The SEC-001 migration described here has since been implemented and merged. Use [ADR-010](ADR-010-tenant-database-isolation.md), the [tenant isolation runbook](../operations/TENANT-ISOLATION-RUNBOOK.md) and the [security overview](../security/README.md) for the current position.

- **Date:** 2026-12-14
- **Status:** IMPLEMENTED (stages 1–4, internally verified 2026-12-15 on
  `feat/sec001-tenant-isolation`); stages 5–7 partially/not done (see
  implementation note below). Shared design remains demo/development only;
  production configuration rejects shared mode.

## Implementation note (2026-12-15)

Stage 1: migration 0013 (`control.tenants`, `control.membership_index`),
`opspilot_control`/`opspilot_control_login` roles, idempotent provisioning
library + CLIs (`scripts/security/provision_tenant.py`: provision / suspend /
activate / rotate / verify). Stage 2: per-tenant schema template
`infra/db/tenant/tenant_schema.sql` (ledger `tenant_schema_0001`, applied
only when absent). Stage 3: `tenant_routing.TenantDatabaseResolver` broker
(per-tenant bounded pools, identity verification, fail-closed); all stores
(inventory, members, transfers, audit, tenant discovery) route through it in
`per_tenant_database` mode; readiness checks the control DB. Stage 4:
`scripts/security/migrate_tenant_data.py` — per-tenant copy with orphan
checks and row-count reconciliation, retry-safe, source untouched; rollback
is "stay in provisioning, drop/reprovision tenant DB". Stage 5: rotation
implemented (runbook); short-lived credentials deferred. Stage 6: suspend/
reactivate implemented; per-tenant backup/PITR deferred. Stage 7: DEFERRED
by instruction — G-13/G-14/G-15 independent reviews and G-16 acceptance are
not claimed. Operator procedure: [Tenant isolation runbook](../operations/TENANT-ISOLATION-RUNBOOK.md).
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
