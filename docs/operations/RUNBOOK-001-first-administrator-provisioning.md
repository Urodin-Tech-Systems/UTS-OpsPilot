# RUNBOOK-001: First administrator provisioning ceremony

- **Status:** Operational draft for local/non-production use. Not a release approval.
- **Scope:** Release 0.2A identity/session database foundation (migrations `0001`–`0003`).
- **Audience:** A named operator with controlled administrative database access and an independent reviewer.
- **Related:** [ADR-005](../architecture/ADR-005-identity-provider-and-session-boundary.md), [ADR-006](../architecture/ADR-006-platform-control-plane.md), [Identity and access architecture](../architecture/identity-access-architecture.md), [Database setup](../../infra/db/README.md).

## Current foundation and important limitation

Migrations `0001`–`0003` provide:

- `auth.accounts` — local account lifecycle (`pending`, `active`, `disabled`).
- `auth.external_identities` — unique `(issuer, subject)` mapping to an account.
- `auth.web_sessions` — opaque session digest and database-derived expiry.
- `auth.global_audit_events` — identity/session audit events.
- `organisation_members.account_id` — nullable link from a tenant membership to
  an account.
- Organisation roles `owner`, `admin`, `member`, and `viewer` on
  `organisation_members`.

They do **not** provide:

- a platform staff record;
- a platform role or permission catalogue;
- a `platform.*` schema, table, function, or permission;
- a platform audit stream separate from tenant audit;
- any supported way to grant cross-tenant or platform-wide authority.

Therefore **the current database foundation cannot establish a platform
administrator.** An organisation `owner` is an organisation authority only; it
must never be treated as a platform administrator. Do not invent a platform
role, table, function, or permission to work around this gap.

