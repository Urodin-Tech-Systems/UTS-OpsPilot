# ADR-007: Nginx as the initial reverse-proxy foundation

- **Status:** `ACCEPTED DIRECTION` (development foundation `IMPLEMENTED / LOCAL
  EVIDENCE`; production deployment `NOT IMPLEMENTED`).
- **Date:** 2026-12-02.
- **Decision owner:** Managing Director (proxy selection), engineering
  (implementation).
- **Related:** [Foundation architecture](foundation-architecture.md),
  [ADR-001](ADR-001-modular-monolith.md),
  [ADR-005](ADR-005-identity-provider-and-session-boundary.md),
  [Deployment architecture](../deployment/DEPLOYMENT-ARCHITECTURE.md).

## Context

OpsPilot is a centrally hosted, multi-tenant SaaS platform. The development
environment currently exposes the Next.js app and the FastAPI API directly. A
single, mature, well-understood ingress component is needed before the platform
can grow into a hosted service with TLS, security headers, request limits,
predictable routing, health checks and future load balancing.

Caddy was considered. The Managing Director prefers Nginx because it is mature,
open-source, widely used and operationally familiar. No paid certificate,
hosting or external service is required for this decision.

## Decision

Use Nginx as the initial reverse-proxy and TLS-termination foundation.

- Nginx terminates TLS and forwards browser traffic to the Next.js application.
- Business API traffic continues through the Next.js same-origin proxy. Nginx
  does **not** become an authorization authority and does **not** bypass the
  FastAPI authentication, authorization and tenant-resolution boundary.
- Only anonymous health/readiness endpoints may be forwarded directly to
  FastAPI for operational diagnostics.
- The configuration is container-compatible and testable locally with a
  gitignored self-signed certificate.
- Production TLS, DNS, certificate automation and load balancing remain future
  deployment decisions; this ADR does not claim them as implemented.

## Implementation

| File | Purpose |
|---|---|
| `infra/nginx/Dockerfile` | Builds a reviewed Nginx image without the stock default server. |
| `infra/nginx/nginx.conf` | Base configuration: logging, timeouts, `server_tokens off`, includes rendered servers. |
| `infra/nginx/templates/opspilot.conf.template` | Rendered with `envsubst`; HTTP→HTTPS redirect, TLS, security headers, rate limits, request limits, forwarded headers, health routing and upstreams. |
| `scripts/proxy/run-nginx.ps1` | Builds, validates and starts a single local proxy container on loopback ports 8080/8443; `-Stop` removes it. |
| `scripts/proxy/generate-dev-cert.py` | Generates a local-only self-signed certificate using the project's `cryptography` dependency. |
| `infra/nginx/certs/` | Gitignored local certificate output; never committed. |

The proxy is independent of the existing PostgreSQL and verification containers.
It does not duplicate the database, create a conflicting volume or modify
existing containers.

### Configuration properties

- **HTTP→HTTPS:** `308` redirect, except `/nginx-health`.
- **TLS:** TLS 1.2/1.3, modern ECDHE ciphers, session cache.
- **Security headers:** HSTS (non-local hosts only), `X-Content-Type-Options`,
  `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy` and a
  conservative baseline CSP.
- **Forwarded information:** `Host`, `X-Real-IP`, `X-Forwarded-For`,
  `X-Forwarded-Proto`, `X-Forwarded-Host`, `X-Forwarded-Port`. These headers are
  for upstream logging and routing only. The Next.js proxy does **not** use them
  to decide whether an unsafe request is same-origin.
- **Public origin:** the web process must set `OPSPILOT_PUBLIC_ORIGIN` to the
  browser-visible origin (here `https://localhost:8443`). Unsafe requests are
  accepted only when their `Origin` exactly matches it; missing or malformed
  configuration fails closed with `503 ORIGIN_NOT_CONFIGURED`. The API must
  trust the same origin through `PUBLIC_WEB_ORIGIN`/`TRUSTED_ORIGINS`, and the
  OIDC callback must return through the same public origin.
- **Limits and timeouts:** `client_max_body_size 10m`, header/body timeouts,
  proxy connect/send/read timeouts and per-IP rate-limit zones. A dedicated,
  envsubst-configurable bucket (`OIDC_START_RATE`, default `2r/m`;
  `OIDC_START_BURST`, default `20`) applies only to
  `GET /api/v1/auth/oidc/start` and returns `429`.
- **Correlation and log hygiene:** Nginx sets `X-Request-ID` from
  `$request_id`, replacing any client value; the Next.js proxy validates or
  generates it and FastAPI echoes and logs it. The access-log format records
  `$request_method $uri $server_protocol` (not the raw `$request` target) and
  `request_id=$request_id`, so query strings such as the OIDC callback `code`
  and `state` are not retained.
- **Health:** `/nginx-health` on HTTP and HTTPS; `/api/v1/health/` forwarded
  directly to FastAPI.
- **WebSockets/dev HMR:** `Upgrade`/`Connection` headers are forwarded.
- **Future scaling:** upstream blocks can list multiple stateless application
  instances and add load balancing without changing the application contract.

## Consequences

Positive:

- One reviewed ingress boundary for TLS and browser security headers.
- Request-size, timeout and rate-limit controls exist before production.
- The Next.js proxy and FastAPI security boundary are preserved.
- Local testing requires no paid certificate or external service.

Trade-offs and limits:

- The baseline CSP allows inline scripts/styles for the Next.js development app;
  it must be tightened with nonces/hashes before production.
- Self-signed certificates are local-only and must be replaced by an approved
  production certificate process.
- Rate limits are per Nginx instance; multi-instance deployments need a shared
  limiter or edge service.
- Nginx does not provide high availability by itself.

## Verification (local, 2026-12-02; write path re-verified 2026-12-08)

- `docker build` of the local image succeeded.
- `nginx -t` passed on the rendered template.
- `GET http://127.0.0.1:8080/nginx-health` → `200`.
- `GET http://127.0.0.1:8080/` → `308` redirect to HTTPS.
- `GET https://127.0.0.1:8443/nginx-health` → `200`.
- `GET https://127.0.0.1:8443/api/v1/health/ready` → `200` and
  `{"status":"ready","database":"available"}`.
- Security headers observed on non-health responses.
- Web-upstream `502` while Next.js was not running is expected and is not a
  proxy failure.

The 2026-12-02 checks used GET requests only and did not exercise unsafe
methods. WEB-01 (unsafe requests rejected with `403` because the Next.js proxy
compared `Origin` with its internal bind origin) was subsequently fixed by
comparing against `OPSPILOT_PUBLIC_ORIGIN`. The authenticated write path is now
covered by `E2E-PROXY-002` in `apps/web/e2e/nginx-proxy.spec.ts`, which logs in
through the deterministic OIDC stub and creates a site through Nginx. The exact
run results are recorded in the gate reconciliation and the command catalogue.

These are committed local results. Production ingress/TLS remains `NOT
IMPLEMENTED` and requires separate approval and environment decisions. Since
2026-12-09 the `Nginx E2E checks` CI job runs the same reverse-proxy gate through
`scripts/ci/run-nginx-e2e.sh`, including configuration validation and
missing/malformed public-origin fail-closed checks.
