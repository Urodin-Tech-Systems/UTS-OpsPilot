# Continuous integration

- **Status:** Workflow added on 2026-12-01. CI run `46661290922` on commit
  `bfedb22` passed `Backend checks` and `Frontend checks`. On 2026-12-06 the
  backend job gained the Inventory Core database suite and a third
  `Browser E2E checks` job was added. Run
  [`47622254409`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/47622254409)
  on commit `3860273` (`release/0.2a-verification`) passed all three jobs:
  backend 65s, frontend 42s, browser job 2m50s with `43 passed (1.9m)`. Later
  release-branch commits also passed all three jobs on 2026-12-08: run
  `48013688271` on `3a2af77`, run `48066871011` on `52cb553` and run
  [`48067488238`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48067488238)
  on `b0b091a`. Run
  [`48270423502`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48270423502)
  on `1849319` passed all three jobs on 2026-12-09, including the new frontend
  unit step. A fourth `Nginx E2E checks` job was added on 2026-12-09; run
  [`48282933591`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48282933591)
  on `81a6be9` passed all four jobs (backend 70s, frontend 46s, browser 3m06s,
  Nginx 1m22s). A manual frontend `npm audit` on 2026-12-09 resolved the two
  recorded development-tooling findings (`cross-spawn`, `minimatch`) to zero;
  no automated audit gate was approved at that time. Run
  [`48329141416`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48329141416)
  on `b70f98d` passed all four jobs with the updated lockfile. Branch protection,
  required checks and review settings remain open.
- **2026-12-10 release controls:** the workflow now also runs on
  `release/**` pushes and `workflow_dispatch`, checks committed whitespace,
  applies migrations through `scripts/db/apply-migrations.sh` (with a
  `--check` ledger verification) instead of a hardcoded list, runs the
  `scripts/db/verify-backup-restore.sh` drill, and runs both `npm audit` modes in
  the frontend job. The Nginx job additionally proves `X-Request-ID`
  replacement and the dedicated `/api/v1/auth/oidc/start` rate limit.
- **2026-12-11 hardening:** run `48534242970` on `ae334b2` failed the Backend
  restore-drill step (runner PostgreSQL 18 client against the pinned 16 server)
  and the Browser Chromium-install step (apt package-list miss). The database
  steps now run from `postgres:16-alpine` on the host network and Chromium
  installation retries after `apt-get update`. The Backend job also runs
  `pip-audit==2.10.1` against the locked Python export and
  `rhysd/actionlint:1.7.12` on the workflow itself. The Nginx gate now fails if
  either access log contains a sentinel query string. These additions initially
  had local evidence only. **Closure:** run
  [`48827861035`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48827861035)
  on `9451a81` failed both containerized provisioning steps (psql exit code 3;
  only `PG*` variables were forwarded into the client container, while
  provisioning reads `APP_DB_PASSWORD`/`AUTH_DB_PASSWORD`/`POSTGRES_DB` via
  `\getenv`). Fix `b75dbdc` forwards all three variables and asserts the
  forwarding in the project contracts; run
  [`48830189684`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48830189684)
  on `b75dbdc` passed all four jobs (Backend 62s, Frontend 45s, Nginx 1m47s,
  Browser 3m14s). Duplicate push/PR runs for the same SHA were cancelled by
  the branch concurrency group.
  Run
  [`48832809456`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48832809456)
  on `25063da` subsequently passed all four jobs. The 2026-12-11 FCC-review
  hardening commits after `25063da` (fail-closed nonce/loopback/proxy fixes,
  migration `0008`, strengthened runner/drill/provisioning, and a browser-job
  assertion that no test passed only on retry) initially failed run
  `48845344839` at `28b3456` (restore-drill shell quoting; the Nginx job's
  Chromium install blocked by the runner's unrelated Microsoft apt source
  returning HTTP 403). Repairs `17c6e35` (drill quoting) and `48ddd29`
  (Nginx job disables that apt source) were verified by run
  [`48858535393`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48858535393)
  on `48ddd29`, which passed all four jobs; see the FCC addendum in the
  release gate register. A passing run is CI execution evidence only and
  closes no independent review or governance gate. Branch protection and
  required checks remain administrator/MD decisions and are not configured by
  this document.
- **File:** [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)
- **Scope:** checks only. The workflow does not deploy, publish, migrate a
  persistent database or request production secrets. All databases, credentials
  and identities are disposable or synthetic.

## Purpose

The initial CI foundation provides repeatable evidence for the checks that can
run without a browser or a real identity provider:

