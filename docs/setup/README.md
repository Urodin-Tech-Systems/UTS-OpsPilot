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

The example uses database `opspilot`, migration/admin role `opspilot`, and port `5432`. Before starting PostgreSQL, replace the three password placeholders with distinct random local values, then set the `DATABASE_URL` password to the same value as `APP_DB_PASSWORD` and the `AUTH_DATABASE_URL` password to the same value as `AUTH_DB_PASSWORD`. Use URL-safe alphanumeric passwords or URL-encode reserved characters. The tenant runtime connection uses `opspilot_app`; the auth boundary uses `opspilot_auth_login`; PostgreSQL requires `POSTGRES_PASSWORD`, `APP_DB_PASSWORD`, and `AUTH_DB_PASSWORD` to be explicitly set. `APP_DEBUG` defaults to false. Compose reads its `POSTGRES_*`, `APP_DB_PASSWORD`, and `AUTH_DB_PASSWORD` settings from `.env`. The API reads `APP_NAME`, `APP_ENV`, `APP_DEBUG`, `API_V1_PREFIX`, `LOG_LEVEL`, `DATABASE_URL`, and `AUTH_DATABASE_URL`; its settings load `.env` relative to the process working directory. Start the API from the repository root so it reads the root file.

Use synthetic data and local-only credentials. Do not use the example password outside local development.

## Start PostgreSQL and apply the schema

From the repository root, start the PostgreSQL 16 Alpine service:

```powershell
docker compose up -d db
```

Compose binds the database port to loopback, persists database files in a named volume, and checks readiness with `pg_isready`. Apply the checked-in migrations explicitly as the admin role, in order; container startup does not apply them automatically:

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0001_organisation_members.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0002_runtime_role_privileges.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0003_identity_session_foundation.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0004_oidc_transaction_store.sql
```

The API must use the `opspilot_app` runtime role from `DATABASE_URL` and the `opspilot_auth_login` role from `AUTH_DATABASE_URL`, never the migration/admin role. The PostgreSQL initialization script creates the runtime, auth, function-owner, and migrator roles only when the data directory is first initialized. See [database setup](../../infra/db/README.md) before using an existing volume; the idempotent provisioning script can be run manually on an existing volume.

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

## Configure OIDC login (optional)

OIDC login stays disabled until `OIDC_ISSUER`, `OIDC_CLIENT_ID`,
`OIDC_CLIENT_SECRET`, and `OIDC_CALLBACK_URL` are all set. The API then derives
the discovery document from the issuer (or uses `OIDC_DISCOVERY_URL`), accepts
only asymmetric ID-token algorithms, and validates the issuer, audience,
signature, expiry, nonce, and authorized party. No provider is selected or
deployed by this repository.

Required server settings:

| Variable | Purpose |
|---|---|
| `OIDC_ISSUER` | Exact trusted issuer URL, without a trailing slash. |
| `OIDC_CLIENT_ID` | Registered OIDC client identifier. |
| `OIDC_CLIENT_SECRET` | Registered client secret; never commit a real value. |
| `OIDC_CALLBACK_URL` | Exact registered callback, normally `http://localhost:3000/api/v1/auth/oidc/callback` through the Next.js proxy. |
| `OIDC_SCOPES` | Space-separated scopes; must include `openid`. |
| `OIDC_STATE_SECRET` | At least 32 random bytes; encrypts the short-lived PKCE verifier. |
| `SESSION_CSRF_SECRET` | At least 32 random bytes; derives the session-bound CSRF token. |
| `SESSION_COOKIE_SECURE` | `true` outside local HTTP development. Local HTTP login requires `false`. |
| `SESSION_COOKIE_SAMESITE` | `lax` is compatible with the top-level OIDC callback. |
| `PUBLIC_WEB_ORIGIN` | Exact browser origin allowed to submit unsafe requests. |

For a local HTTP browser flow, set `SESSION_COOKIE_SECURE=false`; production
configuration rejects that value. Production also requires a `__Host-` cookie
name, `Secure`, and HTTPS OIDC endpoints.

