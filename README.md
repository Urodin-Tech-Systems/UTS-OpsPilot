# UTS OpsPilot

UTS OpsPilot is an early-stage IT operations and infrastructure management platform. The repository includes a Next.js web application, a FastAPI API with liveness/readiness endpoints, a local PostgreSQL Compose service, and versioned SQL migrations for the tenant domain. Release 0.2A adds a provider-neutral OIDC Authorization Code + PKCE login foundation with PostgreSQL-backed opaque sessions and tenant-scoped authorisation checks; OIDC login remains disabled until an issuer and client are configured. Operational data features such as infrastructure inventory and remediation are not implemented yet, and no production identity provider is configured.

## Intended technology stack

- Web application: Next.js and TypeScript
- API: Python and FastAPI
- Database: PostgreSQL
- Local database container: Docker Compose
- Optional components described in project instructions: PostGIS, pgvector, Redis, and Ollama

The web application, API health endpoints, PostgreSQL development service, and authentication/session foundation are present. See [Local setup](docs/setup/README.md) for install, run, lint, and typecheck commands and current limitations.

**Release 0.2A remains NOT READY.** The identity/session slice is
non-production implementation evidence, not a release or security approval. See
the [gate reconciliation](docs/quality/RELEASE-0.2A-GATE-RECONCILIATION.md).

## Setup

See [Local setup](docs/setup/README.md) for the current repository status, configuration, and available setup commands.

## Documentation

- [Documentation index and conventions](docs/README.md)
- [Release 0.2A gate reconciliation](docs/quality/RELEASE-0.2A-GATE-RECONCILIATION.md)
- [Command catalogue](docs/setup/COMMAND-CATALOGUE.md)
- [CI guide](docs/operations/CI.md)
- [Browser E2E plan](docs/quality/BROWSER-E2E-PLAN.md)
- [Inventory Core design](docs/product/INVENTORY-CORE-DESIGN.md)
- [Sprint 3 plan](docs/product/SPRINT-3-PLAN.md)

## Project guidance

- [Project instructions](AGENTS.md)
- [System architecture](docs/architecture/UTS%20OpsPilot%20Official%20System%20Architecture.md)

Use synthetic data only for local demonstrations. Do not put credentials in source control.
