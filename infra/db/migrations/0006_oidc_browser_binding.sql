-- 0006_oidc_browser_binding
--
-- Binds each OIDC Authorization Code transaction to the browser that started it
-- (SEC-01). The callback must present both the issued state and a short-lived
-- cookie whose digest is stored with the transaction. A callback URL replayed
-- into another browser therefore cannot consume the transaction or establish a
-- session, even if the attacker knows the state and authorization code.
--
-- Security model:
--   * the binding value is 256 bits from the application CSPRNG; it never leaves
--     the initiating browser except as an HttpOnly, Secure (outside local HTTP),
--     SameSite=Lax cookie scoped to the OIDC callback directory.
--   * only a 32-byte SHA-256 digest of the binding is stored, alongside the
--     existing state digest. A database reader cannot reconstruct the cookie.
--   * consumption remains a single conditional UPDATE. It now requires the
--     state digest and the binding digest to match, so a missing, mismatched,
--     expired, or replayed binding returns no row and consumes nothing.
--   * existing transactions cannot be bound retroactively. They are short-lived
--     (ten minutes) and are discarded here so they fail closed instead of
--     bypassing the new check.
--
-- Scope: extends auth.oidc_transactions and replaces its two SECURITY DEFINER
-- functions. It does not change tenant RLS, grants, or any other auth object.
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
        RAISE EXCEPTION '0001_organisation_members must be applied before 0006';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0004_oidc_transaction_store'
    ) THEN
        RAISE EXCEPTION '0004_oidc_transaction_store must be applied before 0006';
    END IF;

    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0006_oidc_browser_binding'
    ) THEN
        RAISE EXCEPTION '0006_oidc_browser_binding is already recorded';
    END IF;

    IF to_regclass('auth.oidc_transactions') IS NULL THEN
        RAISE EXCEPTION 'auth.oidc_transactions is missing; 0004 must be applied first';
    END IF;

    IF EXISTS (
        SELECT 1
          FROM information_schema.columns
         WHERE table_schema = 'auth'
           AND table_name = 'oidc_transactions'
           AND column_name = 'binding_digest'
    ) THEN
        RAISE EXCEPTION
            'auth.oidc_transactions.binding_digest already exists; 0006 requires a clean pre-0006 state';
    END IF;
END
$precheck$;

-- Existing in-flight logins cannot be bound retroactively. Discard them; a new
-- login issues a binding and they expire within ten minutes anyway.
DELETE FROM auth.oidc_transactions;

-- The old functions are owned by the non-login function owner, so the
-- administrative migration connection removes them before the replacement is
-- created and transferred below.
DROP FUNCTION auth.create_oidc_transaction(bytea, text, bytea, text, uuid);
DROP FUNCTION auth.consume_oidc_transaction(bytea);

SET LOCAL ROLE opspilot_migrator;

ALTER TABLE auth.oidc_transactions
    ADD COLUMN binding_digest bytea;

ALTER TABLE auth.oidc_transactions
    ALTER COLUMN binding_digest SET NOT NULL;

ALTER TABLE auth.oidc_transactions
    ADD CONSTRAINT oidc_transactions_binding_digest_length
        CHECK (octet_length(binding_digest) = 32);

-- Transaction creation. Expiry is derived by the database; callers cannot
-- supply timestamps. A state or binding digest collision fails the statement.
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

    transaction_id := v_transaction_id;
    expires_at := v_expires_at;
    RETURN NEXT;
END
$create_oidc$;

-- One-time consumption. The conditional UPDATE is atomic and requires both the
-- state digest and the browser-binding digest. A mismatch leaves the row
-- unconsumed, so an injected callback cannot burn a legitimate login.
CREATE FUNCTION auth.consume_oidc_transaction(
    p_state_digest bytea,
    p_binding_digest bytea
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
    IF p_binding_digest IS NULL OR octet_length(p_binding_digest) <> 32 THEN
        RETURN;
    END IF;

    RETURN QUERY
    UPDATE auth.oidc_transactions AS t
       SET consumed_at = now()
     WHERE t.state_digest = p_state_digest
       AND t.binding_digest = p_binding_digest
       AND t.consumed_at IS NULL
       AND t.expires_at > now()
    RETURNING
        t.nonce,
        t.code_verifier_ciphertext,
        t.return_path,
        t.request_id;
END
$consume_oidc$;

RESET ROLE;

ALTER FUNCTION auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid)
    OWNER TO opspilot_session_fn_owner;
ALTER FUNCTION auth.consume_oidc_transaction(bytea, bytea)
    OWNER TO opspilot_session_fn_owner;

REVOKE ALL ON FUNCTION auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid)
    FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.consume_oidc_transaction(bytea, bytea)
    FROM PUBLIC;

-- Runtime auth pool executes the public boundary only. opspilot_auth_login
-- inherits this group grant; opspilot_app is not a member.
GRANT EXECUTE ON FUNCTION auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid)
    TO opspilot_auth;
GRANT EXECUTE ON FUNCTION auth.consume_oidc_transaction(bytea, bytea)
    TO opspilot_auth;

INSERT INTO schema_migrations (version)
VALUES ('0006_oidc_browser_binding');

COMMIT;
