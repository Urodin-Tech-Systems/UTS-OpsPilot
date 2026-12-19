# UTS OpsPilot Foundation Architecture

> **Earlier foundation baseline.** This document predates the completed MVP 2 and MVP 3 modules. Treat it as background design, not a complete description of the current system. See [current architecture](README.md).

| Property | Value |
|---|---|
| Status | Proposed foundation baseline |
| Scope | Initial application foundation |
| Stack | Next.js + TypeScript, FastAPI + Python, PostgreSQL, Docker Compose |
| Related specification | [UTS OpsPilot Official System Architecture](UTS%20OpsPilot%20Official%20System%20Architecture.md) |

## Purpose and scope

This document describes the smallest maintainable foundation for OpsPilot: a real web application, API, persistent database connection, initial domain structure, identity and organisation boundaries, and automated tests. It does not prescribe every future product subsystem. Commercial billing, monitoring integrations, spatial data, vector retrieval, background processing, and production deployment are deferred until requirements justify them.

The foundation implementation now includes a Next.js/TypeScript shell, a FastAPI health API, PostgreSQL development configuration, an initial organisation/member/audit migration, and baseline automated checks. Authentication, domain workflows, and runtime tenant-isolation verification remain unimplemented. This document describes the intended architecture; implementation and acceptance status are tracked separately in the QA strategy.

## Architecture

Start with a modular monolith. One deployable FastAPI backend owns domain rules and persistence; one Next.js application provides the user interface. Organize backend code by domain capability with explicit service and repository boundaries. Keep modules in one process and one deployment until independent scaling, release cadence, or fault isolation provides a demonstrated benefit. Do not introduce microservices or event infrastructure for the foundation milestone.

```mermaid
flowchart LR
  Browser[Browser] -->|HTTPS, session| Web[Next.js web application]
  Web -->|Versioned API| API[FastAPI modular monolith]
  API --> Auth[Authentication and authorization boundary]
  API --> Domain[Organisation and initial domain modules]
  Domain --> DB[(PostgreSQL)]
  API --> Audit[Structured security and audit events]
  API -.-> Providers[Provider interfaces]
  Providers -.-> LocalAI[Ollama or later approved providers]
```

The web application must not connect directly to PostgreSQL or make authorization decisions. FastAPI is the enforcement point for identity, organization scope, permissions, input validation, and domain invariants. Publish API contracts through FastAPI's OpenAPI output and use typed request/response schemas.

## Request and data flow

1. A user authenticates through the selected identity mechanism. The backend validates the credential or token, including issuer, audience, signature, expiry, and relevant authentication state.
2. The backend constructs a trusted request principal from verified claims and resolves the active organization from authorized membership or an explicitly authorized platform role. Never accept a tenant ID in a request as proof of access.
3. Authorization checks the principal's role/permission for the requested action and organization. Tenant scope is passed explicitly through application services and data access.
4. Domain services validate the operation and use parameterized database access within a transaction where needed. Organization-owned rows carry an organization key; reads and writes are scoped by it. The initial PostgreSQL migration enables and forces row-level security using transaction-local `app.tenant_id`; application services must set that value only from a verified principal. RLS is defense in depth and does not replace application authorization. Runtime behavior must be tested using the least-privileged application role.
5. Security-relevant and privileged actions produce audit records with actor, organization, action, target, outcome, and timestamp, without credentials or sensitive payloads.
6. The API returns a minimal response; secrets and internal failure details stay out of client-visible errors.

## Components and ownership

| Component | Responsibility | Initial boundary |
|---|---|---|
| Next.js web | Pages, interaction, accessible presentation, API client | No direct database access; no trusted tenant selection |
| FastAPI API | Authentication boundary, authorization, validation, domain orchestration, OpenAPI | Modular monolith; versioned `/api/v1` routes |
| Domain modules | Organisation, membership/role foundations, and later operational capabilities | Own domain rules; avoid cross-module table coupling |
| PostgreSQL | Durable transactional application state | One primary database; organization-scoped records |
| Migration tooling | Versioned schema evolution | The foundation uses reviewed SQL files in `infra/db/migrations`, applied explicitly in ascending order; a version-aware runner remains future work |
| Provider adapters | AI and future external-service integration | Protocol/interface plus provider-specific adapter; no provider calls in domain logic |
| Docker Compose | Reproducible local development stack | Local development only; not a production security or availability design |

## Data and schema principles

- PostgreSQL is the system of record. Start with relational tables and constraints; add PostGIS or pgvector only when a concrete feature needs them.
- Use explicit primary keys, foreign keys, uniqueness constraints, indexes for known access paths, UTC timestamps, and transaction boundaries.
- Organization-owned records include an organization identifier, and relationships must prevent references across organizations where applicable.
- Use reviewed SQL migration files under `infra/db/migrations` for the foundation. Apply them explicitly as the migration/admin role in ascending order; the current scripts do not yet provide a version-aware runner. Do not rely on application startup to mutate schema. Review forward and rollback/recovery implications for each migration.
- Avoid storing secrets in ordinary domain tables or logs. Store secret references or use an appropriately protected secret mechanism when integrations are introduced.
- Synthetic data only in development and demonstrations. Seed data must be clearly labeled, deterministic where practical, and contain no real client, patient, credential, or infrastructure information.

