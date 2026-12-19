# Local development setup

This guide is for a developer workstation. Use synthetic data and local-only credentials. The commands below do not configure a production deployment.

## Prerequisites

- Windows 11 with PowerShell.
- Docker Desktop with the Linux engine running.
- Python 3.11 or later and the repository's supported `uv` tooling.
- Node.js 20 or later and npm.
- Git.

If Docker Desktop is not running, Docker commands will fail. Do not try to fix that by deleting Docker data or volumes.

## 1. Get the project ready

From the repository root:

```powershell
Copy-Item .env.example .env
```

Edit the ignored `.env` file and set distinct local values for the database passwords and connection URLs. Do not commit `.env`. Keep all secrets out of screenshots, logs and command output.

## 2. Start PostgreSQL and apply migrations

Start the local database:

```powershell
docker compose up -d db
docker compose ps db
```

The database container does not automatically apply application migrations. Use the checked-in forward-only migration runner after setting the standard `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD` and `PGDATABASE` variables for the local migration/admin role. The runner applies missing migrations in order and checks the migration ledger:

```sh
sh scripts/db/apply-migrations.sh --check
sh scripts/db/apply-migrations.sh
```

For PowerShell, run these commands in Git Bash or WSL from the repository root after exporting the matching `PG*` variables. Do not copy an old list of migration filenames from an earlier milestone document. See [database roles and migrations](../../infra/db/README.md) and [RUNBOOK-003](../operations/RUNBOOK-003-database-migration-and-restore-drill.md).

## 3. Install and run the API

From the repository root:

```powershell
uv sync --locked --extra dev
uv run uvicorn opspilot_api.main:app --app-dir apps/api --reload
```

The API exposes:

- `GET /api/v1/health/live` — process liveness.
- `GET /api/v1/health/ready` — database-aware readiness.
- `/docs` — FastAPI's generated API documentation.

## 4. Run the web application

In a second terminal:

```powershell
Set-Location apps/web
npm ci
npm run dev
```

The web application uses the same-origin API proxy. Set `OPSPILOT_API_BASE_URL` in the web environment when FastAPI is not running at the default local origin.

## 5. Configure OIDC for local use

OIDC login is disabled until the required trusted issuer and client settings are supplied. The real Keycloak demo configuration is documented under [Demo](../demo/DEMO-ENVIRONMENT.md). Never reuse demo credentials in another environment.

## 6. Run checks

From the repository root:

```powershell
uv run ruff check apps/api tests
uv run pytest -q
```

From `apps/web`:

```powershell
npm run lint
npm run typecheck
npm run test:unit
npm run build
```

PostgreSQL integration tests and Playwright E2E require disposable test services. Follow [CI](../operations/CI.md). Do not run destructive tests against the persistent demo database.

## Safe shutdown

Stop services without removing persistent volumes:

```powershell
docker compose stop
```

Do not use `docker compose down -v` unless you have explicitly identified the volumes, confirmed they contain no data that must be retained, and have an approved reason to remove them.
