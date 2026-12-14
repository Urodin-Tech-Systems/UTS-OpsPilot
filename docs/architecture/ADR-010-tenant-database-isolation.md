# ADR-010: Tenant database isolation for production

- **Status:** Accepted direction; implemented 2026-12-15 on
  `feat/sec001-tenant-isolation` (internally verified). Independent
  G-13/G-14/G-15 review and G-16 acceptance remain deferred — this ADR is
  not formally accepted for production onboarding yet.
- **Numbering note:** the task brief suggested ADR-008; ADR-008 (central
  hosting) and ADR-009 (customer-hosted) already exist, so this is **ADR-010**.
- **Context:** SEC-001 — tenant context in migrations 0001–0012 derives from
  caller-settable GUCs under one shared `opspilot_app` login.
  [SEC-001 production remediation](../security/SEC-001-PRODUCTION-REMEDIATION.md)
  compares options A–D with a 10-scenario threat model and PoC evidence.
- **Decision (proposed):** Option D — shared control plane (identity,
  sessions, tenant registry) + per-tenant PostgreSQL databases with
  per-tenant LOGIN roles for tenant data. Tenant identity is derived from the
  authenticated connection (database + login role), resolved server-side from
  the verified session; caller-settable GUCs are never authority.
- **Consequences:** positive — GUC forgery inert, SQLi/stolen-credential blast
  radius per tenant, per-tenant suspension/backup; negative — migration and
  pooling complexity, per-tenant provisioning automation required, cross-tenant
  reporting moves to control-plane/derived stores. Compromised FastAPI and
  DBA/superuser remain out of this control's scope (staged mitigations in the
  migration plan; independent G-14 review required).
- **Alternatives rejected:** A (roles in shared DB) — weaker boundary, all
  credentials in one DB; B (trusted GUC context) — security reduces to
  assertion-key handling, forgeable if naively built; C alone — no control
  plane for identity/registry. C's data-store mechanism is retained inside D.
