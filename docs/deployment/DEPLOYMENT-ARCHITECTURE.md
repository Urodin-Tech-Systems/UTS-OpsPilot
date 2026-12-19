# Deployment architecture

> **Deployment design, not a deployed environment.** Local and CI components exist, but production hosting has not been implemented or approved. See [operational readiness](../operations/OPERATIONAL-READINESS.md).

- **Status:** `ACCEPTED DIRECTION`; local development subset `IMPLEMENTED /
  LOCAL EVIDENCE`; production hosting `NOT IMPLEMENTED`.
- **Date:** 2026-12-02.
- **Related:** [ADR-007](../architecture/ADR-007-nginx-reverse-proxy.md),
  [ADR-008](../architecture/ADR-008-central-hosting-and-geographic-resilience.md),
  [ADR-009](../architecture/ADR-009-customer-hosted-and-managed-support.md),
  [Operational readiness](../operations/OPERATIONAL-READINESS.md).

## Operating model

UTS OpsPilot is a centrally hosted, multi-tenant SaaS platform. The normal
deployment is **one centrally managed environment serving multiple customer
organisations**. Separate per-customer installations are exceptions described in
ADR-009, not the default.

The application remains a modular monolith:

| Component | Responsibility |
|---|---|
| Nginx | TLS termination, security headers, request limits, routing, health. |
| Next.js / TypeScript | UI and same-origin proxy; not an authorization authority. |
| FastAPI / Python | Authentication, authorization, tenant resolution, domain rules, OpenAPI. |
| PostgreSQL | Durable state, server-side sessions, RLS, tenant audit. |
| Worker | Future background processing boundary; not yet implemented. |
| Object storage | Future uploads/reports/files; not yet implemented. |

Tenant isolation applies consistently to APIs, database access, background jobs,
files, logs, reports and future integrations. FastAPI derives tenant context
only after verified identity, active membership and permission checks; PostgreSQL
RLS provides defence in depth.

## Reference topology

```text
Browser
  |  HTTPS
  v
Nginx (TLS, headers, limits, rate limit)
  |  HTTP (loopback/private network)
  v
Next.js web  ---same-origin proxy--->  FastAPI API
                                         |  app.tenant_id (transaction-local)
                                         v
                                    PostgreSQL primary
                                         |
                    +--------------------+--------------------+
                    |                                         |
             background worker (future)              object storage (future)
```

Stateless web and API instances scale horizontally behind Nginx. No application
state may depend on process memory or one server's local disk.

## Environments

| Environment | Purpose | Data | Status |
|---|---|---|---|
| Local development | Developer workstation; Docker Desktop; synthetic data | Synthetic only | Implemented subset |
| CI | GitHub Actions; disposable PostgreSQL service; synthetic data | Synthetic only | Implemented |
| Pilot / central SaaS | First hosted multi-tenant environment | Customer data under contract | `NOT IMPLEMENTED` |
| Secondary recovery site | Geographic standby for the primary | Replicated/backed up | `NOT IMPLEMENTED` |
| Dedicated / on-premise | Customer-isolated deployment | Customer data | `NOT IMPLEMENTED` |
| Hybrid | Local components plus central platform | Split, explicit | `NOT IMPLEMENTED` |

## Configuration and secrets

- Configuration is environment-based; the same image runs in every environment.
- Secrets are supplied by the environment or an approved secret store. Never
  bake secrets into images or commit them.
- Production configuration rejects insecure cookie settings and requires secure,
  correctly prefixed session cookies.
- Database credentials are separated: tenant runtime, auth runtime, migrator and
  function owners. Application processes do not use the migrator credential.
- OIDC provider selection remains configuration; providers sit behind interfaces.

## Data, migrations and tenancy

- PostgreSQL is the system of record. One primary database per environment.
- Migrations are reviewed SQL files applied explicitly in ascending order. A
  version-aware runner remains future work.
- Tenant-owned tables enable and force RLS and use transaction-local
  `app.tenant_id`.
- Session state is server-side in PostgreSQL; Redis is introduced only where a
  measured workload justifies it.
- Inventory Core (`0005_inventory_core.sql`) is the first organisation-scoped
  operational schema and follows the same tenant/RLS/audit model.

## Background work and storage

- A background worker boundary is a required architectural capability, not a
  deployed component today.
- Jobs must carry tenant context explicitly, be idempotent where possible,
  enforce the same authorization rules and write auditable outcomes.
- Uploads, reports and files must use a storage abstraction with a future
  S3-compatible backend; they must not depend on one server's local disk.

## Observability and health

