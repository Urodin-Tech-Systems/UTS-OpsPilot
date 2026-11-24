# UTS OpsPilot

UTS OpsPilot is an early-stage IT operations and infrastructure management platform. The repository includes a Next.js web application, a FastAPI API with liveness/readiness endpoints, a local PostgreSQL Compose service, and versioned SQL migrations for the initial tenant domain. Authentication and operational data features are not implemented yet.

## Intended technology stack

- Web application: Next.js and TypeScript
- API: Python and FastAPI
- Database: PostgreSQL
- Local database container: Docker Compose
- Optional components described in project instructions: PostGIS, pgvector, Redis, and Ollama

The web application, API health endpoints, and PostgreSQL development service are present. See [Local setup](docs/setup/README.md) for install, run, lint, and typecheck commands and current limitations.

## Setup

See [Local setup](docs/setup/README.md) for the current repository status, configuration, and available setup commands.

## Project guidance

- [Project instructions](AGENTS.md)
- [System architecture](docs/architecture/UTS%20OpsPilot%20Official%20System%20Architecture.md)

Use synthetic data only for local demonstrations. Do not put credentials in source control.
