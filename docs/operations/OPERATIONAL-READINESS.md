# Operational readiness

- **Status:** `PARTIAL`; local development and tests exist, production operations
  are `NOT IMPLEMENTED`.
- **Date:** 2026-12-02 (2026-12-11 status update for access-log sanitisation,
  migration runner, restore drill, retention, request correlation and rate
  limiting).
- **Related:** [Deployment architecture](../deployment/DEPLOYMENT-ARCHITECTURE.md),
  [Geographic recovery](../deployment/GEOGRAPHIC-RECOVERY.md),
  [Command catalogue](../setup/COMMAND-CATALOGUE.md),
  [ADR-007](../architecture/ADR-007-nginx-reverse-proxy.md).

## Purpose

Record the operational properties the platform must keep as it grows, and state
honestly which are implemented today. This is not a production readiness
approval.

## Status summary

| Capability | Status | Notes |
|---|---|---|
| Stateless web/API request handling | `PARTIAL / LOCAL EVIDENCE` | Sessions are server-side in PostgreSQL. Process-local caches must not carry authorization or tenant state. |
| Server-side sessions | `IMPLEMENTED / LOCAL EVIDENCE` | Opaque digest sessions with idle/absolute expiry, rotation and revocation. |
| Background worker boundary | `NOT IMPLEMENTED` | Design requirement; jobs must carry tenant context and enforce the same rules. |
| Storage abstraction | `NOT IMPLEMENTED` | Uploads/reports/files must use an S3-compatible abstraction, not local disk. |
| Structured logging | `IMPLEMENTED / LOCAL EVIDENCE` | JSON logs to stdout with a validated `X-Request-ID`. Nginx logs the normalized path (`$uri`) and not the raw request target; the Uvicorn access logger is disabled in favour of the path-only structured record. Query strings are excluded, so OIDC callback codes and state are not retained. |
| Health endpoints | `IMPLEMENTED / LOCAL EVIDENCE` | Liveness and readiness; readiness checks PostgreSQL. |
| Central observability | `NOT IMPLEMENTED` | Prometheus/Grafana are the intended direction. |
| Environment configuration | `IMPLEMENTED / LOCAL EVIDENCE` | Environment-based settings; unknown environments, debug outside development, placeholder secrets, shared secrets and loopback origins are rejected outside development. |
| Secrets handling | `PARTIAL` | Environment/local secrets with placeholder and reuse rejection; production secret store not selected. |
| Migration discipline | `IMPLEMENTED / LOCAL EVIDENCE` | Reviewed SQL files applied by `scripts/db/apply-migrations.sh`, which discovers files, verifies the ledger and fails on recorded-but-missing files. |
| Backup/recovery | `PARTIAL / LOCAL EVIDENCE` | Disposable logical dump/restore drill verifies schema, ledger, row counts and RLS; off-site backup, PITR and RPO/RTO remain `NOT IMPLEMENTED`. |
| Nginx ingress | `IMPLEMENTED / LOCAL EVIDENCE` | TLS, headers, limits, dedicated OIDC-start limit and request-ID replacement; production TLS not implemented. |
| Rate limiting | `IMPLEMENTED / LOCAL EVIDENCE` | General per-IP zones plus a configurable dedicated `/api/v1/auth/oidc/start` zone; per-instance and in-memory, so a shared limiter is still needed at scale. |

## Statelessness

- No authentication, authorization or tenant state may live only in process
  memory.
- Sessions are stored in PostgreSQL and validated on each request.
- Web/API instances can be restarted or replicated without losing sessions.
- Local caches, if added, are performance aids only and must never be an
  authorization source.
- Background workers receive tenant context explicitly from a verified source,
  never from an untrusted message field without revalidation.

## Background worker boundary

When introduced, workers must:

- consume durable jobs from a queue or database boundary;
- carry explicit tenant and actor identifiers;
- revalidate authorization where actions affect tenant data;
- be idempotent for retries where practical;
- write audit events for sensitive actions;
- expose health and lag metrics;
- fail closed on missing tenant context.

No worker, queue or Redis deployment exists today. It must be introduced only
when a concrete workload justifies it.

## Storage abstraction

Uploads, generated reports and other files must go through an application-owned
storage interface. The initial local implementation may use a development
backend, but production must support S3-compatible/object storage so that:

- files survive instance loss;
- multiple stateless instances can serve the same file;
- backups and retention apply to object storage;
- tenant isolation applies to file paths and access checks.

No storage abstraction exists today.

## Observability

- Emit structured logs to stdout with timestamp, severity, service, environment,
  request/correlation ID, route, status and duration. The API binds a
  validated `X-Request-ID` (generated when absent or malformed, at most 128
  printable characters) to every log record and returns it on the response.
  Nginx replaces any client value with `$request_id`, and the Next.js proxy
  validates or generates the header it forwards.
