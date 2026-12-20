# UTS OpsPilot

[![CI](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/workflows/ci.yml)

**A multi-tenant IT operations platform for keeping infrastructure, services and operational work accountable.**

OpsPilot is a product developed by [Urodin Tech Systems (UTS)](https://github.com/Urodin-Tech-Systems). The product addresses a practical problem: IT teams often keep equipment records in spreadsheets, handle handovers informally, and manage service problems in separate tools. That makes it difficult to know who is responsible, what changed and whether an issue was properly resolved. OpsPilot brings those records and workflows into one organisation-scoped workspace.

The engineering approach is deliberate: establish the trust boundaries first, build around real operational needs, and verify the result with repeatable tests rather than relying on screenshots or a successful build alone.

> **Status — 19 December 2026:** MVP 1, MVP 2 and MVP 3 are implemented and merged into `main`. MVP 3 passed its recorded automated and integrated acceptance work. MVP 4 is the next development milestone. OpsPilot has not been deployed as a production service and is not presented as production-certified software.

## What OpsPilot does

- **Organisation and access management:** OIDC sign-in, server-side sessions, organisation membership, roles and permission checks.
- **Infrastructure inventory:** manage sites and assets, assign custodians, record transfers and retain an audit history.
- **Service registry and monitoring intake:** register services and accept authenticated, idempotent monitoring events. Health is derived from the latest event; a service with no events is shown as not monitored, not healthy.
- **Incident management:** acknowledge, investigate, assign, resolve and close incidents with notes and an activity history.
- **Notifications and reporting:** in-app notifications, preferences, scheduled reports, operational summaries and CSV export.
- **Integrations and controlled automation:** manage integrations, signed webhook delivery, retries and bounded automation rules.
- **Background processing:** a separate worker discovers active tenants and processes due outbound work using leases, fencing and retry handling.
- **Email administration:** configure providers and sender routing, inspect delivery state, and use the existing outbox/worker pipeline. Brevo and Resend adapters are included.
- **Customer onboarding:** show setup readiness from the organisation's actual configuration and record an audited completion acknowledgement.

OpsPilot deliberately does not provide unrestricted remote shell access, autonomous production remediation or an AI agent that can make infrastructure changes without an authorised person.

## Engineering overview

| Layer | Implementation |
|---|---|
| Web | Next.js, React and TypeScript |
| API | Python and FastAPI |
| Data | PostgreSQL, versioned SQL migrations and row-level security |
| Identity | OpenID Connect (OIDC); Keycloak used for the real integration exercise |
| Tenant isolation | Shared control plane with a separate PostgreSQL database and LOGIN role per tenant in production mode |
| Background work | Independent Python worker, database-backed claims, leases and bounded concurrency |
| Ingress | Nginx reverse-proxy foundation for the local HTTPS environment |
| Verification | Pytest, PostgreSQL integration suites, frontend unit tests, Playwright and GitHub Actions |

The API is the security boundary. The browser does not decide which tenant a user belongs to. OpsPilot resolves the organisation from the verified session and active membership, then applies server-side permissions. PostgreSQL row-level security adds another layer; it does not replace API authorisation.

## MVP 3 verification

The final MVP 3 acceptance work recorded:

| Check | Result |
|---|---:|
| Backend unit/API tests | 439 passed |
| PostgreSQL integration suites | 132 passed |
| Frontend unit tests | 97 passed |
| Playwright browser E2E | 84 passed, 9 skipped |
| TypeScript, ESLint and Ruff | Passed |
| Next.js production build | Passed |
| Shared database migrations | 23 applied; tenant schema through 0012 |
| Backup/restore drill | Passed |
| Real Keycloak login smoke test | Passed |
| Keycloak discovery and OpsPilot service/incident workflow | Passed |
| Live SMTP adapter delivery | Passed; receipt confirmed in Gmail |
| Final GitHub Actions pipeline | 4/4 jobs passed |

These results apply to the recorded test runs and environments. They are not a substitute for independent security review, production deployment testing or customer acceptance. The live email test used Brevo's shared sender domain; it did not validate a UTS-owned sending domain or a live message through the complete outbox-to-worker path.

See the [MVP 3 acceptance report](docs/quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md) for the test boundaries and remaining work.

## Architecture and security

OpsPilot is a modular monolith rather than a collection of services introduced before there is a reason for them. The web application talks to FastAPI through a same-origin proxy. The API owns authentication/session validation, authorisation, tenant resolution and business rules. PostgreSQL is the system of record.

Important controls include:

- OIDC Authorization Code flow with PKCE and validation of issuer, audience, nonce, state, signature and expiry.
- Opaque server-side sessions with expiry, rotation, revocation and CSRF/Origin checks.
- Tenant context derived from a verified identity and active membership.
- Per-tenant databases and LOGIN roles in production mode; shared-GUC tenancy is restricted to non-production/demo use.
- Audited state changes and transactionally consistent records for sensitive workflows.
- Secrets supplied through environment or approved secret-management mechanisms, not source code.
- Human approval remains required for privileged operational changes.

See [Architecture](docs/architecture/README.md) and [Security](docs/security/README.md).

## MVP roadmap

| Milestone | Focus | Status |
|---|---|---|
| MVP 1 | Identity, sessions, tenant isolation, membership, inventory, transfers and audit | Merged |
| MVP 2 | Services, monitoring intake, incidents, notifications, reporting, integrations and automation | Merged |
| MVP 3 | Worker, email administration/delivery, operational overview and customer onboarding readiness | Merged; acceptance evidence recorded |
| MVP 4 | Monitoring collection, operational intelligence and stronger pilot/production readiness | Next |

MVP 4 will build on the current event-ingestion and incident workflows. The recommended first path is a narrowly scoped, customer-hosted Linux collector using outbound TLS and tenant-scoped credentials. The [MVP 4 implementation brief](docs/product/MVP4-IMPLEMENTATION-BRIEF.md) defines the technical spike, scope and acceptance gates. Collection is not yet an existing feature.

## Run locally

The supported development workflow uses Docker Compose for PostgreSQL, Python for the API and Node.js for the web application. Use synthetic data and local-only credentials.

1. Follow [Local setup](docs/setup/README.md).
2. Review [database roles and migrations](infra/db/README.md).
3. Start the API and web application using the setup guide.
4. Use the [demo walkthrough](docs/demo/GUIDED-DEMO.md) for the main workflows.

Use the current migration runner and database runbook. Do not reset a persistent demo database or remove Docker volumes as a shortcut.

## Repository map

```text
apps/api/       FastAPI application, domain modules and API tests
apps/web/       Next.js application, UI, unit tests and Playwright E2E
infra/db/       PostgreSQL migrations, roles and database guidance
infra/nginx/    Local reverse-proxy configuration
docs/           Product, architecture, operations, security and QA material
scripts/        Local setup, database, proxy and E2E tooling
tests/          Cross-module and PostgreSQL integration tests
```

## Documentation

- [Documentation home](docs/README.md)
- [Current product scope](docs/product/MVP-SCOPE.md)
- [Current architecture overview](docs/architecture/README.md)
- [Security model and known limitations](docs/security/README.md)
- [Local setup](docs/setup/README.md)
- [Operations and runbooks](docs/operations/README.md)
- [Quality and acceptance evidence](docs/quality/README.md)
- [MVP 3 acceptance report](docs/quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md)

Dated design proposals and review packages remain as engineering history. They are not automatically current operating instructions.

## Ownership and licensing

OpsPilot is developed and maintained as a UTS product. The repository is public so the implementation and engineering work can be reviewed. **No open-source licence has been selected.** Public visibility does not grant permission to reuse, redistribute or commercialise the code.