## Authentication, authorization, and tenant boundary

Authentication establishes a verified principal; authorization decides what that principal can do. Role names are not sufficient by themselves: permissions are evaluated server-side for the requested operation and organization. Define platform administration separately from organization administration, and avoid ambient cross-tenant privileges. Any support access across organizations must be explicit, constrained, time-bounded where practical, and audited.

The identity provider, session/token format, account recovery, MFA policy, and initial user provisioning flow are open decisions. Select them before implementing authentication. Regardless of choice, tenant identity must be derived from verified identity plus authorized membership, never trusted from a browser-supplied header, query parameter, or body field.

## Provider interfaces

Define narrow application-owned protocols for capabilities that may use external providers (initially AI). Domain/application code depends on the protocol; adapters translate to provider APIs and normalize errors/results. Configuration selects an approved adapter. Treat provider output as untrusted input, apply timeouts and bounded retries, and avoid logging prompts or sensitive context by default. Ollama is the initial intended local provider, but its availability must not be required for core non-AI application functions.

## Observability and reliability

- Emit structured logs to standard output with timestamp, severity, service, environment, request/correlation ID, route, status, and duration. Do not log tokens, passwords, API keys, or unnecessary personal/tenant data.
- Provide liveness and readiness health endpoints. Readiness checks required dependencies such as PostgreSQL; liveness should not fail solely because an optional provider is unavailable.
- Record operational metrics for request rate, errors, latency, database pool saturation, and dependency health when a metrics backend is selected.
- Propagate correlation IDs across web-to-API requests. Audit events are distinct from diagnostic logs and require controlled access and retention.
- Set explicit request, database, and provider timeouts. Use graceful shutdown and connection pooling. Backup, restore, retention, alerting, and recovery objectives must be defined before production.

## Security baseline

Use environment-based local configuration and a secret store for deployed environments; never commit credentials. Apply least-privilege database credentials, parameterized queries, validated inputs, secure session/cookie settings, CSRF protections appropriate to the chosen auth flow, TLS at deployment boundaries, and dependency/image review. Avoid exposing debug mode in deployed environments. Do not connect development agents to production systems by default.

## Deployment and scaling

Docker Compose provides a local web/API/PostgreSQL development environment, with persistent local database storage and health checks. Keep application services stateless where practical so they can later be replicated. Production hosting, ingress, TLS termination, secrets, database operations, backups, availability targets, and deployment pipeline remain undecided; Compose alone is not a production architecture.

Scale first through query/index improvement, connection-pool sizing, and horizontal replication of stateless web/API processes. Add Redis, a task queue, or separate services only when measured workload or durable asynchronous processing requires them.

## Initial quality gates

The foundation milestone should include automated tests for health behavior, database connectivity and migrations, authentication/authorization boundaries, organization scoping (including cross-organization denial), and core domain behavior. Add API integration tests and a minimal frontend-to-API smoke path. Tests use isolated synthetic fixtures. A passing build alone is not acceptance evidence.

## Assumptions and open decisions

- Shared application deployment with logical organization isolation is the initial tenancy model.
- The first release needs one tenant-aware application database and no spatial/vector/queue infrastructure.
- A standards-based external identity provider may be preferable to building password and account recovery systems, but provider and hosting constraints are not yet known.
- The first three tenant-owned tables use forced PostgreSQL row-level security with transaction-local tenant context. The context must be derived from verified identity; runtime behavior still needs tests using the non-superuser application role. Extend the policy to every future tenant-owned table.
- Production data residency, retention, recovery point/time objectives, expected tenant count, data volume, and availability target are not yet specified.

## Risks and mitigations

| Risk | Mitigation / decision needed |
|---|---|
| Cross-tenant data exposure | Centralize tenant scope; negative authorization tests; audit privileged paths; consider defense-in-depth DB controls |
| Auth design chosen too late | Resolve identity provider, session model, MFA, and provisioning before implementation |
| Monolith modules become coupled | Define module ownership and service interfaces; avoid direct cross-module writes |
| Migrations damage or drift schema | Version all changes, review destructive operations, exercise migrations on disposable data, plan backups before production changes |
| Logs expose credentials or customer details | Structured logging allowlist, redaction, access controls, retention policy |
| Local Compose mistaken for production readiness | Treat production hosting and operational controls as separate architecture decisions |
| AI provider failure or unsafe output | Provider boundary, timeouts, bounded retries, output validation, no autonomous production remediation |

## Consequential exclusions

The initial release does not execute autonomous production remediation, arbitrary commands, or unattended infrastructure changes. AI may provide bounded assistance only; any future operational action requires a separately approved, permission-checked, audited human-controlled design. No real client or patient data is used in demos.
