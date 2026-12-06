# Operational readiness

- **Status:** `PARTIAL`; local development and tests exist, production operations
  are `NOT IMPLEMENTED`.
- **Date:** 2026-12-02.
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
| Structured logging | `IMPLEMENTED / LOCAL EVIDENCE` | JSON logs to stdout; no secrets or tokens. |
| Health endpoints | `IMPLEMENTED / LOCAL EVIDENCE` | Liveness and readiness; readiness checks PostgreSQL. |
| Central observability | `NOT IMPLEMENTED` | Prometheus/Grafana are the intended direction. |
| Environment configuration | `IMPLEMENTED / LOCAL EVIDENCE` | Environment-based settings; insecure production settings rejected. |
| Secrets handling | `PARTIAL` | Environment/local secrets; production secret store not selected. |
| Migration discipline | `IMPLEMENTED / LOCAL EVIDENCE` | Reviewed SQL files, explicit ascending order; version-aware runner future. |
| Backup/recovery | `NOT IMPLEMENTED` | Design only; restore not tested. |
| Nginx ingress | `IMPLEMENTED / LOCAL EVIDENCE` | TLS, headers, limits, rate limits; production TLS not implemented. |
| Rate limiting | `IMPLEMENTED / LOCAL EVIDENCE` | Per-Nginx-instance; shared limiter needed at scale. |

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
  request/correlation ID, route, status and duration.
- Never log tokens, cookies, session digests, passwords, API keys or unnecessary
  personal/tenant data.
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
- A version-aware migration runner and deployment pipeline remain future work.

## Backups and recovery

- Backups must be independent of the running database and off-site.
- Restore must be tested on a schedule and recorded.
- Define RPO/RTO before claiming any recovery objective.
- Distinguish backups from replication and high availability.
- See [Geographic recovery](../deployment/GEOGRAPHIC-RECOVERY.md).

## Nginx operations

- Local verification: `scripts/proxy/run-nginx.ps1` (loopback 8080/8443).
- Configuration is rendered from `infra/nginx/templates/opspilot.conf.template`.
- `nginx -t` must pass before deployment.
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
| Worker/queue technology | Engineering when justified |
| Object storage provider | Engineering/security |
| Shared rate limiting at scale | Architecture |
| Migration runner and deployment pipeline | Engineering |

None of the gaps above is closed by this document.
