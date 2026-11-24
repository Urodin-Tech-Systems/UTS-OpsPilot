# Local setup

## Prerequisites

- Node.js and npm for the Next.js application. The repository does not pin a Node.js version.
- Python 3.11 or later for the FastAPI application.
- Docker Compose for local PostgreSQL.

## Configure local environment

From the repository root, create the ignored local environment file:

```powershell
Copy-Item .env.example .env
```

The example uses database `opspilot`, migration/admin role `opspilot`, and port `5432`. Before starting PostgreSQL, replace the two password placeholders with distinct random local values, then set the `DATABASE_URL` password to the same value as `APP_DB_PASSWORD`. Use URL-safe alphanumeric passwords or URL-encode reserved characters. The runtime connection uses `opspilot_app`; PostgreSQL requires both `POSTGRES_PASSWORD` and `APP_DB_PASSWORD` to be explicitly set. `APP_DEBUG` defaults to false. Compose reads its `POSTGRES_*` and `APP_DB_PASSWORD` settings from `.env`. The API reads `APP_NAME`, `APP_ENV`, `APP_DEBUG`, `API_V1_PREFIX`, `LOG_LEVEL`, and `DATABASE_URL`; its settings load `.env` relative to the process working directory. Start the API from the repository root so it reads the root file.

Use synthetic data and local-only credentials. Do not use the example password outside local development.

## Start PostgreSQL and apply the schema

From the repository root, start the PostgreSQL 16 Alpine service:

```powershell
docker compose up -d db
```

Compose binds the database port to loopback, persists database files in a named volume, and checks readiness with `pg_isready`. Apply both checked-in migrations explicitly as the admin role; container startup does not apply them automatically:

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0001_organisation_members.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0002_runtime_role_privileges.sql
```

The API must use the `opspilot_app` runtime role from `DATABASE_URL`, never the migration/admin role. The PostgreSQL initialization script creates that role only when the data directory is first initialized. See [database setup](../../infra/db/README.md) before using an existing volume.

If you override the database or user, use the corresponding values in the migration command. Stop the service while retaining its volume with:

```powershell
docker compose stop db
```

## Install and run the API

From the repository root, install the API and development dependencies into the active Python environment:

```powershell
python -m pip install -e ".[dev]"
```

Start the API from the repository root:

```powershell
python -m uvicorn opspilot_api.main:app --app-dir apps/api --reload
```

The API health routes are:

- `GET /api/v1/health/live` — reports process liveness without checking PostgreSQL.
- `GET /api/v1/health/ready` — checks PostgreSQL; responds with HTTP 503 when the database is unavailable.
- `/docs` — FastAPI's generated API documentation.

## Install and run the web application

In a separate terminal, install the locked frontend dependencies and start Next.js:

```powershell
Set-Location apps/web
npm ci
npm run dev
```

The development server prints its local URL when it starts. To check the frontend source, run from `apps/web`:

```powershell
npm run lint
npm run typecheck
```

These commands are defined by `apps/web/package.json`. The current foundation checks completed successfully: `npm run lint`, `npm run typecheck`, and `npm run build`. Browser-level UI checks have not been run. `npm start` serves a production build locally; production deployment configuration is outside this setup guide.

## Web-to-API readiness and CORS

The web UI calls its same-origin route `GET /api/v1/health/ready`. The Next.js route forwards the request server-side to FastAPI at `http://localhost:8000` by default. Set `OPSPILOT_API_BASE_URL` in the Next.js server environment when the API uses another origin. The route has an eight-second upstream timeout and maps an unreachable API or unexpected response to HTTP 503 with `{"status":"unavailable","reason":"api_unreachable"}`.

The browser calls the web origin, so this readiness flow does not require browser cross-origin access to FastAPI. The FastAPI application has no CORS middleware configured in the current source. If a future browser client calls FastAPI directly from another origin, configure and verify CORS before relying on that flow.

## Current scope and verification

This is an application foundation. By MD direction, authentication, session, application RBAC, and organization workflows are Release 0.2 scope. The database schema and row-level security (RLS) remain Release 0.1 scope. Schema/RLS alone do not provide authentication or user-facing organization workflows. Use synthetic data only.

The following checks have been reported as completed:

- Migrations `0001` and `0002` applied successfully to both the available database and a fresh disposable PostgreSQL 16 Alpine container using tmpfs storage. The disposable run recorded both migration versions, confirmed `opspilot_app` has neither superuser nor `BYPASSRLS` privileges, and confirmed RLS and FORCE RLS on all three tenant tables; the disposable container was removed afterward.
- Synthetic organization, member, and audit rows written through `opspilot_app` survived a primary database stop/start and were readable afterward (one row in each table). The runtime role's attempted `audit_events` deletion was denied because it has no DELETE grant; local admin cleanup removed only those synthetic rows, and the final counts were zero in all three tables. This demonstrates database row persistence across this restart, not application organization workflows.
- Live API liveness and readiness checks, including database outage and recovery behavior. Liveness remained available while the database was down; readiness returned unavailable and recovered when the database returned.
- The same-origin web readiness proxy, including its healthy response. Browser UI inspection was blocked by URL policy, so visual rendering, interaction, and browser-side failure/recovery presentation are not verified.
- Python suite: **18 passed**, with one Starlette deprecation warning. Ruff and `compileall` passed.
- Web `npm run lint`, `npm run typecheck`, and `npm run build` passed. The build emitted webpack cache warnings. `npm audit` reported **0 vulnerabilities**.

Authentication/session/RBAC and organization workflows are deferred to Release 0.2; their absence is not evidence that they were tested. These results do not constitute release approval.
