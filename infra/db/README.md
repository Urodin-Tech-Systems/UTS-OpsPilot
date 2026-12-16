# Local PostgreSQL, roles, and migrations

The development database is started from the repository root:

```powershell
docker compose up -d db
```

Defaults are synthetic and local only: database and migration/admin role
`opspilot`, and host port `5432` bound to loopback. Set `POSTGRES_PASSWORD`,
`APP_DB_PASSWORD`, and `AUTH_DB_PASSWORD` in your local, untracked `.env` file
before starting the service; none has a Compose fallback. Override
`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_PORT` locally
as needed. Do not use these development settings outside local development.

## Cluster roles

The PostgreSQL entrypoint calls `infra/db/init/10_create_runtime_role.sql` on a
fresh data directory. That file delegates to the idempotent provisioning script
`infra/db/provision/10_provision_roles.sql`, which creates or reconciles:

- `opspilot_app` — tenant runtime login (`LOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`,
  `NOINHERIT`). It has no `USAGE` on the `auth` schema and cannot execute auth
  functions.
- `opspilot_auth` — `NOLOGIN` group holding only `auth` schema `USAGE` and
  `EXECUTE` on the public auth functions.
- `opspilot_auth_login` — auth runtime login (`LOGIN`, `INHERIT`, member of
  `opspilot_auth`). It has no direct table access in `auth`.
- `opspilot_identity_resolver_owner`, `opspilot_session_fn_owner`,
  `opspilot_audit_fn_owner` — `NOLOGIN` owners of the `SECURITY DEFINER`
  functions. Runtime roles are not members and cannot assume them.
- `opspilot_migrator` — `NOLOGIN` owner of the `auth` schema and its objects.
  Reviewed migrations are applied through a controlled administrative session.

Provisioning updates passwords on every run and revokes unintended memberships.
It never creates database objects and never applies migrations.

Configure the API's tenant connection with `opspilot_app`, not the
migration/admin role. For SQLAlchemy with psycopg, use
`postgresql+psycopg://opspilot_app:<URL-encoded-APP_DB_PASSWORD>@localhost:5432/opspilot`.
Configure the auth boundary with `opspilot_auth_login` and
`AUTH_DB_PASSWORD`; that role can execute auth functions but cannot read auth
tables directly. Supply passwords through the API's local environment and
URL-encode reserved characters. The admin credential is only for migrations and
local administration.

## Apply migrations

