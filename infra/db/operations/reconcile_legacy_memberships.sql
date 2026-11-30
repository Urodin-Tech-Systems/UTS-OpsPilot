-- reconcile_legacy_memberships
--
-- Operator-assisted, explicit reconciliation of Release 0.1 organisation
-- membership rows to Release 0.2 identity accounts.
--
-- Purpose
--   Link legacy organisation_members rows (identity_subject, no account_id) to
--   newly established auth.accounts rows through an explicit, trusted mapping.
--   This procedure never links by email and never infers a mapping from the
--   legacy identity_subject alone.
--
-- Preconditions
--   * Migrations 0001, 0002 and 0003 have been applied.
--   * Run as an administrative role that owns or can bypass RLS on the tenant
--     tables (for example the local Compose admin role). Do not run this as
--     opspilot_app or opspilot_auth_login.
--   * The caller has created and populated pg_temp.legacy_account_map in the
--     same psql session:
--
--       CREATE TEMP TABLE legacy_account_map (
--           organisation_id    uuid NOT NULL,
--           identity_subject   text NOT NULL,
--           account_id         uuid NOT NULL,
--           evidence_reference text NOT NULL
--       );
--
--       INSERT INTO legacy_account_map
--           (organisation_id, identity_subject, account_id, evidence_reference)
--       VALUES
--           ('11111111-1111-4111-8111-111111111111',
--            'legacy-subject-alpha',
--            '22222222-2222-4222-8222-222222222222',
--            'CHG-2026-0001 / approved identity evidence');
--
--   * evidence_reference records the trusted mapping evidence (ticket,
--     approval, verification record). It must be non-blank.
--
-- psql variables
--   reconcile_apply   false (default) = dry run; true = apply and commit.
--   reconcile_batch   Required non-blank batch/evidence reference recorded in
--                     every audit event. Example: RECON-2026-11-27-001.
--
-- Safety model
--   * The entire run is one transaction. Any validation conflict raises an
--     error and rolls the whole run back.
--   * Dry run performs the same validation and reports proposed changes but
--     never modifies rows or writes audit events.
--   * Re-running an applied mapping is idempotent: already-linked rows are
--     reported as unchanged and receive no second audit event.
--   * Only organisation_members.account_id and updated_at are changed. All
--     other membership data and all existing audit rows are preserved.
--   * A tenant audit_events row is written for each newly linked membership.
--     auth.global_audit_events is not used because its event_type enum does not
--     include a reconciliation event in migration 0003.
--
-- Example (PowerShell, from the repository root):
--
--   docker compose exec -T db psql -U "$env:POSTGRES_USER" -d "$env:POSTGRES_DB" \
--     -v ON_ERROR_STOP=1 -v reconcile_apply=false \
--     -v reconcile_batch=RECON-2026-11-27-001 \
--     -f /operations/reconcile_legacy_memberships.sql
--
--   The operator must first create and populate pg_temp.legacy_account_map in
--   the same interactive session. See
--   docs/operations/RUNBOOK-002-legacy-account-reconciliation.md.

\set ON_ERROR_STOP on

\if :{?reconcile_apply}
\else
    \set reconcile_apply false
\endif

\if :{?reconcile_batch}
\else
    \set reconcile_batch ''
\endif

BEGIN;

SET LOCAL opspilot.reconcile.apply = :'reconcile_apply';
SET LOCAL opspilot.reconcile.batch = :'reconcile_batch';

CREATE TEMP TABLE reconcile_input ON COMMIT DROP AS
SELECT organisation_id,
       identity_subject,
       account_id,
       min(evidence_reference) AS evidence_reference
  FROM legacy_account_map
 GROUP BY organisation_id, identity_subject, account_id;

CREATE TEMP TABLE reconcile_errors (message text) ON COMMIT DROP;

INSERT INTO reconcile_errors
SELECT format('mapping row has a missing or blank %s', blank.column_name)
  FROM (
        SELECT 'organisation_id' AS column_name
          FROM reconcile_input
         WHERE organisation_id IS NULL
        UNION ALL
        SELECT 'identity_subject'
          FROM reconcile_input
         WHERE identity_subject IS NULL OR btrim(identity_subject) = ''
        UNION ALL
        SELECT 'account_id'
          FROM reconcile_input
         WHERE account_id IS NULL
        UNION ALL
        SELECT 'evidence_reference'
          FROM reconcile_input
         WHERE evidence_reference IS NULL OR btrim(evidence_reference) = ''
       ) AS blank;