- Compose configuration parses.
- Backend lint and the default unit/API/contract suite pass.
- The tenant RLS suite runs against a provisioned disposable PostgreSQL service.
- The identity/session database suite runs against its own disposable
  PostgreSQL container.
- The Inventory Core store/database suite runs as the runtime role with a
  separate administrative seeding connection.
- Frontend lint, TypeScript checking, the route/helper unit suite and production
  build pass.
- The browser E2E suite runs against a disposable PostgreSQL instance, the
  deterministic OIDC stub, FastAPI and Next dev.
- The Nginx integration suite runs `E2E-PROXY-002` through the reviewed reverse
  proxy, including configuration validation and fail-closed origin checks.

It deliberately does **not** close Release 0.2A gates by itself. See the
[gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md) and
[QA-001](../quality/QA-001-test-strategy.md).

## Triggers and permissions

- Runs on pushes to `main` and `release/**`, on pull requests targeting `main`,
  and on manual `workflow_dispatch`.
- Uses `permissions: contents: read`; no write token is requested.
- Uses a concurrency group keyed by pull-request head branch or pushed ref, so a
  push and pull request for the same branch share one run.
- Uses Ubuntu GitHub-hosted runners.

Branch protection, required checks, review requirements and secret scanning are
repository settings, not part of `ci.yml`. They must be configured and verified
by a repository administrator.

## Jobs

### Backend checks

Environment: `ubuntu-latest`, Python 3.13, `uv` with cache, Docker available.

Steps:

1. Check out the repository with full history and verify committed whitespace
   with `git diff --check` against the pull-request base or pushed commit
   (falling back to the parent commit, then `git show --check` for a root
   commit). Full history is required because a shallow pull-request checkout
   does not contain the base commit.
2. Lint the workflow itself with `rhysd/actionlint:1.7.12`, so a malformed
   expression or shell fragment fails before any job runs.
3. Install Python and `uv`.
4. Validate `compose.yaml` with `docker compose --env-file .env.example config
   --quiet`.
5. Install locked Python dependencies with `uv sync --locked --extra dev`.
6. Run `uv run ruff check apps/api tests`.
7. Export the locked dependencies (`uv export --locked --no-hashes
   --no-emit-project`) and audit them with pinned `pip-audit==2.10.1`. A known
   vulnerability fails the job. The export excludes the workspace package so it
   is not audited as an installed dependency.
8. Run the default suite with `uv run pytest -q`. Opt-in database suites are
   skipped at this point.
9. Run the disposable-database steps from a `postgres:16-alpine` container on
   the host network so the client major always matches the pinned server major.
   The runner's Ubuntu image ships a newer `postgresql-client` (PostgreSQL 18 on
   the 2026-12-10 image), and a newer `pg_dump` writes settings such as
   `SET transaction_timeout = 0` that a 16 server rejects.
10. Provision the disposable PostgreSQL service with
    `infra/db/provision/10_provision_roles.sql`.
11. Apply every checked-in migration with `scripts/db/apply-migrations.sh`, then
    run `--check` to prove each recorded version has a checked-in file.
12. Run `scripts/db/verify-backup-restore.sh` against a scratch
    `opspilot_restore_drill_ci` database: `pg_dump`, `pg_restore
    --exit-on-error`, ledger/row-count comparison and RLS/function presence
    checks. The drill now refuses to start if the `pg_dump`/`pg_restore` major
    does not equal the server major, so client drift fails with an actionable
    message instead of a mid-restore error.
13. Run `tests/test_database_rls.py`, `tests/test_identity_database.py` and
    `tests/test_inventory_database.py` with the integration switches enabled. The
    identity suite starts and removes its own disposable PostgreSQL container. The
    inventory suite uses `INVENTORY_ADMIN_DATABASE_URL` only for synthetic
    seeding. The step fails if any suite reports a skipped test, so an
    unavailable Docker daemon or missing admin URL cannot silently turn the
    database gate green.

The PostgreSQL service uses synthetic CI-only credentials committed in the
workflow. They are not production secrets and grant access only to the
ephemeral service. The workflow does not read repository secrets.

### Frontend checks

Environment: `ubuntu-latest`, Node.js 22 with npm cache.

Steps:

1. Check out the repository.
2. Install Node.js and restore the npm cache.
3. Run `npm ci` in `apps/web`.
4. Run `npm audit --audit-level=low` and `npm audit --omit=dev
   --audit-level=low`; any reported advisory fails the job. This is a lockfile
   check, not an approved SCA or container-scanning policy.
