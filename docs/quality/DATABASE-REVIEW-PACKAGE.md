# G-14 Independent database review package

> **Independent review input, not an approval.** This package records evidence prepared for review. No signed independent database approval is implied.

- **Date prepared:** 2026-12-14; **updated:** 2026-12-15 on consolidation into PR #3 · **Gate:** G-14 APPROVED TO PROCEED (MD, 2026-12-14)
- **Status:** PACKAGE PREPARED — independent review NOT performed. Deferred until the product is sufficiently advanced. Item stays open until genuinely completed and findings resolved or formally accepted.
- **Source baseline:** SEC-001 implementation commit `b16494b` (annotated milestone tag `v0.3.0-mvp1-internal.1`), consolidated to `main` via PR #3. ADR-010 is implemented (Option D), not merely proposed.

## Scope

PostgreSQL roles/privileges, RLS policies and tenant isolation, SECURITY DEFINER functions and ownership/search_path, migrations 0001–0013 schema integrity (0013 adds the `control.tenants` registry and `control.membership_index` projection), per-tenant provisioning by `tenant_provisioning.py` (per-tenant database, LOGIN role with CONNECT only on its own database, tenant schema via `infra/db/tenant/tenant_schema.sql`, idempotent retries, activation only after broker/schema verification), transaction/pool behaviour (per-tenant pools in `TenantDatabaseResolver`, identity re-verified with `current_database()`/`session_user`, pools recycled and invalidated on rotation/suspension), audit immutability/access, backup/recovery implications, data integrity/concurrency, and the implemented SEC-001 Option D remediation (ADR-010, migration plan, adversarial test plan). Shared-to-per-tenant data copy with row-count reconciliation is in `scripts/security/migrate_tenant_data.py`.

## Evidence supplied

Migrations `infra/db/migrations/0001–0013`; provisioning/role SQL (`infra/db/provision/10_provision_roles.sql`, including the control-plane LOGIN credential gated at >=16 chars); `infra/db/tenant/tenant_schema.sql`; infra/db/README.md; tests/test_database_rls.py, test_identity_database.py, test_inventory_database.py (mandatory CI database-integration steps) and tests/test_tenant_isolation_database.py (SEC-001 adversarial AT-01..12 plus concurrency/pool-exhaustion, 13 passed locally against disposable PostgreSQL and now mandatory in CI); SEC-001 PoC 9/9 (isolated, evidences the shared-GUC baseline flaw); restore-drill runbook and CI backup/restore verification; `docs/operations/TENANT-ISOLATION-RUNBOOK.md`. Known limitations: within a tenant database the runtime role can still set its own GUCs, so RLS/GUC there is defence in depth only — the isolation boundary is the separate database, the per-tenant credential, and server-side control-plane routing; a compromised application process or DBA/superuser remains outside containment claims (see runbook threat honesty).

## Reviewer, findings, closure

Independent database reviewer (PostgreSQL security/RLS/failover competence, not the implementer). Findings in G-13 format. Closure: written verdict + retest. The Stage-7 re-review of the implemented (not paper) SEC-001 design remains the outstanding action for this gate.