The first-account ceremony below establishes a local account, a verified
external identity, and (where appropriate) an organisation membership. Platform
administrator authority requires the future implementation described in
[Required future implementation](#required-future-implementation).

## 1. Required administrative database access

Use a controlled administrative connection that owns the database objects or
can bypass row level security for the bootstrap transaction. In the local
Compose setup this is the configured `POSTGRES_USER` admin role.

Do not use:

- `opspilot_app` — tenant runtime; no auth schema or auth table access;
- `opspilot_auth_login` — auth runtime; can execute approved auth functions but
  cannot insert accounts or external identities.

Record the operator name, date, environment, and change/approval reference
outside the database. Do not place passwords, tokens, cookies, session
digests, or real identity-provider secrets in this runbook, shell history, or
audit details.

## 2. Role provisioning and migration prerequisites

From the repository root, start the local database and apply the idempotent
role provisioning and migrations in order:

```powershell
docker compose up -d db
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /provision/10_provision_roles.sql'
docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /migrations/0001_organisation_members.sql
docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /migrations/0002_runtime_role_privileges.sql
docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /migrations/0003_identity_session_foundation.sql
```

Confirm the ledger before continuing:

```sql
SELECT version, applied_at
  FROM schema_migrations
 ORDER BY version;
```

Expected versions: `0001_organisation_members`,
`0002_runtime_role_privileges`, `0003_identity_session_foundation`.

Do not apply `0003` twice; it is intentionally one-shot and raises an error if
already recorded.

## 3. Create the first local account

Verify the person's identity and the exact provider `(issuer, subject)` out of
band. Create an active local account with a synthetic or real UUID supplied by
the operator. The database generates a UUID if omitted, but an explicit UUID
makes the ceremony reproducible in non-production.

```sql
BEGIN;

INSERT INTO auth.accounts (id, status)
VALUES ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'active');

COMMIT;
```

Replace the placeholder UUID with the approved value. Do not create a password;
OpsPilot does not store passwords in this design. If the account must start
disabled, insert `status = 'disabled'` with `disabled_at = now()` instead.

## 4. Establish the first verified external identity

Insert exactly one verified mapping for the account. The issuer and subject
must come from a validated provider response, not from a request parameter,
email address, or guess.

```sql
BEGIN;

INSERT INTO auth.external_identities (account_id, issuer, subject)
VALUES (
    'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    'https://issuer.example.invalid',
    'synthetic-subject-alpha'
);

COMMIT;
```

`(issuer, subject)` is unique. If a conflicting mapping already exists, stop
and investigate; do not update or overwrite it as part of this ceremony.

If the person also needs an organisation role, create or link the membership
separately under tenant authorisation. For a new organisation, use an approved
organisation-creation procedure. For an existing legacy membership, use
[RUNBOOK-002](RUNBOOK-002-legacy-account-reconciliation.md) with an explicit
trusted mapping. Do not infer membership from email.

## 5. Initial platform-administrator authority

**Not supported by the current schema.** No `platform` role, table, function, or
permission exists. Do not:

- add `platform_admin` to `organisation_members.role` (its check constraint only
  permits `owner`, `admin`, `member`, `viewer`);
- create an ad-hoc table or function in the live database outside a reviewed
  migration;
- grant `BYPASSRLS`, superuser, or broad cross-tenant access to a runtime role;
- treat organisation `owner` as a platform administrator.

Record in the ceremony evidence that platform authority was not granted because
the foundation does not implement it.

### Required future implementation

A future, separately reviewed migration and API slice must add at least:

1. A platform staff record separate from organisation membership.
2. A platform role/permission binding with deny-by-default named permissions
   (for example the proposed `platform.*` catalogue in
   [ADR-006](../architecture/ADR-006-platform-control-plane.md)).
3. A one-time, audited bootstrap path that refuses an existing or conflicting
   binding and does not expose a public first-admin HTTP endpoint.
4. Platform audit evidence for staff and role changes.
5. Negative tests proving organisation roles cannot obtain platform authority
   and runtime credentials cannot provision platform administrators.

Until that exists, there is no legitimate platform-administrator provisioning
ceremony.

## 6. Verify the first account can authenticate

The OIDC/session HTTP boundary is implemented in the FastAPI application (see
[Identity and access architecture](../architecture/identity-access-architecture.md)),
but no provider is selected or deployed, so this runbook verifies the database
authentication boundary with synthetic values. It does not prove a real browser
or provider login.

As the auth runtime role (`opspilot_auth_login`), confirm the resolver returns
exactly the active account:

```sql
SELECT account_id, account_status
  FROM auth.resolve_verified_identity(
      'https://issuer.example.invalid',
      'synthetic-subject-alpha'
  );
```

Expected: one row with the account UUID and `active`.

Create a session with a synthetic 32-byte digest and a request UUID:

```sql
SELECT session_id, account_id, idle_expires_at, absolute_expires_at
  FROM auth.create_session(
      'https://issuer.example.invalid',
      'synthetic-subject-alpha',
      decode(repeat('00', 32), 'hex'),
      'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
  );
```

Expected: one row; expiry is derived by the database. Validate it:

```sql
SELECT session_id, account_id
  FROM auth.validate_session(decode(repeat('00', 32), 'hex'));
```

Expected: one live session row. Then revoke it:

```sql
SELECT auth.revoke_session(
    decode(repeat('00', 32), 'hex'),
    'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
    'bootstrap_verification'
);
```

Expected: `t`. A second revoke returns `f`.

Inspect the audit evidence as the administrative role:

```sql
SELECT event_type, outcome, actor_account_id, request_id, reason_code
  FROM auth.global_audit_events
 WHERE request_id IN (
     'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
     'cccccccc-cccc-4ccc-8ccc-cccccccccccc'
 )
 ORDER BY created_at;
```

Expected: `login_succeeded` and `session_revoked`, with no token, digest, or
cookie values in any column.

## 7. Verify ordinary runtime access cannot provision administrators

As `opspilot_app`, confirm no auth schema or auth table access and no auth
function execution. Each statement must fail with insufficient privilege
(SQLSTATE `42501`):

```sql
SELECT * FROM auth.accounts LIMIT 1;
SELECT * FROM auth.external_identities LIMIT 1;
SELECT * FROM auth.resolve_verified_identity('issuer', 'subject');
```

As `opspilot_auth_login`, confirm the role can execute the public auth boundary
but cannot insert accounts or identities:

```sql
-- Expected to succeed with zero rows for an unknown identity.
SELECT * FROM auth.resolve_verified_identity('unknown', 'unknown');

-- Expected to fail with SQLSTATE 42501.
INSERT INTO auth.accounts (status) VALUES ('active');
INSERT INTO auth.external_identities (account_id, issuer, subject)
VALUES ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'issuer', 'subject');
```

Also confirm there is no platform provisioning surface:

```sql
SELECT nspname FROM pg_namespace WHERE nspname IN ('platform', 'security');
-- Expected: no platform schema rows from this foundation.
```

No runtime role may assume an owner or migrator role:

```sql
SET ROLE opspilot_migrator;          -- expected SQLSTATE 42501
SET ROLE opspilot_session_fn_owner;  -- expected SQLSTATE 42501
```

## 8. Audit evidence and recovery

Record in the ceremony evidence:

- operator and independent reviewer;
- environment and database name;
- approval/change reference;
- account UUID, issuer, and subject (subject only if policy permits);
- request IDs used for session verification;
- migration ledger output;
- confirmation that platform authority was **not** granted;
- confirmation that no secrets were printed or stored.

Audit sources:

- `auth.global_audit_events` — login success/failure, session rotation, and
  revocation;
- `audit_events` — tenant events, including any membership reconciliation.

Recovery:

- Disable a compromised account (`status = 'disabled'`, `disabled_at = now()`)
  through an approved administrative procedure; existing sessions stop
  validating because `validate_session` requires an active account.
- Revoke known session digests with `auth.revoke_session` where available; a
  revoke-all operator procedure is not implemented in this release.
- Remove or replace a compromised external identity only through an approved
  identity-recovery procedure with evidence. Do not auto-link by email.
- Prefer forward correction. Restore from a verified backup only under the
  approved environment recovery procedure.
- Record all recovery actions and preserve audit history.

## Related documents

- [Database setup and roles](../../infra/db/README.md)
- [Legacy membership reconciliation](RUNBOOK-002-legacy-account-reconciliation.md)
- [Tenant GUC residual risk](../security/SEC-001-tenant-guc-residual-risk.md)
- [Release 0.2A architecture closure](../architecture/RELEASE-0.2A-ARCHITECTURE-CLOSURE.md)
