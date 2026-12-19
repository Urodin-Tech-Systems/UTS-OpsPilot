# Operational readiness

**Status:** Internal engineering baseline. Not a production-readiness approval.
**Updated:** 19 December 2026
**Current code baseline:** MVP 3 merged to `main`.

This document describes what the repository currently provides and what UTS still needs to decide or implement before operating OpsPilot for external organisations.

## Current position

| Area | Current state | Boundary |
|---|---|---|
| API and web | Implemented; local/demo stack and CI exercised | Production hosting and scaling not qualified |
| Identity | OIDC and application sessions implemented; real Keycloak login tested | Production IdP, client registration and operational ownership not selected |
| Tenant isolation | Separate tenant databases and LOGIN roles in production mode | Independent review and production deployment validation outstanding |
| Authorisation | Server-side permissions and tenant checks | Independent review outstanding |
| Database migrations | Ordered migrations and tenant schema provisioning | Production change window and rollback procedures need deployment-specific validation |
| Background worker | Separate worker, leases, fencing, retry and health file | Production monitoring/alerting and capacity validation outstanding |
| Email | Provider adapters, routing, outbox and worker integration; controlled SMTP adapter delivery confirmed | UTS-owned sender domain and live full outbox-to-worker test outstanding |
| Monitoring | Service registry, authenticated ingestion and derived health | Continuous collector not yet included |
| Logging | Structured application logging and request correlation | Central log collection, retention and alerting not selected |
| Backup/restore | Disposable logical backup/restore drill passed | Off-site backup, PITR and recovery objectives not approved |
| Ingress | Local Nginx HTTPS/reverse-proxy foundation | Production TLS, WAF/edge and certificate lifecycle not deployed |
| Object storage | Not implemented | Required if durable file storage is introduced |
| Geographic recovery | Design only | No failover service or tested regional recovery |

## Before a pilot

1. Choose hosting provider, region, network boundary and environment separation.
2. Provision production OIDC client/realm and verify redirect, logout, session and account lifecycle.
3. Configure a sender domain controlled by UTS or the deploying organisation; publish and verify SPF, DKIM and DMARC.
4. Select the first monitoring collector and validate its placement, credentials, network reachability and failure handling.
5. Configure central logs, worker/queue alerts and incident ownership.
6. Establish encrypted backups, off-site retention, restore testing and approved RPO/RTO.
7. Review tenant isolation, secrets, webhook SSRF controls and administrative access independently.
8. Test migrations and restore against the actual deployment topology.
9. Complete the manual UI/accessibility review and user acceptance.
10. Document support ownership, escalation and customer data handling.

## Worker operation

The worker is a separate process. Run it with the same current application configuration and tenant database credentials as the API. Its health file and logs provide local process visibility; they are not a substitute for production metrics and alerting. See [RUNBOOK-004](RUNBOOK-004-background-worker.md).

## Monitoring semantics

OpsPilot currently derives service health from the latest event received. It does not independently prove that a target is reachable unless a collector sends that evidence. A stale service means the expected event has not arrived within the configured freshness window; a not-monitored service has no monitoring event.

## Email semantics

A provider's SMTP authentication check is not the same as successful delivery. Provider acceptance is not the same as inbox receipt. Keep these stages separate in operational reports. The MVP 3 controlled email test reached inbox receipt through the platform SMTP adapter. Production sender-domain verification and a live full outbox-to-worker email run remain open.

## Recovery and data safety

Never use `docker compose down -v`, delete a named volume or reset a persistent database as routine troubleshooting. First identify the database, inspect its migration ledger, take a backup and agree the recovery path. The disposable restore drill is evidence of the procedure in a test environment, not proof of production recovery.