5. Run `npm run lint`.
6. Run `npm run typecheck`.
7. Run `npm run test:unit` (Playwright-driven route/helper unit tests; no browser).
8. Run `npm run build` with Next.js telemetry disabled.

### Browser E2E checks

Environment: `ubuntu-latest`, Python 3.13 with `uv`, Node.js 22, Docker and
Chromium. Added on 2026-12-06 and executed by run `47622254409` on commit
`3860273`: `43 passed (1.9m)` in a 2m50s job, including the database-outage
scenario.

Steps:

1. Check out the repository and install locked Python/frontend dependencies.
2. Install Chromium with `npx playwright install --with-deps chromium`, retrying
   up to three times after refreshing the apt package lists. `--with-deps`
   shells out to apt and GitHub-hosted runners can hand out stale or partially
   refreshed lists; the 2026-12-10 run failed once with `Unable to locate
   package` for font packages while the same step passed in the parallel Nginx
   job.
3. Start a named disposable `postgres:16-alpine` container
   (`opspilot-e2e-db`) on `127.0.0.1:5432`.
4. Provision roles, apply every checked-in migration through
   `scripts/db/apply-migrations.sh` and seed `tests/e2e/fixtures.sql`, all from a
   `postgres:16-alpine` client container on the host network.
5. Start the deterministic OIDC stub on `:9000` and FastAPI on `:8000`; wait for
   `/health` and `/api/v1/health/ready`.
6. Run `npx playwright test` from `apps/web`. Playwright starts Next dev on
   `:3000`; the test suite resets synthetic rows before each test.
7. Upload `apps/web/test-results` for seven days on every outcome.

The outage scenario (`E2E-ERROR-002`) stops and restarts the named database
container through the Docker CLI, which is why the job uses a plain container
rather than a GitHub service container. The container and its data are removed
with the runner at job end.

### Nginx E2E checks

Environment: `ubuntu-latest`, Python 3.13 with `uv`, Node.js 22, Docker and
Chromium. Added on 2026-12-09. The job deliberately runs in its own runner so it
can use different public-origin configuration from the direct browser job.

Steps:

1. Check out the repository and install locked Python/frontend dependencies.
2. Install Chromium with the same retrying `npx playwright install --with-deps
   chromium` step as the browser job.
3. Run `bash scripts/ci/run-nginx-e2e.sh`.
4. Upload `apps/web/test-results` for seven days on every outcome.

The script is self-contained and creates only `opspilot-nginx-e2e*` resources:
a disposable PostgreSQL container on `127.0.0.1:55434`, FastAPI and the
deterministic OIDC stub, a production `next start` server, the local-only
certificate and Nginx containers. It:

- validates the rendered configuration with `nginx -t` and proves a missing
  required certificate fails visibly;
- checks the HTTP health endpoint, the `308` HTTPS redirect, HTTPS health and
  API readiness, the baseline security headers and that `Server` carries no
  version;
- sends a client-supplied `X-Request-ID` and proves Nginx replaces it with its
  own 32-hex id that FastAPI echoes and logs;
- sends a query-string sentinel to a logged route and proves neither the Nginx
  access log nor the FastAPI log contains it, while the path-only API record and
  the probe's request ID are present;
- runs `E2E-PROXY-002` through Nginx: a public-Origin authenticated write
  returns `201`, the session cookie keeps its attributes, and foreign, missing,
  internal-bind, forwarded-header-spoofed and cross-site-fetch requests return
  `403`; it inspects Playwright's JSON result and fails if the test was skipped;
- starts a second Nginx container with `OIDC_START_RATE=1r/m` and
  `OIDC_START_BURST=2`, proves three immediate `GET /api/v1/auth/oidc/start`
  calls pass and the next two return `429`, and proves health/readiness and the
  UI are not throttled by that bucket;
- starts Nginx-fronted Next servers with missing and malformed
  `OPSPILOT_PUBLIC_ORIGIN` and proves they fail closed with
  `503 ORIGIN_NOT_CONFIGURED`.

All credentials, users, certificates and data are synthetic and disposable. The
job removes its containers and processes on exit and does not touch any
pre-existing container. Run `48282933591` on `81a6be9` passed this job in 1m22s.
The 2026-12-11 local run passed every check, including the new log-exclusion
assertions; the CI run for that commit is pending.

## What is intentionally absent

- **CI browser evidence exists, independent acceptance does not.** Run
  `47622254409` on `3860273` executed the Playwright suite in CI: `43 passed`
  (29 auth/tenant + 14 inventory), including `E2E-ERROR-002`. QA has not
  accepted it as release evidence. See the
  [browser E2E plan](../quality/BROWSER-E2E-PLAN.md).