Apply the checked-in migrations from the repository root, in ascending order:

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0001_organisation_members.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0002_runtime_role_privileges.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0003_identity_session_foundation.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0004_oidc_transaction_store.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0005_inventory_core.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0006_oidc_browser_binding.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0007_oidc_transaction_retention.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0008_revoke_tenant_runtime_delete.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0009_oidc_transaction_prune_skip_locked.sql
```

If database name or user was overridden, use those values with `psql`.
Migrations are intentionally explicit and are not run automatically by the
container entrypoint. The SQL records each applied version in
`schema_migrations`; apply each version once. `0003_identity_session_foundation`,
`0004_oidc_transaction_store`, `0005_inventory_core`,
`0006_oidc_browser_binding`, `0007_oidc_transaction_retention`,
`0008_revoke_tenant_runtime_delete` and
`0009_oidc_transaction_prune_skip_locked` are deliberately
one-shot and raise a clear error if re-applied. Prefer the migration runner
(`scripts/db/apply-migrations.sh`), which discovers and applies every
checked-in migration in order, over hand-listed sequences. Migration `0006` discards any
in-flight OIDC transactions because they cannot be bound to a browser
retroactively; they expire within ten minutes anyway. Back up data before
applying future migrations that alter or remove existing structures.

The official PostgreSQL image runs `infra/db/init` only when it initializes an
empty data directory. On an existing data volume, the init script is skipped; do
not remove or reset that volume. Run the idempotent provisioning script through
an approved local admin session before using either runtime connection string,
and before applying a migration that references the runtime roles. On an
existing Release 0.1 volume, `0001` and `0002` are already recorded; run
provisioning and then apply `0003` and `0004` in order:

```powershell
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /provision/10_provision_roles.sql'
```

Compose mounts `infra/db/provision` read-only at `/provision`. The script requires
`APP_DB_PASSWORD`, `AUTH_DB_PASSWORD`, and `POSTGRES_DB` in the container
environment, which Compose supplies.

## Operations procedures

Compose mounts `infra/db/operations` read-only at `/operations`. The checked-in
operator procedures are:

- [`operations/reconcile_legacy_memberships.sql`](operations/reconcile_legacy_memberships.sql)
  — explicit, dry-run-capable reconciliation of Release 0.1 membership rows to
  existing `auth.accounts`. It never links by email and never infers a mapping
  from `identity_subject` alone. See
  [RUNBOOK-002](../../docs/operations/RUNBOOK-002-legacy-account-reconciliation.md).
- First-administrator provisioning ceremony:
  [RUNBOOK-001](../../docs/operations/RUNBOOK-001-first-administrator-provisioning.md).
  The current foundation has no platform-administrator authority; the runbook
  documents that limitation and the required future implementation.

The tenant GUC residual risk is recorded in
[SEC-001](../../docs/security/SEC-001-tenant-guc-residual-risk.md). GUC values
are not authentication. The Managing Director accepted the documented residual
for Release 0.2A non-production implementation; tighter database-layer binding
will be revisited only if enterprise compliance requires it.

## Identity and session contract

Migration `0003` creates the `auth` schema owned by `opspilot_migrator`:

- `auth.accounts` — account lifecycle (`pending`, `active`, `disabled`).
- `auth.external_identities` — issuer/subject links, unique per
  `(issuer, subject)`, with bounded identifier lengths.
- `auth.web_sessions` — a 32-byte session digest (never a raw token), creation
  and last-seen times, idle and absolute expiries, revocation time, and rotation
  link. The database derives expiries from `now()`; callers cannot supply
  authoritative timestamps or idle intervals.
- `auth.global_audit_events` — identity-level events: `login_succeeded`,
  `login_failed`, `session_revoked`, and `session_rotated`. Details must not
  contain credentials or secrets.

Migration `0004` adds the short-lived OIDC transaction store:

- `auth.oidc_transactions` — a 32-byte SHA-256 digest of the `state` value, the
  expected `nonce`, an AES-GCM ciphertext of the PKCE code verifier, the safe
  local return path, a request ID, and database-derived creation/expiry times.
  It never stores the raw state or plaintext verifier.
- `auth.create_oidc_transaction(...)` inserts a transaction with a
  database-derived 10-minute expiry.
- `auth.consume_oidc_transaction(...)` performs an atomic, one-time conditional
  update. A replayed, consumed, or expired state returns no row even with
  multiple workers.

All auth tables enable and force row-level security. Only the dedicated
`NOLOGIN` function owners have row policies and column grants. Runtime roles
reach the tables only through these functions:

- `auth.resolve_verified_identity(issuer, subject)` — returns at most one
  active account. It uses `GROUP BY`/`HAVING count(*) = 1`, never `LIMIT 1`, so
  duplicate identity rows cannot silently resolve.
- `auth.create_session(issuer, subject, digest, request_id)` — resolves the
  identity, creates a session, and records `login_succeeded` or
  `login_failed`.
- `auth.validate_session(digest)` — returns a live session and extends the idle
  expiry, capped by the absolute expiry.
- `auth.rotate_session(old_digest, new_digest, request_id)` — issues a new
  digest, revokes the old row, links `rotated_to`, and records
  `session_rotated`. Reusing an old digest returns no rows.
- `auth.revoke_session(digest, request_id, reason)` — idempotently revokes a
  live session and records `session_revoked` once.
- `auth.record_login_failure(request_id, reason)` — records a failed login
  attempt for failures that occur before identity resolution.

The internal `auth.append_global_event` helper is not executable by runtime
roles. If an audit write fails, the calling function fails closed rather than
returning a successful authentication result.

## Tenant access contract

`organisations` is the tenant root. Every `organisation_members` row carries its
tenant ID and may carry a nullable `account_id` link to `auth.accounts`. Audit
events use a composite foreign key for actor membership so an actor cannot be
attributed across organisations. Member identity subjects can belong to multiple
organisations but are unique within one organisation; email uniqueness is also
scoped to the organisation. The schema stores identity references and profile
metadata, not passwords or authentication secrets.

Row-level security is enabled and forced on all tenant domain tables. Each
application transaction must derive the tenant from the authenticated identity
and set `app.tenant_id` transaction-locally before accessing membership rows, for
example:

```sql
BEGIN;
SELECT set_config('app.tenant_id', $1, true);
-- Execute parameterised tenant-scoped queries in this transaction.
COMMIT;
```

The placeholder must be bound by the database driver. Never take the tenant ID
from an untrusted request parameter. A missing or invalid tenant context denies
tenant reads and writes. Database roles with `BYPASSRLS` (including superusers)
bypass this protection and must not be used by the application.

`organisation_members` also has a self-membership read path: a row is visible
when `account_id` matches `app.user_id`, even without tenant context. This is
discovery only. It does not grant self-service writes, and it is not
authentication; FastAPI must validate the account from a verified session before
setting `app.user_id`. The tenant runtime role cannot insert or update
`account_id`; account linking is an administrative identity action outside the
tenant pool.

Audit events keep the tenant policy and the runtime role's `SELECT`/`INSERT`
grants. Treat audit rows as append-only at the application layer; event details
must not contain credentials or secrets.

## Executable database tests

The identity/session security tests start a disposable `postgres:16-alpine`
container, provision roles, apply migrations `0001`–`0009`, and
exercise the SQL boundary as `opspilot_app`, `opspilot_auth_login`, and the admin
role. They require Docker and explicit opt-in:

```powershell
$env:RUN_IDENTITY_DATABASE_INTEGRATION = "1"
uv run pytest apps/api/tests tests
```

The existing tenant RLS tests remain separately opt-in with
`RUN_DATABASE_INTEGRATION=1` and `DATABASE_URL`.

## MVP 2A service/monitoring schema (2026-12-15)

- `migrations/0014_service_monitoring.sql` (shared/control database):
  `services`, `service_assets`, `monitoring_sources`,
  `monitoring_events` (forced RLS, tenant policies, least-privilege
  grants; `service_assets` additionally grants DELETE for join rows
  only), `control.monitoring_token_index` (hash-only routing projection,
  `opspilot_control` policy), and `monitoring_source_lookup(text)`
  (narrow SECURITY DEFINER returning ids only). Two narrow SELECT
  policies/grants to the NOLOGIN `opspilot_migrator` exist solely so the
  lookup function can traverse forced RLS before tenant context is set;
  the migrator is reachable only through that function.
- `tenant/tenant_schema_0002_services.sql` (per-tenant databases):
  mirrors the four tenant tables/RLS/function without the control index.
  Applied by `tenant_provisioning.py` whenever ledger
  `tenant_schema_0002` is absent — fresh tenants after 0001, existing
  tenants on the next provisioning run (idempotent upgrade path).
  `verify_tenant` fails closed without the 0002 ledger row.
- Tables are created by the migration session user (as in 0005);
  `opspilot_migrator` lacks CREATE on `public` in the control database,
  so 0014 must not `SET LOCAL ROLE` before creating public tables
  (in tenant databases the migrator owns the DB and provisioning does
  set the role — both paths are covered by the DB suites).
- Data migration: `migrate_tenant_data` copies the four tables in
  FK-safe order (`services` → `service_assets` → `monitoring_sources` →
  `monitoring_events`, conflict target `(service_id, asset_id)` for the
  join table) with orphan checks and count reconciliation.
- Disposable-DB verification (2026-12-15): clean apply of 0001–0014 with
  ledger check; `tests/test_services_database.py` passes (see QA matrix
  `M2A-QA-03/04/09` — including a fixed 0014 role-permission defect
  found on first clean apply).

## MVP 2B incident schema (2026-12-15)

- `migrations/0015_incident_management.sql` (shared/control database):
  `incidents`, `incident_events`, `incident_activity` (forced RLS,
  tenant policies, least-privilege grants, composite FKs to services /
  monitoring_events / organisation_members, reference sequence,
  lifecycle/severity check constraints, partial unique index for one
  active incident per service).
- `tenant/tenant_schema_0003_incidents.sql` (per-tenant databases):
  mirror without control-plane objects. Applied by
  `tenant_provisioning.py` when ledger `tenant_schema_0003` is absent;
  `verify_tenant` fails closed without it. `migrate_tenant_data` extended
  with the three tables (FK-safe order, orphan checks, count
  reconciliation, reference-sequence reset post-migration).
- Verified on disposable PostgreSQL: `tests/test_incidents_database.py`
  4 passed (2026-12-15).

## Migrations 0016 / tenant schema 0004 (MVP 2C)

`0016_notifications_reporting.sql` (shared/history) and
`tenant_schema_0004_notifications.sql` (per-tenant provisioning) create
`notifications`, `notification_preferences` and `notification_outbox` with
forced RLS, composite foreign keys, indexes and the
`(organisation_id, recipient_member_id, dedupe_key)` uniqueness used for
idempotent notification generation. Provisioning applies 0004 after
0001�0003 and verifies tables, RLS and orphan checks. Existing tenants
receive the tables via the normal admin migration fan-out; no in-place
rewrite of existing data is performed.

## Migrations 0017 / tenant schema 0005 (MVP 2D)

0017_integrations_automation.sql (shared/history) and tenant_schema_0005_integrations.sql (per-tenant provisioning) create integrations, inbound_deliveries, outbound_deliveries, automation_rules and automation_executions with forced RLS, composite tenant foreign keys, indexes and dedupe uniques ((organisation_id, integration_id, dedupe_key) for deliveries, (organisation_id, rule_id, dedupe_key) for executions). The control schema gains control.integration_token_index. 0017 also adds the narrow integration_token_lookup(text) SECURITY DEFINER function for shared-mode tenant location (mirrors monitoring_source_lookup). Provisioning applies 0005 after 0001-0004, verifies the new tables and ledger version, and migrate_tenant_data orphan checks cover creator, integration, service, incident and rule references. Existing tenants receive the tables via the normal admin migration fan-out.
