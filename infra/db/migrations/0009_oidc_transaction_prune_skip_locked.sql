-- 0009_oidc_transaction_prune_skip_locked
--
-- Concurrency hardening of the bounded OIDC retention prune from 0007
-- (independent database review DB-CL-08 / G14-01).
--
-- 0007's create_oidc_transaction prunes up to 100 expired rows with a plain
-- DELETE ... WHERE id IN (SELECT ... ORDER BY expires_at LIMIT 100). The
-- candidate SELECT takes no locks, so the DELETE row-locks the elected rows
-- in unspecified order. Two concurrent anonymous login creations can elect
-- the same expired set: the second blocks on the first transaction's row
-- locks until it commits, and opposing acquisition order can deadlock. The
-- loser then fails closed (AUTH_UNAVAILABLE) instead of merely skipping
-- cleanup. Reproduced against PostgreSQL 16 with one expired row locked by
-- a second transaction: the unmodified function blocks in the DELETE until
-- statement timeout.
--
-- This migration recreates the function with the candidate election taking
-- row locks with SKIP LOCKED:
--
--   * Rows already locked by a concurrent transaction are skipped this
--     round instead of blocking the login creation. A later creation will
--     elect them once unlocked; retention remains bounded because every
--     creation still prunes up to 100 unlocked expired rows, oldest first.
--   * If fewer than 100 unlocked expired rows exist, exactly those are
--     removed; the bound, ordering and expired-only policy semantics from
--     0007 are unchanged, as are all validation checks.
--   * No new grants are required: the function owner already holds the
--     column UPDATE privilege that permits locking reads, verified against
--     PostgreSQL 16 during development of this migration.
--
-- Function signature, owner, search_path pinning and EXECUTE grants are
-- identical to 0007. This migration is intentionally not idempotent: a
-- re-run raises a clear error before changing anything.

BEGIN;

DO $precheck$
DECLARE
    v_missing text;
BEGIN
    SELECT string_agg(t.role_name, ', ' ORDER BY t.role_name)
      INTO v_missing
      FROM unnest(ARRAY[
          'opspilot_auth',
          'opspilot_session_fn_owner',
          'opspilot_migrator'
      ]) AS t(role_name)
     WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = t.role_name);

    IF v_missing IS NOT NULL THEN
        RAISE EXCEPTION
            'Required database roles are missing: %. Run infra/db/provision/10_provision_roles.sql first.',
            v_missing;
    END IF;

    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0009';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0008_revoke_tenant_runtime_delete'
    ) THEN
        RAISE EXCEPTION '0008_revoke_tenant_runtime_delete must be applied before 0009';
    END IF;

    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0009_oidc_transaction_prune_skip_locked'
    ) THEN
        RAISE EXCEPTION '0009_oidc_transaction_prune_skip_locked is already recorded';
    END IF;

    IF to_regclass('auth.oidc_transactions') IS NULL THEN
        RAISE EXCEPTION 'auth.oidc_transactions is missing; 0004 and 0006 must be applied first';
    END IF;

    IF to_regprocedure(
        'auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid)'
    ) IS NULL THEN
        RAISE EXCEPTION '0007 must be applied before 0009';
    END IF;
END
$precheck$;

-- The function is owned by the non-login function owner, so the administrative
-- migration connection removes it before the owned replacement is created.
DROP FUNCTION auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid);

SET LOCAL ROLE opspilot_migrator;

-- Transaction creation. Identical to 0007 except the retention prune elects
-- candidates FOR UPDATE SKIP LOCKED (see header). Expiry is derived by the
-- database; callers cannot supply timestamps. A state or binding digest
-- collision fails the statement. After inserting the new transaction, at
-- most 100 unlocked expired rows are removed.
CREATE FUNCTION auth.create_oidc_transaction(
    p_state_digest bytea,
    p_binding_digest bytea,
    p_nonce text,
    p_code_verifier_ciphertext bytea,
    p_return_path text,
    p_request_id uuid
) RETURNS TABLE(
    transaction_id uuid,
    expires_at timestamptz
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $create_oidc$
DECLARE
    v_transaction_id uuid;
    v_expires_at timestamptz;
BEGIN
    IF p_state_digest IS NULL OR octet_length(p_state_digest) <> 32 THEN
        RAISE EXCEPTION 'state digest must be exactly 32 bytes'
            USING ERRCODE = '22023';
    END IF;
    IF p_binding_digest IS NULL OR octet_length(p_binding_digest) <> 32 THEN
        RAISE EXCEPTION 'binding digest must be exactly 32 bytes'
            USING ERRCODE = '22023';
    END IF;
    IF p_nonce IS NULL OR octet_length(p_nonce) NOT BETWEEN 1 AND 512 THEN
        RAISE EXCEPTION 'invalid nonce' USING ERRCODE = '22023';
    END IF;
    IF p_code_verifier_ciphertext IS NULL
       OR octet_length(p_code_verifier_ciphertext) NOT BETWEEN 1 AND 1024 THEN
        RAISE EXCEPTION 'invalid code verifier ciphertext'
            USING ERRCODE = '22023';
    END IF;
    IF p_return_path IS NULL
       OR octet_length(p_return_path) NOT BETWEEN 1 AND 2048 THEN
        RAISE EXCEPTION 'invalid return path' USING ERRCODE = '22023';
    END IF;
    IF p_request_id IS NULL THEN
        RAISE EXCEPTION 'request_id is required' USING ERRCODE = '22004';
    END IF;

    v_expires_at := now() + interval '10 minutes';

    INSERT INTO auth.oidc_transactions (
        state_digest,
        binding_digest,
        nonce,
        code_verifier_ciphertext,
        return_path,
        request_id,
        expires_at
    )
    VALUES (
        p_state_digest,
        p_binding_digest,
        p_nonce,
        p_code_verifier_ciphertext,
        p_return_path,
        p_request_id,
        v_expires_at
    )
    RETURNING id INTO v_transaction_id;

    -- Bounded retention. This never removes the row just inserted because its
    -- expiry is in the future. Candidates are elected FOR UPDATE SKIP LOCKED
    -- so a row locked by a concurrent transaction is skipped this round
    -- instead of blocking or deadlocking this login creation (DB-CL-08).
    -- If cleanup fails the whole statement fails closed and the caller
    -- returns AUTH_UNAVAILABLE rather than leaking a half-created login
    -- transaction.
    DELETE FROM auth.oidc_transactions AS expired
     WHERE expired.id IN (
         SELECT candidate.id
           FROM auth.oidc_transactions AS candidate
          WHERE candidate.expires_at < now()
          ORDER BY candidate.expires_at
          LIMIT 100
          FOR UPDATE SKIP LOCKED
     );

    transaction_id := v_transaction_id;
    expires_at := v_expires_at;
    RETURN NEXT;
END
$create_oidc$;

RESET ROLE;

ALTER FUNCTION auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid)
    OWNER TO opspilot_session_fn_owner;

REVOKE ALL ON FUNCTION auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid)
    FROM PUBLIC;

GRANT EXECUTE ON FUNCTION auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid)
    TO opspilot_auth;

INSERT INTO schema_migrations (version)
VALUES ('0009_oidc_transaction_prune_skip_locked');

COMMIT;
