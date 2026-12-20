# PostgreSQL roles, tenant databases and migrations

**Current baseline:** MVP 3, merged to `main` at `b64bdf7`.
**Database:** PostgreSQL 16 for the local Compose environment.

This guide describes the current database model. Older release notes that describe one shared tenant runtime login and caller-settable GUCs as the production isolation mechanism are historical and have been superseded by ADR-010.

## Local database

From the repository root:

```powershell
docker compose up -d db
docker compose ps db
```

The default local database binds to loopback. Configure `POSTGRES_PASSWORD`, `APP_DB_PASSWORD` and `AUTH_DB_PASSWORD` in the untracked local `.env` file. Do not reuse development credentials elsewhere.

## Roles

The initial PostgreSQL provisioning creates separate roles for migration, tenant runtime, authentication and narrowly scoped function ownership.

- `opspilot_app` — tenant application runtime role; no superuser or RLS bypass.
- `opspilot_auth_login` — authentication/session function caller; it does not get direct access to auth tables.
- `opspilot_auth` — NOLOGIN permission group for the auth function boundary.
- `opspilot_migrator` — controlled migration/object owner; not an application login.
- `opspilot_identity_resolver_owner`, `opspilot_session_fn_owner` and `opspilot_audit_fn_owner` — NOLOGIN owners for the narrowly scoped security-definer functions.

Provisioning is idempotent and reconciles role passwords and memberships. It does not create application tables or apply migrations. On an existing volume, the PostgreSQL image's init scripts do not run again. Do not remove the volume to force initialisation; run the reviewed provisioning script through an approved local admin session.

## Tenant isolation

In production mode, OpsPilot uses a shared control plane for identity, sessions and tenant registry/routing, with a separate PostgreSQL database and tenant-specific LOGIN role for each tenant's data.

The API resolves tenant context from a verified application session and active membership. The browser cannot select its own tenant authority. Forced row-level security remains defence in depth inside tenant databases.

Shared-GUC tenancy is restricted to development/demo mode and is rejected by production settings. The API process still has access to the tenant credentials configured for it; a fully compromised application process or database superuser remains outside the per-tenant database boundary.

See [ADR-010](../../docs/architecture/ADR-010-tenant-database-isolation.md), [architecture overview](../../docs/architecture/README.md) and [tenant isolation runbook](../../docs/operations/TENANT-ISOLATION-RUNBOOK.md).

## Apply and verify migrations

Do not copy a hand-maintained list of migration filenames from an old milestone guide. The checked-in runner discovers migrations, applies missing versions in order, and checks the schema ledger. It is forward-only; it does not roll back or delete data.

The runner uses standard libpq environment variables:

- `PGHOST`
- `PGPORT`
- `PGUSER`
- `PGPASSWORD`
- `PGDATABASE`

Run from Git Bash or WSL at the repository root after setting those values for the local migration/admin connection:

```sh
sh scripts/db/apply-migrations.sh --check
sh scripts/db/apply-migrations.sh
```

The current merged baseline contains 24 shared migrations and tenant schema migrations through `tenant_schema_0012_email_provider_types.sql`. Check the actual ledger in the target database before applying anything. A missing file for a recorded migration is an error, not an invitation to edit the ledger manually.

For production, require an approved change record and verified backup before running migrations. Follow [RUNBOOK-003](../../docs/operations/RUNBOOK-003-database-migration-and-restore-drill.md).

## Tenant provisioning

Tenant provisioning creates the tenant database, applies the tenant schema in order, establishes the tenant-specific login and verifies the expected schema ledger. It must be run through the controlled provisioning path; do not manually copy schemas or credentials between tenant databases.

## Backup and restore

The repository includes a logical backup/restore verification script used in disposable test environments and CI. The MVP 3 acceptance report records a successful PostgreSQL 16 restore drill. That is not proof of off-site backups, point-in-time recovery, a production RPO/RTO or a geographic recovery service.

Never delete a named volume or reset a persistent database as a routine troubleshooting action. Identify the target, inspect its ledger and data, and take a backup before any operation that may alter it.

## Tests

PostgreSQL integration suites use disposable databases and synthetic identities. Follow [CI](../../docs/operations/CI.md) and [local setup](../../docs/setup/README.md). Do not point destructive integration tests at the persistent demo database.

## Further references

- [MVP 3 acceptance report](../../docs/quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md)
- [Migration and restore runbook](../../docs/operations/RUNBOOK-003-database-migration-and-restore-drill.md)
- [Tenant isolation runbook](../../docs/operations/TENANT-ISOLATION-RUNBOOK.md)