- Structured JSON logs to stdout with request/correlation IDs; no tokens,
  secrets or unnecessary personal data. Access logs record the normalized path,
  not the query string, so authorization codes and state are not retained;
  Nginx uses `$uri`, and the Uvicorn access logger is disabled in favour of the
  structured path-only record.
- Liveness and readiness endpoints distinguish process health from dependency
  health.
- Prometheus/Grafana are the intended monitoring direction but are not deployed.
- Central monitoring must not be a prerequisite for the application to start.

## Backups, recovery and resilience

Backups, replication and high availability are separate controls. See
[Geographic recovery](GEOGRAPHIC-RECOVERY.md) and ADR-008. Backups must be
independent, retained and restore-tested. Failover and failback are controlled,
approved operations, not automatic multi-region writes.

## Nginx local verification

The development proxy can be exercised without touching the existing PostgreSQL
or verification containers. Start the API and web application first with the
public proxy origin configured:

```powershell
# API process (excerpt): trust the public Nginx origin for Origin checks and
# send the OIDC callback back through the proxy.
$env:PUBLIC_WEB_ORIGIN = "https://localhost:8443"
$env:TRUSTED_ORIGINS = "https://localhost:8443"
$env:OIDC_CALLBACK_URL = "https://localhost:8443/api/v1/auth/oidc/callback"

# Web process (excerpt): the same public origin the browser uses.
$env:OPSPILOT_PUBLIC_ORIGIN = "https://localhost:8443"
$env:OPSPILOT_API_BASE_URL = "http://localhost:8000"
$env:OPSPILOT_OIDC_ISSUER = "http://localhost:9000"
```

Then start and stop the proxy:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/proxy/run-nginx.ps1
# HTTP health, redirect, HTTPS health, API readiness, security headers
powershell -ExecutionPolicy Bypass -File scripts/proxy/run-nginx.ps1 -Stop
```

`OPSPILOT_PUBLIC_ORIGIN` is the Next.js proxy's only source of truth for the
expected browser origin. It must equal the public origin exactly (scheme, host
and port); the proxy does not trust `Host`, `X-Forwarded-Host` or
`X-Forwarded-Proto` for this decision. A missing or malformed value rejects
unsafe requests with `503 {"code":"ORIGIN_NOT_CONFIGURED"}`. The API must also
trust the same origin through `PUBLIC_WEB_ORIGIN`/`TRUSTED_ORIGINS`, otherwise
its own check rejects the request with `403`.

An authenticated write through the proxy is covered by
`apps/web/e2e/nginx-proxy.spec.ts` (`E2E-PROXY-002`). With the full disposable
stack running, point Playwright at the proxy:

```powershell
$env:E2E_NGINX_PROXY = "1"
$env:E2E_BASE_URL = "https://localhost:8443"
$env:E2E_IGNORE_HTTPS_ERRORS = "1"
$env:E2E_DB_CONTAINER = "<disposable e2e database container>"
Set-Location apps/web
npm run test:e2e:nginx
```

The test logs in through the OIDC stub, creates a site through Nginx, checks
that the signed-in UI shows it, and confirms that a cross-site Origin and a
missing Origin are both rejected with `403`. The same gate runs in the
`Nginx E2E checks` CI job via `scripts/ci/run-nginx-e2e.sh`, together with
configuration validation and missing/malformed `OPSPILOT_PUBLIC_ORIGIN`
fail-closed checks.

Production TLS and ingress remain future deployment decisions.

## Current implementation status

| Capability | Status |
|---|---|
| Modular monolith application | `IMPLEMENTED / LOCAL EVIDENCE` |
| Server-side PostgreSQL sessions | `IMPLEMENTED / LOCAL EVIDENCE` |
| Tenant RLS | `IMPLEMENTED / LOCAL EVIDENCE` |
| Inventory Core schema/API | `IMPLEMENTED / LOCAL EVIDENCE / REVIEW OPEN` |
| Nginx reverse proxy (development) | `IMPLEMENTED / LOCAL EVIDENCE` |
| Stateless web/API deployment | `PARTIAL / NOT VERIFIED` |
| Background worker | `NOT IMPLEMENTED` |
| Object storage abstraction | `NOT IMPLEMENTED` |
| Central monitoring (Prometheus/Grafana) | `NOT IMPLEMENTED` |
| Production hosting and TLS | `NOT IMPLEMENTED` |
| Geographic secondary site / failover | `NOT IMPLEMENTED` |
| Customer-hosted / hybrid deployment | `NOT IMPLEMENTED` |
| Managed support access | `NOT IMPLEMENTED` |
