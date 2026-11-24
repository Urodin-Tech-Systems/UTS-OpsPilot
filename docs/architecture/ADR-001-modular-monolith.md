# ADR-001: Begin with a modular monolith

- **Status:** Accepted for foundation
- **Date:** 2026-11-24
- **Context:** OpsPilot needs a working application foundation with a small initial team and no repository implementation yet. The agreed stack is Next.js/TypeScript, FastAPI/Python, PostgreSQL, and Docker Compose.
- **Decision:** Deploy one FastAPI backend organized into domain modules, one Next.js web application, and one PostgreSQL database. Keep module boundaries explicit and communicate through application interfaces. Use Compose for local development.
- **Options considered:** Separate microservices; a single unstructured backend; modular monolith.
- **Rationale:** A modular monolith supports clear ownership and testable boundaries without adding distributed transactions, service discovery, deployment coordination, and operational overhead before scale or team autonomy requires them.
- **Consequences:** A module can later be extracted if independent scaling, release cadence, or fault isolation is demonstrated. Extraction requires stable contracts and data ownership. The monolith must not become a shared collection of unrestricted cross-module table writes.
- **Risks:** Coupling may grow; enforce module ownership in code review and tests. A shared process means failures can affect multiple modules; isolate expensive/optional provider work with timeouts and later queueing only if justified.