INSERT INTO reconcile_errors
SELECT format(
           'organisation %s identity subject %L is mapped to multiple accounts: %s',
           organisation_id,
           identity_subject,
           string_agg(DISTINCT account_id::text, ', ' ORDER BY account_id::text)
       )
  FROM reconcile_input
 GROUP BY organisation_id, identity_subject
HAVING count(DISTINCT account_id) > 1;

INSERT INTO reconcile_errors
SELECT format(
           'identity subject %L is mapped to multiple accounts in this batch: %s',
           identity_subject,
           string_agg(DISTINCT account_id::text, ', ' ORDER BY account_id::text)
       )
  FROM reconcile_input
 GROUP BY identity_subject
HAVING count(DISTINCT account_id) > 1;

INSERT INTO reconcile_errors
SELECT format(
           'account %s is mapped to multiple identity subjects in organisation %s: %s',
           account_id,
           organisation_id,
           string_agg(DISTINCT identity_subject, ', ' ORDER BY identity_subject)
       )
  FROM reconcile_input
 GROUP BY organisation_id, account_id
HAVING count(DISTINCT identity_subject) > 1;

INSERT INTO reconcile_errors
SELECT format(
           'account %s for organisation %s identity subject %L does not exist',
           input.account_id,
           input.organisation_id,
           input.identity_subject
       )
  FROM reconcile_input AS input
  LEFT JOIN auth.accounts AS account ON account.id = input.account_id
 WHERE account.id IS NULL;

INSERT INTO reconcile_errors
SELECT format(
           'legacy membership not found for organisation %s identity subject %L',
           input.organisation_id,
           input.identity_subject
       )
  FROM reconcile_input AS input
 WHERE NOT EXISTS (
        SELECT 1
          FROM organisation_members AS member
         WHERE member.organisation_id = input.organisation_id
           AND member.identity_subject = input.identity_subject
       );

INSERT INTO reconcile_errors
SELECT format(
           'membership %s is already linked to account %s, not %s',
           member.id,
           member.account_id,
           input.account_id
       )
  FROM reconcile_input AS input
  JOIN organisation_members AS member
    ON member.organisation_id = input.organisation_id
   AND member.identity_subject = input.identity_subject
 WHERE member.account_id IS NOT NULL
   AND member.account_id <> input.account_id;

INSERT INTO reconcile_errors
SELECT format(
           'account %s is already linked to a different membership %s in organisation %s',
           input.account_id,
           other_member.id,
           input.organisation_id
       )
  FROM reconcile_input AS input
  JOIN organisation_members AS member
    ON member.organisation_id = input.organisation_id
   AND member.identity_subject = input.identity_subject
  JOIN organisation_members AS other_member
    ON other_member.organisation_id = input.organisation_id
   AND other_member.account_id = input.account_id
   AND other_member.id <> member.id;

DO $check$
DECLARE
    v_apply       boolean;
    v_batch       text;
    v_error_count integer;
    v_errors      text;
BEGIN
    v_apply := current_setting('opspilot.reconcile.apply')::boolean;
    v_batch := current_setting('opspilot.reconcile.batch');

    IF v_batch IS NULL OR btrim(v_batch) = '' THEN
        RAISE EXCEPTION
            'reconcile_batch must be a non-blank batch/evidence reference'
            USING ERRCODE = '22023';
    END IF;

    IF to_regclass('pg_temp.legacy_account_map') IS NULL THEN
        RAISE EXCEPTION
            'create and populate pg_temp.legacy_account_map before running this procedure'
            USING ERRCODE = '22023';
    END IF;

    EXECUTE
        'SELECT count(*), string_agg(message, E''\n'' ORDER BY message) '
        'FROM reconcile_errors'
      INTO v_error_count, v_errors;

    IF v_error_count > 0 THEN
        RAISE EXCEPTION
            'legacy account reconciliation rejected (% conflict(s)): %',
            v_error_count,
            v_errors
            USING ERRCODE = '22023';
    END IF;
