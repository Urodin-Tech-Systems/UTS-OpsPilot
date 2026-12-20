# ADR-010: Tenant database isolation

- **Status:** Implemented and merged in MVP 1; current implementation is the production-mode per-tenant database and LOGIN-role path. Independent security/database review and production deployment qualification remain outstanding.
- **Decision:** Use a shared control plane for identity, sessions and tenant registry/routing, with a separate PostgreSQL database and tenant-specific LOGIN role for each tenant's data. Resolve tenant identity from the verified application session and server-side membership, then connect through the corresponding tenant database identity. Caller-settable GUC values are not tenant authority.
- **Context:** SEC-001 identified the risk of deriving tenant scope from caller-settable GUCs while multiple tenants shared one runtime login. The implemented per-tenant database path removes that shared-login trust assumption.
- **Consequences:** A database-level compromise is more contained to the affected tenant credentials/database. Provisioning, migrations and connection pooling are more involved. A fully compromised FastAPI process can still access the tenant credentials available to it; database superusers remain outside this boundary.
- **Defence in depth:** Forced row-level security and explicit API authorisation remain in place inside tenant databases. Shared-GUC mode is restricted to development/demo use and rejected by production settings.
- **Alternatives considered:** Shared database with tenant roles, trusted GUC assertions, and a control-plane-only identity model. The selected design combines a control plane with per-tenant data stores.

See the [current architecture overview](README.md), [tenant isolation runbook](../operations/TENANT-ISOLATION-RUNBOOK.md) and [security model](../security/README.md).
