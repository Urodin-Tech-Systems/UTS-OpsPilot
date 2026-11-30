# RUNBOOK-002: Legacy membership to account reconciliation

- **Status:** Operational procedure for local/non-production use. Not a release approval.
- **Scope:** Release 0.2A identity/session database foundation (migrations `0001`–`0003`).
- **Audience:** An operator with controlled administrative database access.
- **Procedure:** [`infra/db/operations/reconcile_legacy_memberships.sql`](../../infra/db/operations/reconcile_legacy_memberships.sql)

## Purpose and trust boundary

Release 0.1 stored `organisation_members.identity_subject` without an issuer and
without an `account_id`. Migration `0003` adds a nullable
`organisation_members.account_id` reference to `auth.accounts`, but deliberately
does not map legacy rows. This runbook links selected legacy membership rows to
already-established local accounts through an **explicit, operator-supplied
trusted mapping**.

The procedure never:

- links accounts by email address;
- treats a legacy `identity_subject` as proof of a newly authenticated identity;
- creates accounts, external identities, memberships, roles, or sessions;
- changes email, display name, role, status, or any other membership field;
- deletes or rewrites existing audit records.

The operator is responsible for verifying that the legacy subject and the
account belong to the same person or organisation. `evidence_reference` records
that verification. Email equality is not evidence.

## Prerequisites

1. Migrations `0001`, `0002`, and `0003` are recorded in `schema_migrations`.
2. The runtime roles were provisioned with
   [`infra/db/provision/10_provision_roles.sql`](../../infra/db/provision/10_provision_roles.sql).
3. The target `auth.accounts` rows already exist and are the accounts the
   operator intends to link. This procedure does not create them.
4. The operator has administrative database access that owns or can bypass row
   level security on `organisations`, `organisation_members`, and
   `audit_events`. In the local Compose setup this is the configured
   `POSTGRES_USER` admin role. Do **not** run the procedure as `opspilot_app` or
   `opspilot_auth_login`.
5. Use a disposable or approved non-production database. Back up any database
   that contains data you cannot recreate.

## Input contract

Create a session-local mapping table in the same `psql` session. The table name
and columns are fixed:

```sql
CREATE TEMP TABLE legacy_account_map (
    organisation_id    uuid NOT NULL,
    identity_subject   text NOT NULL,
    account_id         uuid NOT NULL,
    evidence_reference text NOT NULL
);
```

`identity_subject` is matched together with `organisation_id`, because Release
0.1 uniqueness is scoped to the organisation. The same subject string mapped to
different accounts in the same batch is rejected as ambiguous.

## Synthetic example input

All identifiers below are synthetic placeholders.

```sql
CREATE TEMP TABLE legacy_account_map (
    organisation_id    uuid NOT NULL,
    identity_subject   text NOT NULL,
    account_id         uuid NOT NULL,
    evidence_reference text NOT NULL
);

INSERT INTO legacy_account_map
    (organisation_id, identity_subject, account_id, evidence_reference)
VALUES
    ('11111111-1111-4111-8111-111111111111',
     'legacy-subject-alpha',
     '22222222-2222-4222-8222-222222222222',
     'CHG-2026-0001 / synthetic identity verification'),
    ('11111111-1111-4111-8111-111111111111',
     'legacy-subject-bravo',
     '33333333-3333-4333-8333-333333333333',
     'CHG-2026-0001 / synthetic identity verification'),
    ('44444444-4444-4444-8444-444444444444',
     'legacy-subject-alpha',
     '22222222-2222-4222-8222-222222222222',
     'CHG-2026-0002 / same person in a second organisation');
```

## Dry run (default)

Dry run performs every validation but changes no rows and writes no audit
events.

```powershell
docker compose exec -T db psql -U "$env:POSTGRES_USER" -d "$env:POSTGRES_DB" `
  -v ON_ERROR_STOP=1 `
  -v reconcile_apply=false `
  -v reconcile_batch=RECON-2026-11-27-001 `
  -f /operations/reconcile_legacy_memberships.sql
```

Example synthetic output (pipe-delimited when `-A -t -F '|'` is used):

```text
11111111-1111-4111-8111-111111111111|legacy-subject-alpha|22222222-2222-4222-8222-222222222222|<member-id>||would_link|dry run: no rows modified
11111111-1111-4111-8111-111111111111|legacy-subject-bravo|33333333-3333-4333-8333-333333333333|<member-id>||would_link|dry run: no rows modified
44444444-4444-4444-8444-444444444444|legacy-subject-alpha|22222222-2222-4222-8222-222222222222|<member-id>||would_link|dry run: no rows modified
```

