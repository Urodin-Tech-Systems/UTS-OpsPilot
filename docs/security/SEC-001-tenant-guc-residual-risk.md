# SEC-001: Tenant GUC residual risk

- **Status:** Accepted residual risk for Release 0.2A non-production implementation. The Managing Director explicitly accepted the documented risk; tighter database-layer binding will be revisited only if enterprise compliance requires it.
- **Date:** 2026-11-27
- **Acceptance date:** 2026-11-29
- **Scope:** PostgreSQL row level security (RLS) tenant context in migrations `0001`, `0002`, and `0003` (the scope explicitly accepted by the Managing Director on 2026-11-29). Migration `0005` (Inventory Core) additionally puts `sites` and `assets` under the same forgeable-GUC policies with `SELECT, INSERT, UPDATE` grants to `opspilot_app` (no `DELETE`); migration `0008` later revoked the `DELETE` grant on `organisations`/`organisation_members` left by `0002`. The `0005` extension is recorded here explicitly so the independent Security/Database reviewers (gates G-13/G-14) disposition it; this document does **not** claim a separate MD acceptance for `0005`, and none is recorded (DB-CL-03).
- **Related:** [ADR-002](../architecture/ADR-002-verified-tenant-context-and-rbac.md), [ADR-005](../architecture/ADR-005-identity-provider-and-session-boundary.md), [Identity and access architecture](../architecture/identity-access-architecture.md), [Release 0.2A architecture closure](../architecture/RELEASE-0.2A-ARCHITECTURE-CLOSURE.md).

## Risk statement

PostgreSQL custom GUCs are caller-settable. Any caller that can execute SQL as
the tenant runtime role `opspilot_app` can set:

- `app.tenant_id`
- `app.user_id`

through `SET`, `SET LOCAL`, or `set_config()`. The tenant RLS policies in
migrations `0001` and `0003` read these values with `current_setting(...)` and
trust them. The values are therefore **not authentication proof** and are not a
cryptographic tenant boundary.

## Demonstrated scope

A caller with SQL execution under `opspilot_app` can forge a tenant GUC and
access the corresponding tenant-scoped records that the role is granted:

- Set `app.tenant_id` to any organisation UUID and read or write
  `organisations`, `organisation_members`, and `audit_events` rows for that
  organisation, subject to the role's existing column and command grants.
- Set `app.user_id` to any account UUID and read `organisation_members` rows
  whose `account_id` matches that value through the self-membership `SELECT`
  predicate added by migration `0003`.
- Read active `organisations` metadata for an organisation where the forged
  `app.user_id` matches an active membership through the
  `organisations_select` membership-exists predicate.
- Forge `app.tenant_id` to read or write `sites` and `assets` rows for any
  organisation (migration `0005`, `SELECT`/`INSERT`/`UPDATE` only; archive is
  an `UPDATE`). After migration `0008`, `DELETE` on `organisations` and
  `organisation_members` is no longer granted to `opspilot_app` at all.

This is demonstrated by the integration tests that set these GUCs directly as
`opspilot_app` and observe policy-scoped access, for example
`tests/test_identity_database.py::test_self_membership_read_is_discovery_only`
and the tenant RLS suite in `tests/test_database_rls.py`. Those tests prove
policy behavior under a supplied context; they do not prove authenticated
tenant isolation and must not be cited as such.

## Explicitly out of scope for this risk

A caller with only `opspilot_app` SQL execution cannot:

- read or write `auth.accounts`, `auth.external_identities`,
  `auth.web_sessions`, or `auth.global_audit_events` directly;
- execute the `auth.*` functions;
- create, validate, rotate, or revoke a session;
- establish a verified external identity or a platform authority.

Those boundaries are separate grants and function ownership controls. A
compromised FastAPI process or a caller holding the auth credential would have
additional capabilities; this document does not claim otherwise.

## Required control statement

GUC values are not authentication. FastAPI must derive tenant context only after
all of the following, in order:

1. a verified identity or a validated opaque session;
2. an active local account;
3. an active organisation membership loaded from the database;
4. a server-side authorization/permission check for the requested operation.

FastAPI must set `app.user_id` only from the validated account and
`app.tenant_id` only from the validated membership row. It must never set either
value directly from a request field, header, cookie payload, or provider claim.
The request transaction must be closed before returning the connection, and
commit/rollback must clear transaction-local context.

RLS remains defence in depth: it catches missing predicates and accidental
cross-tenant queries. It does not contain arbitrary SQL execution under the
runtime credential and does not replace authentication, authorization,
parameterized SQL, least privilege, or safe query construction.

## Decision status

- The Managing Director **accepted** this documented residual risk for Release
  0.2A on 2026-11-29.
- The acceptance applies to the non-production implementation. It does not
  authorize deployment, production activation, or Release 0.2 acceptance.
- The acceptance does not redesign the RLS architecture and does not weaken any
  existing policy or grant.
- Database-layer binding will be revisited only if enterprise compliance
  requires a stronger guarantee. Any such change must be a separate reviewed
  migration and threat-model update.

## Related evidence

- `infra/db/migrations/0001_organisation_members.sql` — initial tenant policies.
- `infra/db/migrations/0003_identity_session_foundation.sql` — command-specific
  policies and the self-membership `SELECT` predicate.
- `tests/test_identity_database.py` — runtime-role policy behavior and
  self-membership discovery tests.
- `tests/test_database_rls.py` — tenant RLS integration tests (opt-in, requires
  `DATABASE_URL`).

## MD extension decision — 2026-12-12

- On **2026-12-12** the Managing Director explicitly approved extending the
  SEC-001 acceptance recorded above from migrations `0001`–`0003` to
  migrations **`0001`–`0005`**, limited to the non-production Release 0.2A
  scope under the agreed conditions.
- This extension covers migration `0005` (Inventory Core: `sites`/`assets`
  under the same forgeable-GUC policies, `SELECT`/`INSERT`/`UPDATE` only).
  It resolves the previously recorded absence of a separate MD acceptance
  for `0005` (DB-CL-03) and the G-13/G-14 conditions referring to it.
- **Limits (unchanged):** non-production only; synthetic/test data only; no
  production deployment and no sensitive tenant data. This decision does not
  authorise production activation or Release 0.2 acceptance, and it does not
  alter any other risk boundary in this document: GUC values remain
  non-authentication, the `opspilot_app` capability limits under
  "Explicitly out of scope" are unchanged, and all production blockers
  (tighter database-layer tenant binding, shared-process credential
  separation, and related pre-production items) remain open.
- Historical record preserved: the 2026-11-29 acceptance and its original
  `0001`–`0003` scope statement above are not rewritten by this extension.

## Addendum - 2026-12-14 MD decision (investigation/design approved)

The Managing Director on 2026-12-14 approved proceeding with remediation investigation and design for production use, and delegated the technical recommendation. SEC-001 must not be preserved as an accepted production residual risk. Investigation outcome: docs/security/SEC-001-PRODUCTION-REMEDIATION.md recommends Option D hybrid (shared control plane + per-tenant databases/logins, ADR-010 Proposed), proven 9/9 on an isolated disposable PostgreSQL PoC (docs/quality/evidence/sec001/). No migration 0001-0012 change and no application architecture change were made in this investigation. The 2026-11-29 and 2026-12-12 non-production acceptances above remain historical and unchanged in scope.
