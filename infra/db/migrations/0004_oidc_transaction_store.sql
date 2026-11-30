-- 0004_oidc_transaction_store
--
-- Adds short-lived, single-use persistence for the OIDC Authorization Code +
-- PKCE login transaction. The API must work across multiple workers and
-- restarts, so state/nonce/verifier material cannot live in process memory.
--
-- Scope: OIDC transaction storage only. This migration does not create cluster
-- roles, does not modify migration 0003, and does not change tenant RLS or
-- grants.
--
-- Security model:
--   * state is stored only as a 32-byte SHA-256 digest.
--   * the PKCE code verifier is stored as authenticated ciphertext (AES-GCM),
--     never as plaintext. The API derives the encryption key from
--     OIDC_STATE_SECRET.
--   * nonce is stored so the callback can bind the ID token to this login.
--   * return_path is a server-validated relative web path; the API never
--     redirects to a caller-supplied absolute destination.
--   * the table is ENABLE + FORCE ROW LEVEL SECURITY. Only the dedicated
--     NOLOGIN opspilot_session_fn_owner has row policies and column grants.
--   * runtime roles reach the table only through the two SECURITY DEFINER
--     functions below; opspilot_app has no access to the auth schema.
--   * expiry is derived by the database from now(); callers cannot supply
--     authoritative timestamps.
--   * consumption is a single conditional UPDATE, so a replayed state returns
--     no row even under concurrent workers.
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
        RAISE EXCEPTION '0001_organisation_members must be applied before 0004';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0003_identity_session_foundation'
    ) THEN
        RAISE EXCEPTION '0003_identity_session_foundation must be applied before 0004';
    END IF;

    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0004_oidc_transaction_store'
    ) THEN
        RAISE EXCEPTION '0004_oidc_transaction_store is already recorded';
    END IF;

    IF to_regclass('auth.web_sessions') IS NULL THEN
        RAISE EXCEPTION 'auth.web_sessions is missing; 0003 must be applied first';
    END IF;

    IF to_regclass('auth.oidc_transactions') IS NOT NULL THEN
        RAISE EXCEPTION
            'auth.oidc_transactions already exists; 0004 requires a clean pre-0004 state';
    END IF;
END
$precheck$;

-- The migrator owns the auth schema and its objects. The administrative
-- connection that applies this migration is a superuser or a role allowed to
-- transfer ownership.
SET LOCAL ROLE opspilot_migrator;

CREATE TABLE auth.oidc_transactions (
    id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    state_digest             bytea NOT NULL,
    nonce                    text NOT NULL,
    code_verifier_ciphertext bytea NOT NULL,
    return_path              text NOT NULL,
    request_id               uuid NOT NULL,
    created_at               timestamptz NOT NULL DEFAULT now(),
    expires_at               timestamptz NOT NULL,
    consumed_at              timestamptz,
    CONSTRAINT oidc_transactions_state_digest_length
        CHECK (octet_length(state_digest) = 32),
    CONSTRAINT oidc_transactions_state_digest_unique UNIQUE (state_digest),
    CONSTRAINT oidc_transactions_nonce_bounds
        CHECK (octet_length(nonce) BETWEEN 1 AND 512),
    CONSTRAINT oidc_transactions_verifier_bounds
        CHECK (octet_length(code_verifier_ciphertext) BETWEEN 1 AND 1024),
    CONSTRAINT oidc_transactions_return_path_bounds
        CHECK (octet_length(return_path) BETWEEN 1 AND 2048),
    CONSTRAINT oidc_transactions_expiry_order
        CHECK (expires_at > created_at)
);

CREATE INDEX oidc_transactions_expiry_cleanup
    ON auth.oidc_transactions (expires_at)
    WHERE consumed_at IS NULL;

RESET ROLE;

ALTER TABLE auth.oidc_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth.oidc_transactions FORCE ROW LEVEL SECURITY;

CREATE POLICY oidc_transactions_session_owner_select ON auth.oidc_transactions
    FOR SELECT TO opspilot_session_fn_owner USING (true);
CREATE POLICY oidc_transactions_session_owner_insert ON auth.oidc_transactions
    FOR INSERT TO opspilot_session_fn_owner WITH CHECK (true);
CREATE POLICY oidc_transactions_session_owner_update ON auth.oidc_transactions
    FOR UPDATE TO opspilot_session_fn_owner USING (true) WITH CHECK (true);

REVOKE ALL ON auth.oidc_transactions FROM PUBLIC;

-- The owner may insert a transaction, read it once, and mark it consumed. It
-- cannot delete rows or rewrite the stored material.
GRANT SELECT, INSERT ON auth.oidc_transactions
    TO opspilot_session_fn_owner;
GRANT UPDATE (consumed_at) ON auth.oidc_transactions
    TO opspilot_session_fn_owner;

-- Transaction creation. Expiry is derived by the database; callers cannot
-- supply timestamps. A state digest collision fails the statement.
CREATE FUNCTION auth.create_oidc_transaction(
    p_state_digest bytea,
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
        nonce,
        code_verifier_ciphertext,
        return_path,
        request_id,
        expires_at
    )
    VALUES (
        p_state_digest,
        p_nonce,
        p_code_verifier_ciphertext,
        p_return_path,
        p_request_id,
        v_expires_at
    )
    RETURNING id INTO v_transaction_id;

    transaction_id := v_transaction_id;
    expires_at := v_expires_at;
    RETURN NEXT;
END
$create_oidc$;

-- One-time consumption. The conditional UPDATE is atomic: a concurrent or
-- replayed state finds consumed_at set (or the row expired) and returns no row.
CREATE FUNCTION auth.consume_oidc_transaction(
    p_state_digest bytea
) RETURNS TABLE(
    nonce text,
    code_verifier_ciphertext bytea,
    return_path text,
    request_id uuid
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $consume_oidc$
BEGIN
    IF p_state_digest IS NULL OR octet_length(p_state_digest) <> 32 THEN
        RETURN;
    END IF;

    RETURN QUERY
    UPDATE auth.oidc_transactions AS t
       SET consumed_at = now()
     WHERE t.state_digest = p_state_digest
       AND t.consumed_at IS NULL
       AND t.expires_at > now()
    RETURNING
        t.nonce,
        t.code_verifier_ciphertext,
        t.return_path,
        t.request_id;
END
$consume_oidc$;

ALTER FUNCTION auth.create_oidc_transaction(bytea, text, bytea, text, uuid)
    OWNER TO opspilot_session_fn_owner;
ALTER FUNCTION auth.consume_oidc_transaction(bytea)
    OWNER TO opspilot_session_fn_owner;

REVOKE ALL ON FUNCTION auth.create_oidc_transaction(bytea, text, bytea, text, uuid)
    FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.consume_oidc_transaction(bytea)
    FROM PUBLIC;

-- Runtime auth pool executes the public boundary only. opspilot_auth_login
-- inherits this group grant; opspilot_app is not a member.
GRANT EXECUTE ON FUNCTION auth.create_oidc_transaction(bytea, text, bytea, text, uuid)
    TO opspilot_auth;
GRANT EXECUTE ON FUNCTION auth.consume_oidc_transaction(bytea)
    TO opspilot_auth;

INSERT INTO schema_migrations (version)
VALUES ('0004_oidc_transaction_store');

COMMIT;