`would_link` means the row passed validation and would be linked on apply.
`unchanged` means the membership is already linked to the requested account.

## Apply

Run the same command with `-v reconcile_apply=true`. The run is a single
transaction. If any validation fails, the entire run rolls back, including all
updates and audit inserts.

```powershell
docker compose exec -T db psql -U "$env:POSTGRES_USER" -d "$env:POSTGRES_DB" `
  -v ON_ERROR_STOP=1 `
  -v reconcile_apply=true `
  -v reconcile_batch=RECON-2026-11-27-001 `
  -f /operations/reconcile_legacy_memberships.sql
```

Example synthetic output:

```text
11111111-1111-4111-8111-111111111111|legacy-subject-alpha|22222222-2222-4222-8222-222222222222|<member-id>||linked|membership linked; tenant audit event written
11111111-1111-4111-8111-111111111111|legacy-subject-bravo|33333333-3333-4333-8333-333333333333|<member-id>||linked|membership linked; tenant audit event written
44444444-4444-4444-8444-444444444444|legacy-subject-alpha|22222222-2222-4222-8222-222222222222|<member-id>||linked|membership linked; tenant audit event written
```

For each newly linked membership the procedure appends a tenant audit event:

| Field | Value |
|---|---|
| `organisation_id` | Membership organisation |
| `actor_member_id` | `NULL` (operator action, not a tenant member) |
| `action` | `identity.legacy_account_linked` |
| `entity_type` | `organisation_member` |
| `entity_id` | Membership ID |
| `request_id` | `reconcile_batch` value |
| `details` | Procedure name, batch and evidence references, account ID, legacy subject |

The details intentionally exclude email addresses, tokens, digests, and other
secrets. The global `auth.global_audit_events` table is not used because its
`event_type` check constraint in migration `0003` only permits
`login_succeeded`, `login_failed`, `session_revoked`, and `session_rotated`.
Adding a reconciliation event type would require a separately reviewed
migration. This is a documented limitation, not a reason to bypass audit.

## Idempotence and repeated execution

Re-running the same mapping reports `unchanged` for already-linked memberships
and writes no duplicate audit event. It does not modify `updated_at` for those
rows.

## Validation and failure behavior

The procedure rejects the whole batch when it finds any of the following:

- a missing or blank organisation, subject, account, or evidence reference;
- the same organisation and legacy subject mapped to different accounts;
- the same legacy subject mapped to different accounts anywhere in the batch;
- the same account mapped to multiple legacy subjects within one organisation;
- a referenced account that does not exist;
- a referenced legacy membership that does not exist;
- a membership already linked to a different account;
- an account already linked to a different membership in the same organisation.

Conflicts raise SQLSTATE `22023` with the full list of conflict messages. If a
membership changes concurrently between validation and update, the procedure
aborts with SQLSTATE `40001` so the operator can review and rerun. No partial
update or partial audit write is committed.

## Verification queries

After apply, verify the intended rows and audit evidence:

```sql
SELECT id, organisation_id, identity_subject, account_id
  FROM organisation_members
 WHERE identity_subject IN ('legacy-subject-alpha', 'legacy-subject-bravo')
 ORDER BY organisation_id, identity_subject;

SELECT organisation_id, entity_id, request_id, details
  FROM audit_events
 WHERE action = 'identity.legacy_account_linked'
 ORDER BY occurred_at, id;
```

Verify that unrelated data is unchanged:

```sql
SELECT count(*) FROM organisations;
SELECT count(*) FROM organisation_members;
SELECT count(*) FROM audit_events WHERE action <> 'identity.legacy_account_linked';
```

## Recovery

- If a dry run is wrong, correct `legacy_account_map` and rerun; dry run makes
  no changes.
- If an applied mapping is wrong, do not edit audit history. Disable the
  affected account or membership through an approved administrative procedure,
  record the corrective action, and use a new reconciliation batch only after
  independent verification.
- Prefer forward correction. Restore from a verified backup only under the
  approved recovery procedure for the environment.

## Related documents

- [Database setup and roles](../../infra/db/README.md)
- [First administrator provisioning](RUNBOOK-001-first-administrator-provisioning.md)
- [Identity and access architecture](../architecture/identity-access-architecture.md)
- [Tenant GUC residual risk](../security/SEC-001-tenant-guc-residual-risk.md)