- Never log tokens, cookies, session digests, passwords, API keys or unnecessary
  personal/tenant data. Request logs contain method, path, status and duration
  only; query strings are excluded. Nginx uses `$uri` (normalized path) rather
  than `$request`, and the default Uvicorn access logger is disabled because it
  records the raw request target. A regression check sends a sentinel query
  through the real Nginx gate and fails if either log contains it. This closes a
  confirmed 2026-12-11 finding where OIDC callback `code`/`state` appeared in
  both access logs; the production log pipeline still needs its own
  sanitisation review.
- Health:
  - liveness must not depend on optional providers;
  - readiness must check PostgreSQL and required migrations.
- When Prometheus/Grafana are adopted, export request rate, error rate, latency,
  database pool saturation, replication lag (where applicable) and backup
  success/failure.
- Alerting must be tested, not just configured.

## Configuration and secrets

- The same image runs in every environment; behaviour is configuration-driven.
- Secrets come from the environment or an approved secret store, never from
  images or the repository.
- `APP_ENV` must be one of `development`, `test`, `staging` or `production`.
  Outside development the API rejects `APP_DEBUG=true`, placeholder secret
  markers, OIDC state/CSRF secrets that are identical or shorter than 32 bytes,
  and loopback-only public/OIDC URLs.
- Production rejects insecure cookie settings and requires secure, correctly
  prefixed session cookies.
- Database credentials are separated by purpose: tenant runtime, auth runtime,
  migrator and function owners.
- Changes to secrets require a controlled rotation procedure and audit.

## Migrations and deployment discipline

- Migration files are reviewed, numbered and applied in ascending order.
- Migrations are not run automatically at application startup.
- Back up before destructive or risky changes.
- Forward correction is preferred over automatic destructive rollback.
- Application instances run the same migration ledger; readiness can assert it.
- `scripts/db/apply-migrations.sh` discovers every checked-in migration, applies
  only missing versions, verifies each file recorded itself and fails if the
  ledger names a version with no checked-in file. `--check` verifies without
  applying.
- The deployment pipeline, production change record and rollback authority
  remain future work; see
  [RUNBOOK-003](RUNBOOK-003-database-migration-and-restore-drill.md).

## Backups and recovery

- Backups must be independent of the running database and off-site.
- Restore must be tested on a schedule and recorded.
- `scripts/db/verify-backup-restore.sh` proves a logical dump restores into a
  scratch database with the same ledger, sampled row counts, forced RLS and the
  OIDC creation function. It is not an off-site backup, PITR or RPO/RTO test.
- Define RPO/RTO before claiming any recovery objective.
- Distinguish backups from replication and high availability.
- See [Geographic recovery](../deployment/GEOGRAPHIC-RECOVERY.md).

## Nginx operations

- Local verification: `scripts/proxy/run-nginx.ps1` (loopback 8080/8443).
- Configuration is rendered from `infra/nginx/templates/opspilot.conf.template`.
- `nginx -t` must pass before deployment.
- The dedicated `opspilot_oidc_start` bucket applies only to
  `GET /api/v1/auth/oidc/start`; tune `OIDC_START_RATE` and `OIDC_START_BURST`
  from measured load. Defaults are `2r/m` and `20` (three immediate requests are
  admitted with a burst of 2, then `429`).
- `X-Request-ID` is set from `$request_id`, replacing client input so log
  correlation cannot be spoofed through the proxy.
- The access-log format records `$request_method $uri $server_protocol`, not
  `$request`, and omits `$http_referer`; `/nginx-health` and
  `/api/v1/health/` use `access_log off`. The `/api/v1/auth/oidc/callback`
  query string therefore never reaches the access log.
- `scripts/ci/run-nginx-e2e.sh` must pass before deployment; it now fails if a
  sentinel query appears in either the Nginx or FastAPI log.
- Production requires an approved certificate source, DNS and monitoring.
- The local self-signed certificate is gitignored and must never be used in
  production.

## Known gaps and decisions

| Gap | Decision needed |
|---|---|
| RPO/RTO/backup retention | MD |
| Production hosting/region | MD/engineering |
| Secret store | Security/engineering |
| Monitoring stack and retention | Operations |
| Production log pipeline sanitisation (query strings, cookies, headers) | Operations/security |
| Worker/queue technology | Engineering when justified |
| Object storage provider | Engineering/security |
| Shared rate limiting at scale | Architecture |
| Production migration/deployment pipeline and rollback authority | Engineering/release owner |
| Production retention period and housekeeping schedule | Security/operations |

None of the gaps above is closed by this document.
