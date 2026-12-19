# OpsPilot product scope

**Product:** UTS OpsPilot
**Owner:** Urodin Tech Systems
**Current milestone:** MVP 4 — monitoring collection and operational intelligence
**Baseline:** MVP 1–3 merged into `main` at `b64bdf7` (19 December 2026)

## The problem

IT teams need a reliable way to know what infrastructure and services they are responsible for, who currently owns an asset, what has changed, and how a service problem is being handled. Separate spreadsheets, informal handovers and disconnected alerts make those questions harder to answer.

OpsPilot brings inventory, service records, monitoring events, incidents and operational follow-up into one organisation-scoped workspace. The aim is practical accountability first, then better operational visibility and automation.

## Who it is for

The initial product direction is for organisations with small or distributed IT/infrastructure teams, including NGOs, health and development programmes, education, SMEs and service providers. These are target users, not customers or validated market claims. No paid production customer deployment is claimed.

## Delivered scope

### MVP 1 — identity and operational foundation

- OIDC authentication and server-side sessions.
- Organisation membership and role-based permissions.
- Tenant isolation with per-tenant PostgreSQL databases and LOGIN roles in production mode.
- Sites, assets, custodians and controlled asset transfers.
- Audit history and CSV export.

### MVP 2 — service operations

- Service registry and monitoring-event ingestion.
- Derived service health and stale/not-monitored states.
- Incident lifecycle, assignments, investigation notes and resolution.
- In-app notifications, preferences and operational reporting.
- Integration registry, inbound/outbound webhooks and bounded automation rules.

### MVP 3 — operational continuity and onboarding

- Independent background worker for outbound delivery and scheduled work.
- Email provider configuration, sender routing, delivery history and retry visibility.
- Brevo and Resend provider adapters, plus platform-managed SMTP configuration.
- Operations overview and periodic refresh of service/incident views.
- Organisation onboarding readiness computed from actual configuration, with persisted and audited completion/reopening.
- Automated integration and browser coverage, real Keycloak acceptance and a controlled live SMTP adapter delivery check.

## MVP 4 — next development focus

MVP 4 should make service monitoring more useful without turning OpsPilot into an unrestricted remote administration tool.

Proposed sequence:

1. Define the first supported monitoring collector/adapter and its trust model.
2. Collect real service signals on a schedule with bounded timeouts, authentication and safe network-target validation.
3. Normalise results into the existing monitoring ingestion contract.
4. Improve event correlation, alert quality and incident context.
5. Add operational visibility for collector health, missed checks, latency and data freshness.
6. Validate multi-tenant behaviour, failure recovery and resource use under realistic conditions.
7. Prepare a controlled pilot only after hosting, identity, email sender, monitoring, backup and support arrangements are approved.

The collector choice, supported protocols and deployment placement are decisions for MVP 4. Native HTTP polling, Prometheus scraping and Zabbix integration must not be described as delivered until implemented and tested.

## Explicit exclusions

- Arbitrary remote shell or unrestricted server administration.
- Autonomous infrastructure changes, restarts or firewall/network changes.
- AI-triggered production remediation without explicit human authorisation.
- Clinical/patient data or other sensitive operational datasets unrelated to IT operations.
- Billing, subscriptions, payment processing and a full MSP/white-label business portal.
- Production SLA, availability, compliance or security-certification claims.

## Product principles

- Tenant boundaries are enforced on the server.
- A service with no monitoring evidence is not reported as healthy.
- Changes to assets, incidents and configuration are attributable and auditable.
- Retries must be safe, bounded and visible.
- External providers are replaceable behind adapters.
- Operators must be able to understand why an item is healthy, stale, blocked or failed.
- Human approval remains in control of privileged operations.

## Release language

MVP 3 acceptance means the implemented milestone passed its recorded internal tests. It does not mean the service is deployed, independently security-reviewed, customer-validated or commercially launched. MVP 4 work should keep those gates visible.