- **No deployment or release job.** Hosting, production proxy deployment and
  production identity decisions remain open. Migrations run only against
  disposable databases; the workflow has no persistent-database migration step.
- **No production database or real identity provider.** All CI database work is
  disposable.
- **The audit gates are not an approved SCA policy.** `npm audit` runs on every
  frontend build against the lockfile and `pip-audit` runs on the locked Python
  export, but no production dependency, container-image or SBOM scanning policy
  is approved. A zero result is point-in-time.
- **No sanitized release evidence package.** The browser job uploads raw
  `test-results` for short-term debugging only; QA has not accepted it as release
  evidence.
- **No claim that CI results equal independent review.** Security, Database,
  Backend/API and QA review remain separate.

## Local parity

On an Ubuntu host or WSL2 Ubuntu with Docker:

```bash
uv sync --locked --extra dev
uv run ruff check apps/api tests
uv run pytest -q
docker compose --env-file .env.example config --quiet
```

For the database suites, use a disposable migrated database as described in
[`CMD-TEST-003`](../setup/COMMAND-CATALOGUE.md#cmd-test-003---tenant-rls-integration-suite)
and
[`CMD-TEST-004`](../setup/COMMAND-CATALOGUE.md#cmd-test-004---identitysession-database-suite).
The CI job provisions its own service and does not reuse a developer database.

For the local browser suite, use
[`CMD-TEST-006`](../setup/COMMAND-CATALOGUE.md#cmd-test-006---disposable-browser-e2e-stack-and-playwright-suite).
It runs the same Playwright suite locally that the CI `Browser E2E checks` job
runs on Ubuntu.

For the Nginx integration gate, `bash scripts/ci/run-nginx-e2e.sh` is the same
script the `Nginx E2E checks` job runs. It requires Docker, Node.js, the locked
frontend dependencies and Playwright Chromium, and it removes its disposable
resources on exit.

For the frontend dependency audit, use
[`CMD-TEST-009`](../setup/COMMAND-CATALOGUE.md#cmd-test-009---frontend-dependency-audit).
It runs `npm ci`, the full audit and the production-only audit from `apps/web`;
the `Frontend checks` job now runs both audit modes.

For migration and recovery, use [`RUNBOOK-003`](RUNBOOK-003-database-migration-and-restore-drill.md).
`scripts/db/apply-migrations.sh` applies only missing, checked-in migrations and
`--check` fails if the ledger and files disagree; `scripts/db/verify-backup-restore.sh`
performs a disposable logical dump/restore drill.

On the Windows host, Application Control may block SQLAlchemy compiled `.pyd`
extensions. Do not rename or patch installed extension files and do not convert
database tests into skips to avoid the policy. Use the Linux runner or an
approved Linux environment.

## Failure handling

- A failing lint, typecheck, build or test is a real result. Do not add broad
  ignores or skip markers to obtain a green pipeline without review.
- If the PostgreSQL service is not ready, inspect the service health log. The
  workflow uses `pg_isready` health checks and a disposable service.
- If role provisioning or migration fails, inspect the first failing SQL
  statement and the migration preconditions. Do not edit migrations to force a
  rerun.
- If the identity suite fails to start containers, check Docker availability,
  image pull and cleanup. The suite is designed to use disposable containers.
- Any workflow change that affects what is tested must update this document and
  the command catalogue.

## Required follow-up

1. Record the workflow URL for run `47622254409`, which verified commit
   `3860273`, and keep the older `46661290922` result scoped to `bfedb22`.
2. Decide and configure required checks/branch protection in GitHub.
3. Treat the `Browser E2E checks` job as CI-verified for `3860273`; rerun it for
   any later code change.
4. Add a sanitized evidence-retention decision before treating CI logs or local
   browser artifacts as release evidence.
5. Revisit the Node.js version policy; the repository does not currently pin a
   version, while CI uses Node.js 22.
6. Keep G-20 open for independent Security/Operations review and production
   hosting/TLS decisions; the first successful `Nginx E2E checks` run is
   `48282933591` on `81a6be9`.
7. Record the CI run for the 2026-12-10 release-control addendum in the
   [gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md) once it
   completes, and keep branch protection/required checks open until an
   administrator configures them.
8. Decide the production retention period, cleanup schedule and rate-limit
   values with measured load; the defaults are engineering proposals, not
   approved operations parameters.