The automated tests do not need a real provider. `apps/api/tests/test_oidc.py`
starts a controlled in-process issuer with `httpx.MockTransport`; it signs ID
tokens with generated keys, serves discovery and JWKS, and exercises signature,
issuer, audience, expiry, nonce, algorithm, and key-rotation failures.
`apps/api/tests/test_auth_api.py` drives the HTTP login, session, CSRF, logout,
`/me`, and `/me/organisations` boundaries with synthetic identities.

Run the non-database suite from the repository root:

```powershell
uv run pytest -q
uv run ruff check apps/api tests
```

The PostgreSQL identity/session suite is opt-in because it starts a disposable
container:

```powershell
$env:RUN_IDENTITY_DATABASE_INTEGRATION = "1"
uv run pytest tests/test_identity_database.py -q
```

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

The catch-all proxy forwards only the documented `auth/oidc/start`, `auth/oidc/callback`, `auth/session`, `auth/logout`, `me`, and `me/organisations` paths. It forwards the session cookie and CSRF header, and it permits the OIDC start redirect only to the configured issuer. Set `OPSPILOT_OIDC_ISSUER` to the same issuer URL used by the API. If it is unset, the proxy permits only HTTPS issuer redirects or loopback HTTP for local development.

The browser calls the web origin, so this readiness flow does not require browser cross-origin access to FastAPI. The FastAPI application has no CORS middleware configured in the current source. If a future browser client calls FastAPI directly from another origin, configure and verify CORS before relying on that flow.

## Current scope and verification

This is the Release 0.2A authentication and session slice. FastAPI now
implements OIDC Authorization Code + PKCE login, PostgreSQL-backed opaque
sessions, CSRF and Origin validation, logout, `/api/v1/me`, and
`/api/v1/me/organisations`. OIDC login remains disabled until all issuer and
client settings are supplied; no identity provider is selected or deployed.
The database includes migrations `0001`-`0004`, including the one-time OIDC
transaction store.

Still deferred: a production identity provider, platform-administrator and
MSP authority, organisation role redesign, invitation and self-service
organisation workflows, and autonomous remediation. Use synthetic data only.
Release 0.2A is not READY; these results are implementation evidence, not
release approval.

The following checks were executed for this implementation on 2026-11-30:

- `uv run pytest apps/api/tests tests -q`: **78 passed, 34 skipped**. The
  skipped tests are the opt-in disposable PostgreSQL suites (34 tests).
- `uv run ruff check apps/api tests`: passed.
- `npm run lint`, `npm run typecheck`, and `npm run build` in `apps/web`:
  passed.
- The new API tests cover OIDC discovery and JWKS trust, state/nonce/PKCE,
  invalid issuer/audience/signature/expiry/nonce/algorithm, unknown and
  inactive identities, session creation/expiry/revocation, CSRF and Origin
  rejection, cookie flags, logout and repeated logout, `/me`, organisation
  discovery, account isolation, client-supplied account/tenant selectors, and
  tenant context established only after membership and permission checks.
- `$env:RUN_IDENTITY_DATABASE_INTEGRATION="1"; uv run pytest tests/test_identity_database.py -q`:
  **29 passed**. The suite starts a disposable PostgreSQL 16 Alpine container,
  applies migrations `0001`-`0004`, and exercises identity resolution,
  one-time OIDC transactions, session creation/validation/expiry/rotation/
  revocation, role boundaries, RLS/FORCE RLS, and duplicate-conflict fail-closed
  behavior.
- `$env:RUN_DATABASE_INTEGRATION="1"; uv run pytest tests/test_database_rls.py -q`
  against a disposable PostgreSQL 16 Alpine container provisioned with the
  checked-in roles and migrations: **5 passed**. Docker was available for these
  runs; the containers were removed afterward and no persistent database was
  modified.

Browser end-to-end login was not executed; the Next.js proxy and UI are checked
by lint, typecheck, and contract tests only. Release acceptance remains with
independent review.
