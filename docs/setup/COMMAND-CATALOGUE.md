# OpsPilot command catalogue

> **Verification note:** this catalogue contains commands recorded across earlier milestones. Before running a command against a persistent environment, check it against the current scripts and runbook. Historical `TESTED` labels describe the recorded environment/date; they are not blanket approval to run against production or the persistent demo database.

This is the controlled catalogue of repeatable setup, database, test and CI
commands. It does not replace the linked runbooks. Commands are classified so a
reader can tell what was actually executed from what is merely proposed.

- **Status values:** `TESTED`, `UNVERIFIED`, `PROPOSED`, `DEPRECATED`.
- **TESTED** means the exact command, or a materially identical command, has
  recorded evidence for the stated environment and date. It is not a release
  approval and does not carry to a different commit or environment.
- **UNVERIFIED** means the syntax is documented but no supported execution
  evidence is recorded here.
- **PROPOSED** means the command or workflow is planned and has not been
  adopted or executed.
- Commands must not be run against real customer data or production without the
  applicable approval, backup and change record.

Environment terms are defined in [the documentation index](../README.md#environment-vocabulary).

## Quick reference

| ID | Purpose | Environment | Status |
|---|---|---|---|
| `CMD-HOST-001` | Create local untracked `.env` | Windows host, PowerShell | `UNVERIFIED` |
| `CMD-CONFIG-001` | Validate Compose configuration | Windows host, Docker CLI | `TESTED` (2026-11-30) |
| `CMD-DOCKER-001` | Start local PostgreSQL | Windows host, Docker Compose | `UNVERIFIED` |
| `CMD-DB-001` | Provision cluster roles | Docker host / PostgreSQL client | `TESTED` (2026-11-30, disposable/local scope) |
| `CMD-DB-002` | Apply migration `0001` | Docker host / PostgreSQL client | `TESTED` (2026-11-30, fresh/local scope) |
| `CMD-DB-003` | Apply migration `0002` | Docker host / PostgreSQL client | `TESTED` (2026-11-30, fresh/local scope) |
| `CMD-DB-004` | Apply migration `0003` | Docker host / PostgreSQL client | `TESTED` (2026-11-30, fresh/local scope) |
| `CMD-DB-005` | Apply migration `0004` | Docker host / PostgreSQL client | `TESTED` (2026-11-30, fresh/local scope) |
| `CMD-DB-006` | Inspect migration ledger | PostgreSQL client | `TESTED` (2026-11-30) |
| `CMD-DB-007` | Apply migration `0005` (Inventory Core) | Docker host / PostgreSQL client | `TESTED` (2026-12-02, disposable/local scope) |
| `CMD-DB-008` | Apply migration `0006` (OIDC browser binding) | Docker host / PostgreSQL client | `TESTED` (2026-12-08, disposable/local scope) |
| `CMD-DB-009` | Apply every discovered migration and verify the ledger | Docker host / PostgreSQL client | `TESTED` (2026-12-10, disposable/local scope) |
| `CMD-DB-010` | Verify the migration ledger without applying | PostgreSQL client | `TESTED` (2026-12-10) |
| `CMD-DB-011` | Run the logical backup/restore drill | Docker host / PostgreSQL client | `TESTED` (2026-12-10, disposable/local scope) |
| `CMD-TEST-001` | Run default backend suite | Python 3.11+, repository root | `TESTED` (2026-12-06) |
| `CMD-TEST-002` | Run backend lint | Python 3.11+, repository root | `TESTED` (2026-12-06) |
| `CMD-TEST-003` | Run tenant RLS integration suite | Linux/Docker or migrated PostgreSQL | `TESTED` (2026-12-06) |
| `CMD-TEST-004` | Run identity/session database suite | Linux/Docker; disposable container | `TESTED` (2026-12-06) |
| `CMD-TEST-005` | Run web lint/typecheck/unit tests/build | `apps/web`, Node.js/npm | `TESTED` (2026-12-08) |
| `CMD-TEST-006` | Run disposable browser E2E stack and Playwright suite | Windows host, Docker + Node.js | `TESTED` (2026-12-06 local; 2026-12-06 CI) |
| `CMD-TEST-007` | Run inventory store/DB integration suite | Linux/Docker; migrated disposable database | `TESTED` (2026-12-06/07 local; CI) |
| `CMD-TEST-008` | Run the Nginx public-origin write-path integration test | Full disposable stack plus local Nginx | `TESTED` (2026-12-08 local) |
| `CMD-TEST-010` | Run the Nginx request-ID and OIDC-start rate-limit gate | Linux/Docker + Node.js + Playwright | `TESTED` (2026-12-10 local) |
| `CMD-PROXY-001` | Build, validate and run local Nginx proxy | Windows host, Docker CLI | `TESTED` (2026-12-02 local; write path 2026-12-08) |
| `CMD-CI-001` | Reproduce the CI backend and frontend checks | Ubuntu runner / WSL2 Ubuntu | `TESTED` (CI run `46661290922`, `bfedb22`) |

## Local environment

### CMD-HOST-001 - Create local `.env`

- **Purpose:** create the untracked local environment file from the checked-in
  example.
- **Environment:** Windows host, PowerShell 5.1, repository root.
- **Prerequisites:** `.env.example` exists; `.env` must not already contain
  values you need to preserve.
- **Command:**

```powershell
Copy-Item .env.example .env
```

- **Expected result:** `.env` exists and is ignored by Git.
- **Classification:** local setup; creates a file containing placeholder
  credentials.
- **Risks / state changes:** does not change the database or tracked files. Do
  not commit `.env`. Replace every placeholder with distinct random local-only
  values before starting PostgreSQL.
- **Failure / recovery:** if `.env` already exists, copy to a temporary name and
  merge manually instead of overwriting; verify `.gitignore` still contains
  `.env`.
- **Verification:** `UNVERIFIED` in this catalogue. Evidence is file inspection
  only, not a recorded setup run.
- **Related:** [Local setup](README.md), [database setup](../../infra/db/README.md).

### CMD-CONFIG-001 - Validate Compose configuration

- **Purpose:** parse `compose.yaml` with the example environment without starting
  containers.
- **Environment:** Windows host, Docker CLI, repository root.
- **Prerequisites:** Docker Compose v2; `.env.example` present.
- **Command:**

```powershell
docker compose --env-file .env.example config --quiet
```

- **Expected result:** exit code `0` with no output.
- **Classification:** read-only configuration validation.
- **Risks / state changes:** none to containers or the database. Compose may
  read the example file only.
- **Failure / recovery:** correct the reported YAML or missing required variable
  and rerun. Do not replace the failing check with a running container.
- **Verification:** `TESTED` on 2026-11-30, reported as quiet success; revalidated
  on 2026-12-01 with no output and exit code `0`.
- **Related:** [Local setup](README.md).

### CMD-DOCKER-001 - Start local PostgreSQL

- **Purpose:** start the PostgreSQL 16 Alpine service and its named volume.
- **Environment:** Windows host, Docker Compose, repository root.
- **Prerequisites:** valid local `.env` with `POSTGRES_PASSWORD`,
  `APP_DB_PASSWORD`, `AUTH_DB_PASSWORD`; Docker engine running.
- **Command:**

```powershell
docker compose up -d db
```

- **Expected result:** the `db` service starts and its health check becomes
  healthy. The port is bound to loopback.
- **Classification:** local service start; creates/uses a persistent Docker
  volume.
- **Risks / state changes:** starts a database using local-only placeholder
  credentials; existing volume data is retained. It does not apply migrations.
- **Failure / recovery:** inspect `docker compose ps` and
  `docker compose logs db`; fix the environment, then rerun. Do not delete the
  volume to force startup without an approved recovery decision.
- **Verification:** `UNVERIFIED` for this exact command in the current record.
  The Docker engine and Compose configuration were reported healthy/valid on
  2026-11-30, but a `docker compose up` run is not documented here.
- **Related:** [Local setup](README.md), [database setup](../../infra/db/README.md).

## Database provisioning and migrations

Migrations are explicit, ordered and non-production in scope. They are not run
by the PostgreSQL entrypoint. `0001`-`0002` are the Release 0.1 baseline;
`0003`-`0004` are one-shot migrations and fail if reapplied. Use a disposable or
approved non-production database and back up data before any migration that can
alter existing structures.

### CMD-DB-001 - Provision cluster roles

- **Purpose:** create or reconcile `opspilot_app`, `opspilot_auth`,
  `opspilot_auth_login`, function owners and `opspilot_migrator`.
- **Environment:** Docker host / PostgreSQL client, connected as the configured
  administrative role. In local Compose the admin role is `POSTGRES_USER`.
- **Prerequisites:** database exists; `.env` supplied to Compose with
  `POSTGRES_DB`, `APP_DB_PASSWORD`, `AUTH_DB_PASSWORD`; the provisioning file is
  mounted read-only at `/provision`.
- **Command:**

```powershell
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /provision/10_provision_roles.sql'
```

- **Expected result:** exit code `0`; roles exist with the documented flags and
  membership separation. No database objects or migrations are created.
- **Classification:** administrative role provisioning; idempotent.
- **Risks / state changes:** rotates the runtime/auth role passwords on every
  run. Never run as a runtime role. Never paste passwords into logs.
- **Failure / recovery:** if a role is missing or a password is shorter than 16
  characters, correct the environment and rerun. Inspect failures with
  `docker compose logs db`; do not hand-create roles outside the reviewed
  procedure.
- **Verification:** `TESTED` on 2026-11-30 in disposable/local provisioning
  used by the RLS and identity database evidence. This does not prove production
  role administration.
- **Related:** [database setup](../../infra/db/README.md), [RUNBOOK-001](../operations/RUNBOOK-001-first-administrator-provisioning.md).

### CMD-DB-002 - Apply migration `0001`

- **Purpose:** create the Release 0.1 organisation, membership and audit schema.
- **Environment:** Docker host / PostgreSQL client as administrative role.
- **Prerequisites:** `CMD-DOCKER-001` complete; administrative access; empty or
  pre-migration database.
- **Command:**

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0001_organisation_members.sql
```

- **Expected result:** tables, constraints, indexes and RLS policies are created;
  `0001_organisation_members` is recorded in `schema_migrations`.
- **Classification:** schema migration; one-time for a fresh database.
- **Risks / state changes:** creates schema; apply only once. If the database or
  role was overridden, replace `opspilot`/`opspilot` consistently.
- **Failure / recovery:** stop on the first error; inspect the transaction error.
  Do not rerun a partially understood migration. Restore from backup or use the
  approved forward-correction procedure.
- **Verification:** `TESTED` on 2026-11-30 on clean disposable/local databases.
- **Related:** [Apply migrations](../../infra/db/README.md#apply-migrations).

### CMD-DB-003 - Apply migration `0002`

- **Purpose:** grant the runtime tenant role its initial table privileges.
- **Environment:** Docker host / PostgreSQL client as administrative role.
- **Prerequisites:** `0001` successfully recorded; roles provisioned.
- **Command:**

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0002_runtime_role_privileges.sql
```

- **Expected result:** tenant grants applied; `0002_runtime_role_privileges`
  recorded.
- **Classification:** privilege migration.
- **Risks / state changes:** grants runtime access; scope is non-production.
  Do not grant runtime roles administrative or `BYPASSRLS` capabilities.
- **Failure / recovery:** resolve missing role/table errors and rerun only after
  confirming the prior transaction rolled back.
- **Verification:** `TESTED` on 2026-11-30, alongside `0001`.
- **Related:** [Apply migrations](../../infra/db/README.md#apply-migrations).

### CMD-DB-004 - Apply migration `0003`

- **Purpose:** add identity/session tables, functions, forced RLS and
  command-specific tenant policies.
- **Environment:** Docker host / PostgreSQL client as administrative role.
- **Prerequisites:** `0001` and `0002` recorded; `CMD-DB-001` complete; schema
  `auth` does not already exist; no unapproved `0003_identity_control_plane`
  ledger entry.
- **Command:**

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0003_identity_session_foundation.sql
```

- **Expected result:** `auth.accounts`, `auth.external_identities`,
  `auth.web_sessions`, auth audit and session functions exist; forced RLS and
  narrowed tenant grants are installed; `0003_identity_session_foundation` is
  recorded.
- **Classification:** security-sensitive schema and function migration;
  one-shot.
- **Risks / state changes:** creates `auth` schema and functions; changes tenant
  privileges. It is not approved by this document. Do not apply to production.
- **Failure / recovery:** the migration is intentionally non-idempotent. If the
  precheck fails, correct the prerequisite; if execution fails, inspect the
  rollback and use the approved remediation path. Do not edit the migration to
  force a rerun.
- **Verification:** `TESTED` on 2026-11-30 on clean disposable/local databases as
  implementation evidence, not release approval.
- **Related:** [database setup](../../infra/db/README.md),
  [architecture closure](../architecture/RELEASE-0.2A-ARCHITECTURE-CLOSURE.md).

### CMD-DB-005 - Apply migration `0004`

- **Purpose:** add the one-time OIDC transaction store and its functions.
- **Environment:** Docker host / PostgreSQL client as administrative role.
- **Prerequisites:** `0003_identity_session_foundation` recorded;
  `auth.web_sessions` exists; `auth.oidc_transactions` does not exist.
- **Command:**

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0004_oidc_transaction_store.sql
```

- **Expected result:** `auth.oidc_transactions`, create/consume functions, forced
  RLS and grants exist; `0004_oidc_transaction_store` is recorded.
- **Classification:** security-sensitive schema and function migration;
  one-shot.
- **Risks / state changes:** stores only state digests, nonce and encrypted PKCE
  verifier; adds auth execution grants. Not approved for production.
- **Failure / recovery:** fix the prerequisite and use forward correction or an
  approved restore procedure; do not manually insert the migration ledger.
- **Verification:** `TESTED` on 2026-11-30 in disposable/local runs.
- **Related:** [database setup](../../infra/db/README.md).

### CMD-DB-006 - Inspect migration ledger

- **Purpose:** confirm which migrations are recorded.
- **Environment:** PostgreSQL client / Docker container.
- **Prerequisites:** database reachable; `schema_migrations` exists.
- **Command:**

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -c "SELECT version, applied_at FROM schema_migrations ORDER BY version;"
```

- **Expected result:** one row per applied version in lexical order. Do not
  infer a successful security review from a ledger row.
- **Classification:** read-only verification.
- **Risks / state changes:** none.
- **Failure / recovery:** if the table is absent, `0001` has not been applied.
  Use the setup guide rather than creating the table by hand.
- **Verification:** `TESTED` on 2026-11-30 as part of migration verification.
- **Related:** [Apply migrations](../../infra/db/README.md#apply-migrations).

### CMD-DB-007 - Apply migration `0005` (Inventory Core)

- **Purpose:** create the organisation-scoped `sites` and `assets` tables,
  composite tenant FK, indexes, forced RLS, runtime grants and audit-ready
  lifecycle columns.
- **Environment:** Docker host / PostgreSQL client as administrative role.
- **Prerequisites:** `0001`-`0004` recorded; roles provisioned; disposable or
  approved non-production database.
- **Command:**

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0005_inventory_core.sql
```

- **Expected result:** `sites` and `assets` exist with forced RLS and
  `SELECT, INSERT, UPDATE` grants to `opspilot_app` (no `DELETE`);
  `0005_inventory_core` is recorded.
- **Classification:** schema migration; one-time for a fresh database.
- **Risks / state changes:** creates schema and policies. Inventory API
  implementation is committed on the release branch and under review; do not
  apply to production.
- **Failure / recovery:** stop on the first error; verify prerequisite ledger and
  role separation, then use forward correction or an approved restore. Do not
  insert the ledger entry by hand.
- **Verification:** `TESTED` on 2026-12-02 on disposable/local databases as part
  of the RLS and inventory integration evidence. Not a production or review
  approval.
- **Related:** [Inventory design](../product/INVENTORY-CORE-DESIGN.md),
  [database setup](../../infra/db/README.md#apply-migrations).

### CMD-DB-008 - Apply migration `0006` (OIDC browser binding, SEC-01)

- **Purpose:** bind each OIDC login transaction to the browser that started it,
  store only a SHA-256 digest of the binding, and require state and binding to
  match during one-time consumption.
- **Environment:** Docker host / PostgreSQL client as administrative role.
- **Prerequisites:** `0001`-`0004` recorded; roles provisioned; disposable or
  approved non-production database. In-flight OIDC transactions are discarded
  because they cannot be bound retroactively.
- **Command:**

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0006_oidc_browser_binding.sql
```

- **Expected result:** `auth.oidc_transactions.binding_digest` is a 32-byte,
  non-null column; `create_oidc_transaction` and `consume_oidc_transaction` use
  the extended signatures; `0006_oidc_browser_binding` is recorded.
- **Classification:** security-sensitive schema and function migration;
  one-shot.
- **Risks / state changes:** deletes short-lived unconsumed OIDC transactions and
  replaces two auth functions. Not approved for production.
- **Failure / recovery:** stop on the first error; verify the ledger and roles,
  then use forward correction or an approved restore. Do not insert the ledger
  entry by hand.
- **Verification:** see the dated SEC-01 record in the
  [gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md).
- **Related:** [database setup](../../infra/db/README.md#apply-migrations),
  [identity architecture](../architecture/identity-access-architecture.md).

### CMD-DB-009 - Apply every discovered migration and verify the ledger

- **Purpose:** apply all checked-in migrations that are not yet recorded, in
  filename order, and fail if the ledger and files disagree.
- **Environment:** Docker host / PostgreSQL client or a `postgres:16-alpine`
  container with the migrations and scripts mounted.
- **Prerequisites:** roles provisioned; standard `PG*` variables set; a disposable
  or approved database; reviewed migration files.
- **Command:**

```bash
MSYS_NO_PATHCONV=1 docker exec \
  -e PGUSER=postgres -e PGDATABASE=opspilot -e MIGRATIONS_DIR=/migrations \
  <container> sh /scripts/db/apply-migrations.sh
```

- **Expected result:** one `applying:` line per missing version, then
  `ok: ... applied, ledger verified`. Already-recorded versions are not rerun.
- **Classification:** schema migration; forward-only.
- **Risks / state changes:** changes schema and ledger rows. It does not lock
  concurrent runners and does not roll back. Not approved for production.
- **Failure / recovery:** stop on the first error; do not edit an applied file or
  insert a ledger row by hand. Use forward correction or an approved restore; see
  [RUNBOOK-003](../operations/RUNBOOK-003-database-migration-and-restore-drill.md).
- **Verification:** `TESTED` locally and in Nginx E2E on 2026-12-10 against
  disposable PostgreSQL 16 Alpine (8 migrations applied from empty).
- **Related:** [RUNBOOK-003](../operations/RUNBOOK-003-database-migration-and-restore-drill.md).

### CMD-DB-010 - Verify the migration ledger without applying

- **Purpose:** prove every recorded migration has a checked-in file and every
  checked-in file is recorded.
- **Environment:** repository root with `psql` and `PG*` variables.
- **Prerequisites:** database reachable; migrations applied.
- **Command:**

```bash
MSYS_NO_PATHCONV=1 docker exec \
  -e PGUSER=postgres -e PGDATABASE=opspilot -e MIGRATIONS_DIR=/migrations \
  <container> sh /scripts/db/apply-migrations.sh --check
```

- **Expected result:** `ok: all N recorded migration(s) are applied and present`
  and exit code `0`.
- **Classification:** read-only verification.
- **Risks / state changes:** none.
- **Failure / recovery:** a `pending:` line means a migration is not applied; a
  recorded-but-missing error means the ledger names a file that is not checked
  in. Resolve with an approved forward migration or restore, not by editing the
  ledger.
- **Verification:** `TESTED` locally on 2026-12-10.
- **Related:** [CMD-DB-009](#cmd-db-009---apply-every-discovered-migration-and-verify-the-ledger).

### CMD-DB-011 - Run the logical backup/restore drill

- **Purpose:** dump a disposable database, restore it into a scratch database and
  compare the ledger, sampled row counts, forced RLS and the OIDC creation
  function.
- **Environment:** Docker host / PostgreSQL client with `pg_dump`, `pg_restore`,
  `createdb` and `dropdb`.
- **Prerequisites:** a migrated database; a scratch name starting with
  `opspilot_restore_drill`; sufficient local disk.
- **Command:**

```bash
MSYS_NO_PATHCONV=1 docker exec \
  -e PGUSER=postgres -e PGDATABASE=opspilot \
  -e RESTORE_DRILL_DB=opspilot_restore_drill_local \
  <container> sh /scripts/db/verify-backup-restore.sh
```

- **Expected result:** `ok:` lines for each sampled table and
  `ok: backup/restore drill verified N migration(s) and all sampled tables`. The
  scratch database is removed.
- **Classification:** destructive only to the scratch database; the source is
  read-only.
- **Risks / state changes:** creates and drops the scratch database. It is not an
  off-site backup or PITR test.
- **Failure / recovery:** inspect the failing comparison; do not overwrite the
  source. If the scratch name is rejected, use the required prefix.
- **Verification:** `TESTED` locally on 2026-12-10 against disposable PostgreSQL
  16 Alpine with all 8 migrations.
- **Related:** [RUNBOOK-003](../operations/RUNBOOK-003-database-migration-and-restore-drill.md),
  [Geographic recovery](../deployment/GEOGRAPHIC-RECOVERY.md).

## Backend tests

Run from the repository root. The Windows host may have Application Control
policy that blocks SQLAlchemy compiled `.pyd` extensions; do not permanently
rename or patch host extension files to work around that policy. Use the Linux
CI runner or an approved Linux environment for database-backed verification.

### CMD-TEST-001 - Default backend suite

- **Purpose:** run unit/API/contract tests; opt-in PostgreSQL suites are skipped
  unless their switches are set.
- **Environment:** repository root, Python 3.11+ with development dependencies.
- **Prerequisites:** `uv` and locked dependencies installed; no real provider or
  production database required.
- **Command:**

```powershell
uv run pytest -q
```

- **Expected result:** all collected non-opt-in tests pass; skipped count is
  reported for opt-in database suites.
- **Classification:** automated test run; no intentional external state change.
- **Risks / state changes:** tests may create in-process fixtures; they must not
  use real customer data. A pass does not prove browser or database integration.
- **Failure / recovery:** inspect the first failure; do not deselect tests to
  obtain green output. Record the command, commit, environment and result.
- **Verification:** `TESTED` on 2026-12-06: `118 passed, 43 skipped` against the
  S3.1-S3.4 worktree plus remediation (now committed), in a Linux container
  because Windows Application Control blocked a SQLAlchemy extension at that
  time. The same suite passed in CI run `47622254409`. Historical
  2026-11-30 evidence remains `78 passed, 34 skipped`.
- **Related:** [QA-001](../quality/QA-001-test-strategy.md), [Local setup](README.md).

### CMD-TEST-002 - Backend lint

- **Purpose:** run Ruff over the API and repository tests.
- **Environment:** repository root, development dependencies.
- **Prerequisites:** `uv` environment available.
- **Command:**

```powershell
uv run ruff check apps/api tests
```

- **Expected result:** exit code `0`.
- **Classification:** static analysis; read-only.
- **Risks / state changes:** none.
- **Failure / recovery:** fix the reported issue; do not suppress rules globally
  without review.
- **Verification:** `TESTED` on 2026-12-06 with "All checks passed!" in the Linux
  verify container (cache redirected to `/tmp`). Historical runs on 2026-11-30
  through 2026-12-03 also passed.
- **Related:** [pyproject.toml](../../pyproject.toml).

### CMD-TEST-003 - Tenant RLS integration suite

- **Purpose:** exercise the migrated database as `opspilot_app` and verify
  tenant-scoped reads, cross-tenant denial, missing-context denial and
  transaction-local context cleanup.
- **Environment:** Linux/Docker runner or an approved host with a migrated,
  disposable PostgreSQL database; **not** the Windows host workaround.
- **Prerequisites:** `CMD-DB-001` through `CMD-DB-005` and `CMD-DB-007` applied
  to a disposable database; `DATABASE_URL` authenticates as `opspilot_app`;
  `DATABASE_URL` must not be an admin/superuser/`BYPASSRLS` role.
- **Command (PowerShell example; substitute a local-only URL):**

```powershell
$env:RUN_DATABASE_INTEGRATION = "1"
$env:DATABASE_URL = "postgresql+psycopg://opspilot_app:<APP_DB_PASSWORD>@localhost:5432/opspilot"
uv run pytest tests/test_database_rls.py -q
```

- **Expected result:** six tests pass for the current suite (includes inventory
  RLS); no synthetic rows remain after rollback.
- **Classification:** database integration and security-negative tests.
- **Risks / state changes:** opens transactions and attempts denied writes; uses
  synthetic UUIDs and rolls back. Do not point at a shared/production database.
- **Failure / recovery:** verify role identity (`current_user` must be
  `opspilot_app`), migration ledger and grants. A failure is evidence to
  investigate, not a reason to bypass RLS.
- **Verification:** `TESTED` on 2026-12-03: `6 passed` as `opspilot_app` against
  the migrated disposable E2E database after migration `0005`. Historical
  2026-11-30 evidence remains `5 passed` before inventory tables.
- **Related:** [QA-001](../quality/QA-001-test-strategy.md),
  [database tests](../../infra/db/README.md#executable-database-tests).

### CMD-TEST-004 - Identity/session database suite

- **Purpose:** start a disposable PostgreSQL container, provision roles, apply
  `0001`-`0004`, and exercise identity/session SQL and role boundaries.
- **Environment:** Linux/Docker or a host with a working Docker daemon and
  `postgres:16-alpine`; explicit opt-in.
- **Prerequisites:** Docker available; checked-in migrations and provisioning;
  no real provider credentials.
- **Command:**

```powershell
$env:RUN_IDENTITY_DATABASE_INTEGRATION = "1"
uv run pytest tests/test_identity_database.py -q
```

- **Expected result:** the suite passes; disposable containers are removed.
  The last reported result was `32 passed` on 2026-12-06.
- **Classification:** database integration, migration and security-boundary
  tests; starts containers.
- **Risks / state changes:** creates and removes disposable containers; does not
  modify a persistent database. Docker image/network availability is required.
- **Failure / recovery:** check Docker availability, image pull, port/container
  conflicts and container cleanup; do not convert the test to a persistent
  database to avoid failures.
- **Verification:** `TESTED` on 2026-12-06: `32 passed` on the Windows host with
  Docker. Historical 2026-11-30 evidence remains `29 passed`.
- **Related:** [Local setup](README.md), [QA-001](../quality/QA-001-test-strategy.md).

### CMD-TEST-007 - Inventory store/DB integration suite

- **Purpose:** exercise `InventoryStore` against a disposable, already migrated
  database (`0001`-`0005`) so real RLS and grants apply. The test does not start
  or remove the database; the caller supplies both connections.
- **Environment:** Linux/Docker or a host with a working PostgreSQL 16 and the
  checked-in migrations applied; explicit opt-in.
- **Prerequisites:** a disposable migrated database; `DATABASE_URL` for the
  `opspilot_app` runtime role and `INVENTORY_ADMIN_DATABASE_URL` for synthetic
  seeding; no real customer data.
- **Command:**

```powershell
$env:RUN_INVENTORY_DATABASE_INTEGRATION = "1"
$env:DATABASE_URL = "postgresql+psycopg://opspilot_app:...@127.0.0.1:5432/opspilot"
$env:INVENTORY_ADMIN_DATABASE_URL = "postgresql+psycopg://postgres:...@127.0.0.1:5432/opspilot"
uv run pytest tests/test_inventory_database.py -q
```

- **Expected result:** the three inventory store/DB tests pass; synthetic rows
  stay inside the supplied disposable database.
- **Classification:** database integration and tenant-isolation tests.
- **Risks / state changes:** writes synthetic organisations, memberships, sites,
  assets and audit rows into the supplied database. It must never target a
  persistent, shared or production database.
- **Failure / recovery:** check that roles and migrations are applied and that the
  runtime URL is not a superuser or `BYPASSRLS` role; do not bypass RLS or use an
  admin role for the store connection to make it pass.
- **Verification:** `TESTED` on 2026-12-06 and 2026-12-07: `5 passed` against a
  migrated disposable PostgreSQL, including the archived-site asset-restore
  guard and both serialisation directions. Also executed in CI run
  `47622254409`. Not independent review.
- **Related:** [Inventory design](../product/INVENTORY-CORE-DESIGN.md),
  [QA-001](../quality/QA-001-test-strategy.md).

## Frontend checks

Run from `apps/web`. The repository does not currently pin a Node.js version;
CI selects a version explicitly. Use `npm ci` for a lockfile-faithful install.

### CMD-TEST-005 - Web lint, typecheck, unit tests and build

- **Purpose:** verify the Next.js source, TypeScript contract, the proxy
  origin-policy unit tests and the production build.
- **Environment:** `apps/web`; Node.js/npm with `package-lock.json`.
- **Prerequisites:** `npm ci` completed; no `.env` secret required for these
  source checks.
- **Commands:**

```powershell
npm ci
npm run lint
npm run typecheck
npm run test:unit
npm run build
```

- **Expected result:** all commands exit `0`; the origin-policy unit suite
  reports `17 passed` and a build artifact is produced under `.next/`.
- **Classification:** static analysis, browser-free unit tests and production
  build; creates ignored `.next/` and test output.
- **Risks / state changes:** build writes ignored files. It does not prove
  browser behaviour, authenticated flow, accessibility, cookie handling or
  reverse-proxy behaviour.
- **Failure / recovery:** fix source/config errors and rerun. Stop a concurrently
  running development server if it collides with the build output; record that
  environment collision rather than treating it as a product result.
- **Verification:** `TESTED` on 2026-12-03 and re-run on 2026-12-08 and
  2026-12-09 on the Windows host: lint, typecheck, `17 passed` unit tests and
  build passed. Historical 2026-11-30, 2026-12-01 and 2026-12-02 evidence
  remains. The build result is not browser evidence.
- **Related:** [Local setup](README.md), [CI guide](../operations/CI.md).

### CMD-TEST-009 - Frontend dependency audit

- **Purpose:** detect known npm advisories in the locked frontend dependency
  tree and distinguish production from development-only exposure.
- **Environment:** `apps/web`; Node.js/npm with `package-lock.json` and network
  access to the npm registry.
- **Prerequisites:** `npm ci` completed from the committed lockfile. No secret
  is required.
- **Commands:**

```powershell
npm ci
npm audit
npm audit --omit=dev
npm ls cross-spawn minimatch --all
```

- **Expected result:** `npm ci` and both audits exit `0` with
  `found 0 vulnerabilities`. `npm ls` shows the resolved tooling versions and
  the dependency paths.
- **Classification:** read-only registry audit plus a lockfile-faithful install.
  It does not scan container images or the Python dependency tree.
- **Risks / state changes:** `npm ci` replaces `node_modules`; audits query the
  registry and are point-in-time. Do not use `npm audit fix --force` or add
  overrides solely to silence output.
- **Failure / recovery:** inspect the advisory, dependency path and whether the
  package is `dev` or production. Update within the parent's semver range where
  possible; otherwise document exposure, mitigation and the decision required.
- **Verification:** `TESTED` on 2026-12-09 on the Windows host. Before: 2
  findings (critical `cross-spawn@7.0.6`, low `minimatch@11.0.9`). A lockfile-only
  `npm update cross-spawn minimatch` resolved them to 7.1.2 and 11.0.12; after:
  0 findings, and `npm audit --omit=dev` also 0. CI run `48329141416` on
  `b70f98d` passed Backend, Frontend, Browser E2E and Nginx E2E. See the
  [security review package](../security/SECURITY-REVIEW-PACKAGE-R0.2A.md).
- **Related:** [CI guide](../operations/CI.md),
  [gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md).

## Browser E2E

### CMD-TEST-006 - Disposable browser E2E stack and Playwright suite

- **Purpose:** provision an isolated Docker network, PostgreSQL, roles,
  migrations and synthetic fixtures, start the OIDC stub and FastAPI in one
  container, run the Playwright/Chromium suite against the Next.js app, then
  remove the disposable resources.
- **Environment:** Windows host with Docker Desktop and Node.js/npm; Playwright
  Chromium installed under the user profile.
- **Prerequisites:** Docker engine running; `npm ci` completed in `apps/web`;
  ports `3000`, `8010`, `9000` and `55432` available.
- **Command:**

```powershell
powershell -ExecutionPolicy Bypass -File scripts/e2e/run-e2e.ps1
```

  Options: `-SkipRun` provisions and checks the stack without running
  Playwright; `-Keep` leaves the containers/network running for inspection.
- **Expected result:** the script reports the stack ready (7 roles, 5 migrations,
  inventory tables and fixtures verified), Playwright reports `43 passed, 1
  skipped` (29 auth/tenant + 14 inventory; `E2E-PROXY-002` skips unless
  `E2E_NGINX_PROXY=1`), including `E2E-ERROR-002` database-outage recovery, and
  cleanup removes the disposable network/containers. Raw artifacts are written
  under gitignored `apps/web/test-results/` and
  `apps/web/playwright-report/`; reviewed screenshots are retained under
  `docs/quality/evidence/s3.4/`.
- **Classification:** local browser integration test; creates disposable
  containers and synthetic data only.
- **Risks / state changes:** starts containers and a Next dev server; uses
  synthetic fixtures and local-only secrets. It must not point at a production
  database or a real identity provider. Do not commit raw traces, cookies,
  tokens or screenshots without sanitization.
- **Failure / recovery:** rerun with `-Keep`, inspect `docker logs
  opspilot-e2e-api` and `docker logs opspilot-e2e-db`, fix the stack, then rerun
  the cleanup path. Do not deselect failing tests to obtain green output.
- **Verification:** `TESTED` on 2026-12-06 locally and in CI run `47622254409`
  on commit `3860273`: `43 passed (1.9m)` (29 auth/tenant + 14 inventory,
  including `E2E-ERROR-002`). The runner uses a pinned
  `ghcr.io/astral-sh/uv:python3.13-bookworm-slim` image, real database readiness
  queries and container logs on failure. Implementation evidence only; not
  independent QA review.
- **Related:** [Browser E2E plan](../quality/BROWSER-E2E-PLAN.md),
  [gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md).

## Local reverse proxy

### CMD-PROXY-001 - Build, validate and run local Nginx

- **Purpose:** build the reviewed Nginx image, render the template with a
  gitignored self-signed certificate, validate `nginx -t` and run a loopback-only
  proxy on `8080`/`8443`.
- **Environment:** Windows host, PowerShell 5.1, Docker CLI, repository root.
- **Prerequisites:** Docker engine running; `scripts/proxy/generate-dev-cert.py`
  available with the project's `cryptography` dependency (the `.venv` interpreter
  is recommended); ports `8080` and `8443` free.
- **Command:**

```powershell
powershell -ExecutionPolicy Bypass -File scripts/proxy/run-nginx.ps1
```

  Use `-SkipRun` to build/validate only; `-Stop` to remove the local proxy
  container. The script does not modify existing PostgreSQL or API containers.
- **Expected result:** `nginx -t` passes; `http://127.0.0.1:8080/nginx-health` and
  `https://127.0.0.1:8443/nginx-health` return `200`; HTTP root redirects with
  `308`; `/api/v1/health/ready` returns `200` and `{"status":"ready"}`.
- **Classification:** local TLS/ingress integration; creates a container and
  gitignored certificate files.
- **Risks / state changes:** self-signed certificate is local-only and must never
  be used in production. A web-upstream `502` while Next.js is not running is
  expected. Do not commit certificates. The web process must set
  `OPSPILOT_PUBLIC_ORIGIN` and the API `PUBLIC_WEB_ORIGIN`/`TRUSTED_ORIGINS` to
  the public proxy origin (`https://localhost:8443`) or unsafe requests are
  rejected.
- **Failure / recovery:** inspect the script output and `docker logs
  opspilot-nginx`; verify port availability and certificate generation. Run with
  `-Stop` before retrying.
- **Verification:** `TESTED` on 2026-12-02 locally: image built, `nginx -t`
  passed, HTTP/HTTPS health and API readiness `200`, security headers present.
  Re-verified on 2026-12-08 with the public-origin write path (`CMD-TEST-008`).
  Committed in `aa74d2f`. Since 2026-12-09 a dedicated `Nginx E2E checks` CI job
  runs the same reverse-proxy gate through `scripts/ci/run-nginx-e2e.sh`.
- **Related:** [ADR-007](../architecture/ADR-007-nginx-reverse-proxy.md),
  [deployment architecture](../deployment/DEPLOYMENT-ARCHITECTURE.md).

### CMD-TEST-008 - Authenticated write through local Nginx (E2E-PROXY-002)

- **Purpose:** prove that an unsafe, authenticated request carrying the public
  browser `Origin` passes through Nginx and the Next.js proxy to FastAPI, while
  cross-site and Origin-less requests are still rejected.
- **Environment:** Windows host with Docker Desktop and Node.js; a disposable
  PostgreSQL container plus host-run (or containerised) OIDC stub, FastAPI and
  production Next.js server; local Nginx on `8443`.
- **Prerequisites:** the disposable database is provisioned and seeded
  (`CMD-TEST-006` stack); the API uses `PUBLIC_WEB_ORIGIN`/`TRUSTED_ORIGINS` and
  `OIDC_CALLBACK_URL` for `https://localhost:8443`; the web process uses
  `OPSPILOT_PUBLIC_ORIGIN=https://localhost:8443`; `CMD-PROXY-001` is running
  with the API upstream reachable.
- **Command:**

```powershell
$env:E2E_NGINX_PROXY = "1"
$env:E2E_BASE_URL = "https://localhost:8443"
$env:E2E_IGNORE_HTTPS_ERRORS = "1"
$env:E2E_DB_CONTAINER = "<disposable e2e database container>"
Set-Location apps/web
npm run test:e2e:nginx
```

- **Expected result:** `1 passed`. The test signs in through the OIDC stub,
  creates a site with the public `Origin` through Nginx (`201`), confirms the
  signed-in UI shows it, and confirms a foreign `Origin` and a missing `Origin`
  are both rejected with `403`.
- **Classification:** local browser/TLS/reverse-proxy integration test; synthetic
  data only.
- **Risks / state changes:** writes one synthetic site to the disposable
  database; uses the local self-signed certificate and `ignoreHTTPSErrors`.
  Never point it at a shared or production environment.
- **Failure / recovery:** confirm the web/API public-origin configuration, the
  Nginx upstreams and `docker logs opspilot-nginx`; a `403 CSRF_REJECTED` or
  `503 ORIGIN_NOT_CONFIGURED` indicates mismatched public origins. Do not weaken
  the origin check to make the test pass.
- **Verification:** `TESTED` on 2026-12-08 locally: `1 passed (5.9s)`; readiness
  through Nginx returned `200`, public-Origin logout returned `200`, and foreign
  or missing origins returned `403`. Re-run on 2026-12-09 by
  `bash scripts/ci/run-nginx-e2e.sh` (`1 passed (4.6s)`) together with Nginx
  configuration, security-header and missing/malformed-origin fail-closed
  checks. The same script runs in the `Nginx E2E checks` CI job, which passed in
  run `48282933591` on `81a6be9` and fails if the test is skipped.
- **Related:** [ADR-007](../architecture/ADR-007-nginx-reverse-proxy.md),
  [deployment architecture](../deployment/DEPLOYMENT-ARCHITECTURE.md),
  [gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md).

### CMD-TEST-010 - Nginx request-correlation and OIDC-start rate-limit gate

- **Purpose:** prove that Nginx replaces a client `X-Request-ID` with its own
  value that FastAPI echoes, and that the dedicated `/api/v1/auth/oidc/start`
  bucket admits its burst and then returns `429` without throttling other routes.
- **Environment:** Linux/Git Bash, Docker, Node.js and Playwright Chromium.
- **Prerequisites:** the same disposable stack as `CMD-TEST-008`; run via the
  full script so migrations and services are created and removed automatically.
- **Command:**

```bash
bash scripts/ci/run-nginx-e2e.sh
```

- **Expected result:** `ok: client X-Request-ID was replaced with <32 hex>`;
  `ok: OIDC start burst admitted 3 requests, then returned 429 ( 302 302 302 429
  429)` with the test container's `OIDC_START_RATE=1r/m` and
  `OIDC_START_BURST=2`; readiness and `/` still return `200`.
- **Classification:** integration/regression gate; synthetic and disposable.
- **Risks / state changes:** creates only `opspilot-nginx-e2e*` containers and
  removes them on exit. The limit is in-memory and per instance, so this does not
  prove a distributed limiter.
- **Failure / recovery:** inspect `docker logs opspilot-nginx-e2e-ratelimit` and
  the rendered `/etc/nginx/conf.d/opspilot.conf`; a `302` where `429` is expected
  means the exact location or zone did not render. Do not remove the limit to
  make the test pass.
- **Verification:** `TESTED` locally on 2026-12-10: `302 302 302 429 429`,
  request ID replaced with a generated 32-hex value, unrelated routes `200`.
- **Related:** [ADR-007](../architecture/ADR-007-nginx-reverse-proxy.md),
  [operational readiness](../operations/OPERATIONAL-READINESS.md).

## CI

### CMD-CI-001 - CI-equivalent checks

- **Purpose:** describe the checks the GitHub Actions workflow is intended to
  run.
- **Environment:** Ubuntu runner or WSL2 Ubuntu, Docker available.
- **Prerequisites:** locked Python dependencies via `uv.lock`; locked frontend
  dependencies via `package-lock.json`; PostgreSQL service for the RLS suite.
- **Commands (proposed workflow shape, not a one-line local script):**

```bash
uv sync --locked --extra dev
uv run ruff check apps/api tests
uv run pytest -q
RUN_DATABASE_INTEGRATION=1 RUN_IDENTITY_DATABASE_INTEGRATION=1 uv run pytest tests/test_database_rls.py tests/test_identity_database.py -q -rs
npm --prefix apps/web ci
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```

- **Expected result:** CI workflow completes successfully on a supported runner;
  database suites report no skips; it does not deploy or prove release readiness.
- **Classification:** automation proposal / new workflow. The first remote run
  is the evidence event.
- **Risks / state changes:** creates disposable CI databases/containers and
  build output; uses synthetic credentials only. It does not use production
  secrets.
- **Failure / recovery:** inspect the job log; fix the workflow or source. Do not
  skip a failing database suite to make the pipeline green.
- **Verification:** `TESTED` by CI run `46661290922` on commit `bfedb22`, where
  both the backend and frontend jobs passed, and by run `47622254409` on
  `3860273`, where all three jobs passed. Each run is evidence only for its own
  commit. See [CI.md](../operations/CI.md) for the workflow and its limitations.
- **Related:** [CI.md](../operations/CI.md), [QA-001](../quality/QA-001-test-strategy.md).

## Operational runbooks

These procedures are intentionally linked rather than duplicated here:

- [RUNBOOK-001 - First administrator provisioning](../operations/RUNBOOK-001-first-administrator-provisioning.md):
  controlled administrative ceremony; currently limited by the absence of
  platform-administrator authority.
- [RUNBOOK-002 - Legacy account reconciliation](../operations/RUNBOOK-002-legacy-account-reconciliation.md):
  dry-run/apply procedure with explicit trusted mapping; never links by email.

Both are local/non-production procedures and are not release approvals.
