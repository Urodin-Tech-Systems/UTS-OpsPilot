# Tenant isolation operations runbook (SEC-001 / ADR-010)

Status: implemented on `feat/sec001-tenant-isolation` (2026-12-15,
internally verified; independent G-13/G-14/G-15 review and G-16 acceptance
deferred). The demo/development layout remains `shared` mode; production
configuration with `shared` mode is rejected at startup (fail closed).

## Architecture in one paragraph

The control-plane database holds `auth.*` (accounts/sessions, unchanged) plus
migration 0013's `control.tenants` registry and `control.membership_index`
routing projection. Each tenant's operational data lives in its own
PostgreSQL database (`opspilot_tenant_<12hex>`, owner `opspilot_migrator`)
reachable only by its own LOGIN role (`opspilot_t_<12hex>`, CONNECT granted
only there, PUBLIC CONNECT revoked). The application broker
(`apps/api/opspilot_api/tenant_routing.py`) resolves a connection only from
a verified account + active membership + active tenant registry row, reads
the password from the environment variable named in the registry (passwords
are never stored in any database), verifies `current_database()` /
`session_user` against the registry, and fails closed (generic 503) on any
mismatch. RLS/GUC policies remain inside each tenant database as defence in
depth only.

Threat honesty: a fully compromised FastAPI process still holds access to
all tenant credentials via its environment. Per-tenant databases contain
the blast radius of SQL injection or one stolen credential to one tenant;
they do not protect against process compromise or superuser/owner abuse.

## Provision a new tenant

Prerequisites: roles provisioned (`infra/db/provision/10_provision_roles.sql`
with `CONTROL_DB_PASSWORD` set, >=16 chars) and migration 0013 applied to the
control-plane database (0013 creates the `control` schema as the migration
session user, then hands ownership to `opspilot_migrator`).

```bash
TENANT_ADMIN_DATABASE_URL=postgresql+psycopg://<admin>@<host>:5432/<control-db> \
python scripts/security/provision_tenant.py provision \
  --organisation-id <org-uuid> --secrets-file tenant-secrets.json
```

Idempotent: existing role/database/registry/schema are reused; the tenant
activates only after the broker identity check and schema-ledger check pass.
Supply the generated `TENANT_DB_<ORG12>_PASSWORD` value to the application
through its secret store (environment), never commit it.

## Migrate an existing tenant out of the shared schema

1. Provision the tenant **without** activating (`--no-activate`).
2. Seed/link memberships in the tenant DB (operator action; the runtime role
   cannot write `account_id`), or copy data (next step copies members too,
   including `account_id`, as administrator).
3. Copy + reconcile:
   `SOURCE_DATABASE_URL=... TENANT_ADMIN_DATABASE_URL=... python scripts/security/migrate_tenant_data.py --organisation-id <org>`
   The report must show `reconciled` with source==tenant counts per table and
   zero orphans, otherwise do not activate. Retries are safe
   (`ON CONFLICT (id) DO NOTHING`); the source schema is never modified.
4. Activate: `provision_tenant.py activate`. Rollback before activation:
   leave the tenant in `provisioning` and drop/reprovision its database;
   the shared source remains authoritative until activation.

Limitations: copy is table-by-table within one tenant, executed by an
operator with admin access to both databases; no downtime orchestration
(write freeze / dual-write) is built in — schedule a maintenance window or
re-run the copy (idempotent) after a freeze. Sequences/identity are not
used (UUID PKs). Generated columns (`name_key`) are recomputed by the
tenant schema.

## Suspend / reactivate / rotate

- Suspend: `provision_tenant.py suspend` — role set NOLOGIN and registry
  status `suspended`; existing pooled sessions fail authorization/routing
  and new connections are denied by PostgreSQL.
- Reactivate: `provision_tenant.py activate` — role LOGIN restored only
  after registry status is set active; verify connectivity first (`verify`).
- Rotate: `provision_tenant.py rotate` writes the new password to the
  secrets file; update the application secret store, then restart the API
  or call `TenantDatabaseResolver.invalidate_tenant(org)` so pools are
  disposed and rebuilt with the new credential (pools also recycle every
  300s). Old passwords stop working immediately at the database.

## Configuration

Production (`APP_ENV` != development): `TENANT_ISOLATION_MODE=per_tenant_database`
and `CONTROL_DATABASE_URL` (as `opspilot_control_login`) are required.
`TENANT_DB_HOST` / `TENANT_DB_PORT` / `TENANT_DB_SSLMODE` locate tenant
databases (same cluster normally). Shared mode is development/demo only.
