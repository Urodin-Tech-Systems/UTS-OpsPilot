# Continuous integration

- **Status:** Workflow added on 2026-12-01. **No remote GitHub Actions run has
  been recorded yet.** The workflow is `UNVERIFIED` until its first run.
- **File:** [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)
- **Scope:** checks only. The workflow does not deploy, publish, migrate a
  persistent database, request production secrets or run browser E2E.

## Purpose

The initial CI foundation provides repeatable evidence for the checks that can
run without a browser or a real identity provider:

- Compose configuration parses.
- Backend lint and the default unit/API/contract suite pass.
- The tenant RLS suite runs against a provisioned disposable PostgreSQL service.
- The identity/session database suite runs against its own disposable
  PostgreSQL container.
- Frontend lint, TypeScript checking and production build pass.

It deliberately does **not** close Release 0.2A gates by itself. See the
[gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md) and
[QA-001](../quality/QA-001-test-strategy.md).

## Triggers and permissions

- Runs on pushes to `main` and pull requests targeting `main`.
- Uses `permissions: contents: read`; no write token is requested.
- Uses a concurrency group to cancel superseded runs for the same workflow/ref.
- Uses Ubuntu GitHub-hosted runners.

Branch protection, required checks, review requirements and secret scanning are
repository settings, not part of `ci.yml`. They must be configured and verified
by a repository administrator.

## Jobs

### Backend checks

Environment: `ubuntu-latest`, Python 3.13, `uv` with cache, Docker available.

Steps:

1. Check out the repository.
2. Install Python and `uv`.
3. Validate `compose.yaml` with `docker compose --env-file .env.example config
   --quiet`.
4. Install locked Python dependencies with `uv sync --locked --extra dev`.
5. Run `uv run ruff check apps/api tests`.
6. Run the default suite with `uv run pytest -q`. Opt-in database suites are
   skipped at this point.
7. Install `postgresql-client`.
8. Provision the disposable PostgreSQL service with
   `infra/db/provision/10_provision_roles.sql`.
9. Apply migrations `0001`-`0004` in order.
10. Run `tests/test_database_rls.py` and `tests/test_identity_database.py` with
    both integration switches enabled. The identity suite starts and removes its
    own disposable PostgreSQL container. The step fails if either suite reports
    a skipped test, so an unavailable Docker daemon cannot silently turn the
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
4. Run `npm run lint`.
5. Run `npm run typecheck`.
6. Run `npm run build` with Next.js telemetry disabled.

## What is intentionally absent

- **No browser E2E.** The harness, deterministic OIDC fixture and browser
  scenarios are not implemented. See the
  [browser E2E plan](../quality/BROWSER-E2E-PLAN.md).
- **No deployment or release job.** Hosting, proxy, migration runner and
  production identity decisions remain open.
- **No production database or real identity provider.** All CI database work is
  disposable.
- **No `npm audit` gate.** The last recorded audit result is historical; a
  dependency audit policy has not been approved for CI.
- **No test artifacts.** Logs are available in the GitHub Actions run; a
  sanitized evidence artifact policy is still a QA decision.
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

1. Record the first successful remote run with its commit, workflow URL and
   result. Until then, the workflow remains `UNVERIFIED`.
2. Decide and configure required checks/branch protection in GitHub.
3. Add browser E2E only after the harness and deterministic provider fixture
   exist and have passed locally.
4. Add a sanitized evidence-retention decision before treating CI logs as
   release evidence.
5. Revisit the Node.js version policy; the repository does not currently pin a
   version, while CI uses Node.js 22.
