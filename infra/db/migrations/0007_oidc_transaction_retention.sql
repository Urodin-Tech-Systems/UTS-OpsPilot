-- 0007_oidc_transaction_retention
--
-- Bounds growth of the anonymous OIDC transaction store (SEC-01/0004).
--
-- Every anonymous GET /auth/oidc/start inserts one row with a ten-minute
-- lifetime. Nothing removed expired rows, so an unauthenticated caller could
-- grow auth.oidc_transactions without limit until the disk filled. This
-- migration keeps the existing security semantics and adds a small,
-- deterministic cleanup step that does not require a scheduler:
--
--   * auth.create_oidc_transaction(...) deletes at most 100 rows whose
--     expires_at has already passed, ordered by the oldest expiry.
--   * The batch limit keeps the work per anonymous request small and bounded;
--     the deletion capacity far exceeds the insertion rate of any single
--     client, so the table converges to roughly one transaction window of
--     rows instead of growing forever.
--   * Expired rows are already unusable: auth.consume_oidc_transaction only
--     accepts unexpired, unconsumed rows. Deleting them changes no
--     authentication or replay decision.
--   * The partial cleanup index from 0004 only covered unconsumed rows. The
--     replacement index covers every expired row, including consumed ones.
--
-- This migration is intentionally not idempotent. The migration ledger records
-- it once; a re-run raises a clear error before changing anything.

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
        RAISE EXCEPTION '0001_organisation_members must be applied before 0007';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0006_oidc_browser_binding'
    ) THEN
        RAISE EXCEPTION '0006_oidc_browser_binding must be applied before 0007';
    END IF;

    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0007_oidc_transaction_retention'
    ) THEN
        RAISE EXCEPTION '0007_oidc_transaction_retention is already recorded';
    END IF;

    IF to_regclass('auth.oidc_transactions') IS NULL THEN
        RAISE EXCEPTION 'auth.oidc_transactions is missing; 0004 and 0006 must be applied first';
    END IF;

    IF to_regprocedure(
        'auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid)'
    ) IS NULL THEN
        RAISE EXCEPTION '0006 must be applied before 0007';
    END IF;
END
$precheck$;

-- The function is owned by the non-login function owner, so the administrative
-- migration connection removes it before the owned replacement is created.
DROP FUNCTION auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid);

SET LOCAL ROLE opspilot_migrator;

DROP INDEX IF EXISTS auth.oidc_transactions_expiry_cleanup;

CREATE INDEX oidc_transactions_expires_at
    ON auth.oidc_transactions (expires_at);

-- The function owner may now remove expired rows. A dedicated DELETE policy is
-- required because the table enforces RLS for its owner as well. The policy is
-- deliberately limited to rows that are already expired, so even a future
-- defect in the definer function cannot delete a live transaction.
GRANT DELETE ON auth.oidc_transactions TO opspilot_session_fn_owner;

CREATE POLICY oidc_transactions_session_owner_delete ON auth.oidc_transactions
    FOR DELETE TO opspilot_session_fn_owner USING (expires_at < now());

-- Transaction creation. Expiry is derived by the database; callers cannot
-- supply timestamps. A state or binding digest collision fails the statement.
-- After inserting the new transaction, at most 100 expired rows are removed.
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
    -- expiry is in the future. If cleanup fails the whole statement fails
    -- closed and the caller returns AUTH_UNAVAILABLE rather than leaking a
    -- half-created login transaction.
    DELETE FROM auth.oidc_transactions AS expired
     WHERE expired.id IN (
         SELECT candidate.id
           FROM auth.oidc_transactions AS candidate
          WHERE candidate.expires_at < now()
          ORDER BY candidate.expires_at
          LIMIT 100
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
VALUES ('0007_oidc_transaction_retention');

COMMIT;
