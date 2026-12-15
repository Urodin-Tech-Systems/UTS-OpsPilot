# RUNBOOK-003: Database migration and restore drill

- **Status:** Operational draft for local and disposable environments. It is not
  a production change approval and not evidence of production recovery.
- **Scope:** Release 0.2A PostgreSQL schema (`infra/db/migrations`,
  `public.schema_migrations` ledger).
- **Audience:** A named operator with controlled database access and an
  independent reviewer.
- **Related:** [Operational readiness](OPERATIONAL-READINESS.md),
  [Command catalogue](../setup/COMMAND-CATALOGUE.md),
  [Deployment architecture](../deployment/DEPLOYMENT-ARCHITECTURE.md),
  [Geographic recovery](../deployment/GEOGRAPHIC-RECOVERY.md).

## 1. What the runner does and does not do

`scripts/db/apply-migrations.sh` is a small, forward-only runner:

- it applies every `infra/db/migrations/*.sql` file whose version is missing from
  `public.schema_migrations`, in filename order;
- after each file it verifies that the file recorded its own version;
- it fails if `schema_migrations` records a version with no checked-in file;
- `--check` verifies the ledger without applying anything;
- it never drops a database, deletes data or rolls a migration back.

It is not a migration framework. It has no locking table, no checksums, no
ordering by timestamp and no automatic retry. Two concurrent runners against one
database are not supported; use a single operator or an external lock.

Migrations are still plain reviewed SQL. The runner only decides *what is
missing*; each file remains responsible for its own transaction and ledger row.

## 2. Preconditions

1. A verified backup or a disposable copy of the target database.
2. `psql` on `PATH`, and `pg_dump`/`pg_restore` for the restore drill. The
   client major must equal the server major. A newer client can write settings
   that an older server rejects (for example a PostgreSQL 17+ `pg_dump` emits
   `SET transaction_timeout = 0`, which a 16 server refuses). Run the tools from
   an image that matches the server, such as `postgres:16-alpine`; the restore
   drill refuses a mismatched client instead of failing mid-restore.
3. `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE` set for the intended
   database, or an explicit `MIGRATIONS_DIR` if the files are mounted elsewhere.
4. A change record naming the operator, reviewer, migrations, backup location and
   forward-fix plan.

Never run this against production without the approved change record, a
rehearsed restore and a named decision owner.

## 3. Rehearse on a disposable database

```bash
docker run -d --name opspilot-migrate-drill \
  -e POSTGRES_DB=opspilot -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=drill-only-password \
  -p 127.0.0.1:55440:5432 \
  -v "$PWD/infra/db/migrations:/migrations:ro" \
  -v "$PWD/scripts:/scripts:ro" \
  postgres:16-alpine

# Wait for PostgreSQL before provisioning; the entrypoint starts it
# asynchronously.
until docker exec opspilot-migrate-drill pg_isready -U postgres -d opspilot; do
  sleep 2
done

# Provision cluster roles once (synthetic passwords only). Provisioning rejects
# passwords shorter than 16 characters.
docker exec -i \
  -e APP_DB_PASSWORD=drill-app-password-2026 \
  -e AUTH_DB_PASSWORD=drill-auth-password-2026 \
  -e POSTGRES_DB=opspilot opspilot-migrate-drill \
  psql -U postgres -d opspilot -v ON_ERROR_STOP=1 \
  -f - < infra/db/provision/10_provision_roles.sql

# Apply every discovered migration and verify the ledger.
docker exec \
  -e PGUSER=postgres -e PGDATABASE=opspilot -e MIGRATIONS_DIR=/migrations \
  opspilot-migrate-drill sh /scripts/db/apply-migrations.sh
docker exec \
  -e PGUSER=postgres -e PGDATABASE=opspilot -e MIGRATIONS_DIR=/migrations \
  opspilot-migrate-drill sh /scripts/db/apply-migrations.sh --check
```

On Windows, Git Bash rewrites leading-slash arguments before `docker` sees them.
Prefix the migration calls with `MSYS_NO_PATHCONV=1`, or keep the container paths
inside a `sh -c` string.

## 4. Apply a new migration

1. Review the SQL file: schema changes, grants, RLS policies, function
   ownership, and whether it is safe with in-flight rows.
2. Run `--check` to capture the current pending set.
3. Take or verify the backup.
4. Run the runner once.
5. Run `--check` again; it must report every recorded migration is applied and
   present.
6. Verify application readiness (`/api/v1/health/ready`) and the affected route
   or suite.

A failed statement stops the runner. Do not edit an applied migration and do not
delete its ledger row to force a rerun. Write a new forward migration, or restore
the pre-change backup under the approved recovery procedure.

## 5. Restore drill

`scripts/db/verify-backup-restore.sh`:

- dumps the source database with `pg_dump --format=custom` to a temporary file;
- creates or recreates a scratch database whose name must start with
  `opspilot_restore_drill`;
- restores with `pg_restore --exit-on-error`;
- compares the sorted migration-version list (not only its count) and row
  counts for `organisations`, `organisation_members`, `audit_events`, `sites`,
  `assets`, `auth.accounts`, `auth.external_identities`,
  `auth.global_audit_events`, `auth.web_sessions` and
  `auth.oidc_transactions`;
- verifies the RLS summary (RLS-enabled relation count and forced-RLS flag
  across the `public` and `auth` schemas) matches on both databases, and that
  `auth.create_oidc_transaction(...)` exists with the same catalog identity
  (owner, `SECURITY DEFINER` flag and pinned `search_path`);
- removes the scratch database and temporary files.

```bash
# Run from a client whose major matches the server. This is the same shape CI
# uses; the script also refuses a mismatched pg_dump/pg_restore.
docker run --rm --network host \
  -e PGHOST=127.0.0.1 -e PGPORT=55440 -e PGUSER=postgres \
  -e PGPASSWORD=drill-only-password -e PGDATABASE=opspilot \
  -e RESTORE_DRILL_DB=opspilot_restore_drill_local \
  -v "$PWD/scripts:/scripts:ro" \
  postgres:16-alpine sh /scripts/db/verify-backup-restore.sh
```

The script refuses a scratch name outside the `opspilot_restore_drill` prefix,
refuses to use the source database as the scratch database, and refuses a
`pg_dump`/`pg_restore` major that differs from the server major.

## 6. What a passing drill proves

- The logical dump restores into a clean database in the same cluster.
- The schema, ledger versions, sampled data, forced RLS and the OIDC creation
  function's catalog identity survive the round trip.
- A restore procedure exists that another operator can execute.

It does **not** prove:

- an off-site copy exists, or that the backup is protected from deletion;
- point-in-time recovery, WAL archiving or replication failover;
- an RPO/RTO, cross-region recovery or customer-hosted recovery;
- that the restore window fits the production change window.

Those remain owner decisions (MD/operations/security) recorded in
[Operational readiness](OPERATIONAL-READINESS.md).

## 7. Production decisions required

| Decision | Owner |
|---|---|
| Backup tooling, schedule, encryption and off-site retention | Operations/security |
| RPO/RTO and restore-window target | MD |
| Migration locking/change-window procedure | Engineering/release owner |
| Rollback vs forward-fix authority per change | MD/release owner |
| Production schema-change audit and reviewer | Security/QA |
