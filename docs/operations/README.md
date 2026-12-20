# Operations

This index covers the current local/demo operating model. It is not a production service runbook: hosting, external backup destinations, recovery objectives, central observability and production secret management still require decisions and implementation.

## Guides

- [Local setup](../setup/README.md) — developer workstation setup.
- [Database guide](../../infra/db/README.md) — roles, migrations and tenant database provisioning.
- [CI](CI.md) — GitHub Actions and local test expectations.
- [Background worker](RUNBOOK-004-background-worker.md) — worker process, claims, retries and health.
- [Email provider setup](EMAIL-PROVIDER-SETUP.md) — tenant/platform provider configuration and safe delivery tests.
- [Operational readiness](OPERATIONAL-READINESS.md) — implemented controls and production gaps.
- [Tenant isolation runbook](TENANT-ISOLATION-RUNBOOK.md) — database isolation checks.
- [Migration and restore drill](RUNBOOK-003-database-migration-and-restore-drill.md) — migration and disposable restore procedure.
- [Linux collector prototype](LINUX-COLLECTOR-PROTOTYPE.md) — isolated Python spike, installation prototype and validation limits.

## Current operating facts

- API and worker are separate processes and must receive compatible database and email configuration.
- The worker uses database-backed claims, leases and fencing. Outbound delivery is at-least-once.
- Email delivery uses the existing outbox and provider adapters. A controlled live SMTP adapter message reached the recipient's inbox. Production sender-domain verification and a live full outbox-to-worker message test remain open.
- Monitoring health is based on events received by OpsPilot. A bounded Linux collector prototype now exists and uses the existing service-bound ingestion token contract; it has not yet completed a live API/database delivery test or a customer installation. The application does not poll arbitrary targets by itself.
- The persistent local demo database may lag behind current migrations. Inspect its state before applying changes; do not replace volumes or reset data as routine troubleshooting.

## Production boundary

No production deployment is documented as complete. Before an external pilot, UTS must choose and test hosting, DNS/TLS, identity-provider configuration, sender domain, secrets handling, monitoring collection, backups, alerting, support access and incident ownership. The documents under `docs/deployment/` describe options, not a deployed service.
