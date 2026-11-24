# UTS OpsPilot Project Instructions

This project follows the UTS company-wide instructions in the parent AGENTS.md.

Read the company charter, AI governance, engineering, security and QA standards.

OpsPilot is a multi-tenant IT operations and infrastructure management platform.

Initial architecture:
- Frontend: Next.js + TypeScript.
- Backend: Python + FastAPI.
- Database: PostgreSQL.
- Spatial support: PostGIS when required.
- Vector retrieval: pgvector.
- Cache and task queue: Redis when justified.
- AI provider abstraction: Ollama and future approved providers.
- Containers: Docker Compose.

Architectural principles:
- Start as a modular monolith.
- Enforce tenant isolation on the server.
- Derive tenant context from authenticated identity.
- Use RBAC and audit logging.
- Keep provider integrations behind interfaces.
- Use migrations and automated tests.
- Do not build autonomous production remediation in the initial release.
- Use synthetic demo data only.

The first milestone is a working application foundation, not a static dashboard:
- Frontend application.
- Backend health endpoint.
- Database connection.
- Initial domain structure.
- Authentication and organisation foundations.
- Automated tests.
