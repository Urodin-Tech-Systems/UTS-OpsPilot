# ADR-002: Derive tenant scope from verified identity

- **Status:** Accepted security invariant; implementation choices pending
- **Date:** 2026-11-24
- **Context:** OpsPilot is multi-tenant and handles organization-owned operational data. A client-controlled organization identifier cannot establish authorization.
- **Decision:** FastAPI validates the authentication credential and constructs a trusted principal. The active organization is resolved from verified identity and authorized membership (or an explicitly authorized platform role). Every protected operation authorizes the requested permission within that organization and scopes data access server-side. Client-supplied tenant IDs are selectors at most and must be checked against membership. Privileged and cross-organization support actions are explicit and audited.
- **Options considered:** Trust tenant ID from request; infer tenant from unverified token claims; validate identity and membership server-side.
- **Rationale:** Verified identity plus membership checks prevents a caller from changing a header, URL, or body field to access another organization. Server-side role/permission checks keep the UI from becoming a security boundary.
- **Consequences:** Authentication middleware and tenant-aware service/repository interfaces are foundational. The initial PostgreSQL migration enables forced row-level security for the first organization-owned tables using transaction-local tenant context. Context must be set only from a verified principal in a centralized transaction boundary. Add negative tests for cross-tenant reads and writes using the non-superuser runtime role. RLS is defense in depth and does not replace application checks.
- **Open decisions:** Identity provider, session/token format, MFA, provisioning, role/permission model, and support-access workflow. Resolve before authentication implementation.
- **Risks:** A missed scope filter or excessive platform privilege can expose tenant data. Centralize the enforcement path, minimize privileged access, audit it, and test every access pattern.
