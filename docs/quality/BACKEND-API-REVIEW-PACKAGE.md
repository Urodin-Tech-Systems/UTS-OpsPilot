# G-15 Independent backend/API review package

> **Independent review input, not an approval.** This package records evidence prepared for review. No signed independent backend/API approval is implied.

- **Date prepared:** 2026-12-14; **updated:** 2026-12-15 on consolidation into PR #3 · **Gate:** G-15 APPROVED TO PROCEED (MD, 2026-12-14)
- **Status:** PACKAGE PREPARED — independent review NOT performed; deferred until the product is sufficiently advanced; not self-certified.
- **Source baseline:** SEC-001 implementation commit `b16494b` (annotated milestone tag `v0.3.0-mvp1-internal.1`), consolidated to `main` via PR #3.

## Scope

Authentication/authorisation, tenant/organisation boundaries, API permission enforcement (route-permission register), input validation/error handling, session lifecycle/renewal/revocation, transaction boundaries, sensitive-data exposure, audit event generation, API abuse scenarios, and integration with the implemented ADR-010 tenant routing: control-plane operations (accounts, sessions, tenant registry, `control.membership_index`) stay separate from tenant-data operations; the tenant database for a request is resolved server-side from a verified session + active account + active membership + active registry row (`tenant_routing.py`), never from request parameters or client headers, and routing failures return a generic 503 without connection details. Production configuration fails closed unless `TENANT_ISOLATION_MODE=per_tenant_database` with `CONTROL_DATABASE_URL` is set (`config.py`).

## Evidence supplied

apps/api source + tests (295 passed locally at `b16494b`; Ruff clean; mandatory CI: backend lint/audit, default suite, provisioning + migration ledger check, backup/restore drill, and database-integration suites without skips including the SEC-001 adversarial suite), OpenAPI contracts, route-permission register, WEB-01/SEC-01/SEC-02 records in OPEN-DECISIONS-AND-RESOLUTIONS.md, live Nginx probe and browser E2E evidence, and the PR #3 CI run on the exact integrated HEAD. Known limitations: the application process necessarily holds access to tenant credentials through its environment (documented residual threat — per-tenant databases contain one-credential/SQL-injection blast radius, not full process compromise); the shared layout remains available for demo/development only; no independent verdict yet.

## Reviewer, findings, closure

Independent backend/API security reviewer (not the implementer). Findings in G-13 format with route/scenario refs. Closure: written verdict + fixes + regression retest. External dependency outstanding.