END
$check$;

CREATE TEMP TABLE reconcile_candidates ON COMMIT DROP AS
SELECT input.organisation_id,
       input.identity_subject,
       input.account_id AS requested_account_id,
       input.evidence_reference,
       member.id AS member_id,
       member.account_id AS current_account_id
  FROM reconcile_input AS input
  JOIN organisation_members AS member
    ON member.organisation_id = input.organisation_id
   AND member.identity_subject = input.identity_subject;

CREATE TEMP TABLE reconcile_linked (
    member_id          uuid PRIMARY KEY,
    organisation_id    uuid NOT NULL,
    account_id         uuid NOT NULL,
    identity_subject   text NOT NULL,
    requested_account_id uuid NOT NULL,
    evidence_reference text NOT NULL
) ON COMMIT DROP;

\if :reconcile_apply
WITH updated AS (
    UPDATE organisation_members AS member
       SET account_id = candidate.requested_account_id,
           updated_at = now()
      FROM reconcile_candidates AS candidate
     WHERE member.id = candidate.member_id
       AND candidate.current_account_id IS NULL
       AND member.account_id IS NULL
    RETURNING member.id AS member_id,
              member.organisation_id,
              member.account_id,
              candidate.identity_subject,
              candidate.requested_account_id,
              candidate.evidence_reference
)
INSERT INTO reconcile_linked (
    member_id,
    organisation_id,
    account_id,
    identity_subject,
    requested_account_id,
    evidence_reference
)
SELECT updated.member_id,
       updated.organisation_id,
       updated.account_id,
       updated.identity_subject,
       updated.requested_account_id,
       updated.evidence_reference
  FROM updated;

DO $concurrent$
DECLARE
    v_unlinked integer;
BEGIN
    EXECUTE
        'SELECT count(*) FROM reconcile_candidates AS candidate '
        'LEFT JOIN reconcile_linked AS linked '
        'ON linked.member_id = candidate.member_id '
        'WHERE candidate.current_account_id IS NULL '
        'AND linked.member_id IS NULL'
      INTO v_unlinked;

    IF v_unlinked > 0 THEN
        RAISE EXCEPTION
            'legacy account reconciliation detected a concurrent membership change; rerun after review'
            USING ERRCODE = '40001';
    END IF;
END
$concurrent$;

INSERT INTO audit_events (
    organisation_id,
    actor_member_id,
    action,
    entity_type,
    entity_id,
    request_id,
    details
)
SELECT linked.organisation_id,
       NULL,
       'identity.legacy_account_linked',
       'organisation_member',
       linked.member_id,
       current_setting('opspilot.reconcile.batch'),
       jsonb_build_object(
           'procedure', 'legacy_account_reconciliation',
           'batch_reference', current_setting('opspilot.reconcile.batch'),
           'evidence_reference', linked.evidence_reference,
           'account_id', linked.requested_account_id,
           'legacy_identity_subject', linked.identity_subject
       )
  FROM reconcile_linked AS linked;
\endif

CREATE TEMP TABLE reconcile_report ON COMMIT DROP AS
SELECT candidate.organisation_id,
       candidate.identity_subject,
       candidate.requested_account_id,
       candidate.member_id,
       COALESCE(linked.account_id, candidate.current_account_id)
           AS current_account_id,
       CASE
           WHEN candidate.current_account_id IS NOT NULL THEN 'unchanged'
           WHEN linked.member_id IS NOT NULL THEN 'linked'
           ELSE 'would_link'
       END AS outcome,
       CASE
           WHEN candidate.current_account_id IS NOT NULL
               THEN 'membership already linked to requested account'
           WHEN linked.member_id IS NOT NULL
               THEN 'membership linked; tenant audit event written'
           ELSE 'dry run: no rows modified'
       END AS detail
  FROM reconcile_candidates AS candidate
  LEFT JOIN reconcile_linked AS linked
    ON linked.member_id = candidate.member_id;

SELECT organisation_id,
       identity_subject,
       requested_account_id,
       member_id,
       current_account_id,
       outcome,
       detail
  FROM reconcile_report
 ORDER BY organisation_id, identity_subject;

\if :reconcile_apply
COMMIT;
\else
ROLLBACK;
\endif
