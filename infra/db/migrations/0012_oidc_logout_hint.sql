-- 0012_oidc_logout_hint
--
-- Stores an AES-GCM encrypted copy of the validated ID token on the
-- server-side web session so POST /auth/logout can perform standards-
-- compliant RP-initiated logout (id_token_hint to the provider's
-- end_session_endpoint). The raw ID token never reaches the browser,
-- an API response, or logs; only ciphertext is persisted.
--
-- Security model (unchanged from 0003):
--   * SECURITY DEFINER functions owned by their dedicated NOLOGIN roles.
--   * Runtime roles execute the public boundary only.
--   * Rotation copies the ciphertext to the successor session; revocation
--     clears it, so a revoked session can never yield a logout hint.
--   * Existing function signatures are preserved: create_session gains an
--     optional companion setter called in the same transaction by the API.
--
-- This migration is not idempotent; the ledger records it once.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('auth.web_sessions') IS NULL THEN
        RAISE EXCEPTION 'auth.web_sessions is missing: apply 0003 first';
    END IF;

    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0012_oidc_logout_hint'
    ) THEN
        RAISE EXCEPTION '0012_oidc_logout_hint is already recorded';
    END IF;

    IF EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema = 'auth'
           AND table_name = 'web_sessions'
           AND column_name = 'id_token_ciphertext'
    ) THEN
        RAISE EXCEPTION 'auth.web_sessions.id_token_ciphertext already exists';
    END IF;
END
$precheck$;

SET LOCAL ROLE opspilot_migrator;

ALTER TABLE auth.web_sessions
    ADD COLUMN id_token_ciphertext bytea,
    ADD CONSTRAINT web_sessions_id_token_ciphertext_length
        CHECK (
            id_token_ciphertext IS NULL
            OR octet_length(id_token_ciphertext) BETWEEN 29 AND 16384
        );

-- The session function owner may clear the hint on revocation.
GRANT UPDATE (id_token_ciphertext) ON auth.web_sessions
    TO opspilot_session_fn_owner;

RESET ROLE;

-- Attach (or replace) the encrypted logout hint for a live session.
-- Called by the API in the same transaction that creates the session.
CREATE FUNCTION auth.set_session_id_token(
    p_session_digest bytea,
    p_id_token_ciphertext bytea
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $set_hint$
BEGIN
    IF p_session_digest IS NULL OR octet_length(p_session_digest) <> 32 THEN
        RAISE EXCEPTION 'session digest must be exactly 32 bytes' USING ERRCODE = '22023';
    END IF;
    IF p_id_token_ciphertext IS NULL
       OR octet_length(p_id_token_ciphertext) NOT BETWEEN 29 AND 16384 THEN
        RAISE EXCEPTION 'id token ciphertext length is invalid' USING ERRCODE = '22023';
    END IF;

    UPDATE auth.web_sessions
       SET id_token_ciphertext = p_id_token_ciphertext
     WHERE session_digest = p_session_digest
       AND revoked_at IS NULL;

    RETURN FOUND;
END
$set_hint$;

-- Fetch the encrypted logout hint for a live session, before revocation.
CREATE FUNCTION auth.get_session_id_token_ciphertext(
    p_session_digest bytea
) RETURNS bytea
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $get_hint$
DECLARE
    v_ciphertext bytea;
BEGIN
    IF p_session_digest IS NULL OR octet_length(p_session_digest) <> 32 THEN
        RETURN NULL;
    END IF;

    SELECT id_token_ciphertext
      INTO v_ciphertext
      FROM auth.web_sessions
     WHERE session_digest = p_session_digest
       AND revoked_at IS NULL;

    RETURN v_ciphertext;
END
$get_hint$;

ALTER FUNCTION auth.set_session_id_token(bytea, bytea)
    OWNER TO opspilot_session_fn_owner;
ALTER FUNCTION auth.get_session_id_token_ciphertext(bytea)
    OWNER TO opspilot_session_fn_owner;

REVOKE ALL ON FUNCTION auth.set_session_id_token(bytea, bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.get_session_id_token_ciphertext(bytea) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION auth.set_session_id_token(bytea, bytea)
    TO opspilot_auth;
GRANT EXECUTE ON FUNCTION auth.get_session_id_token_ciphertext(bytea)
    TO opspilot_auth;

-- Rotation copies the encrypted hint so a renewed session can still log
-- out of the identity provider. Same signature and semantics as 0003 plus
-- the ciphertext carry-over.
CREATE OR REPLACE FUNCTION auth.rotate_session(
    p_old_digest bytea,
    p_new_digest bytea,
    p_request_id uuid
) RETURNS TABLE(
    session_id uuid,
    account_id uuid,
    idle_expires_at timestamptz,
    absolute_expires_at timestamptz
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $rotate$
DECLARE
    v_old auth.web_sessions%ROWTYPE;
    v_session_id uuid;
    v_idle_expires_at timestamptz;
BEGIN
    IF p_old_digest IS NULL OR octet_length(p_old_digest) <> 32
       OR p_new_digest IS NULL OR octet_length(p_new_digest) <> 32
       OR p_old_digest = p_new_digest THEN
        RAISE EXCEPTION 'old and new session digests must be distinct 32-byte values'
            USING ERRCODE = '22023';
    END IF;
    IF p_request_id IS NULL THEN
        RAISE EXCEPTION 'request_id is required' USING ERRCODE = '22004';
    END IF;

    SELECT *
      INTO v_old
      FROM auth.web_sessions AS s
     WHERE s.session_digest = p_old_digest
       AND s.revoked_at IS NULL
       AND s.idle_expires_at > now()
       AND s.absolute_expires_at > now()
     FOR UPDATE;

    IF NOT FOUND THEN
        RETURN;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM auth.accounts AS a
         WHERE a.id = v_old.account_id
           AND a.status = 'active'
    ) THEN
        RETURN;
    END IF;

    v_idle_expires_at := least(
        v_old.absolute_expires_at,
        now() + interval '30 minutes'
    );

    INSERT INTO auth.web_sessions (
        account_id, session_digest, idle_expires_at, absolute_expires_at,
        id_token_ciphertext
    )
    VALUES (
        v_old.account_id, p_new_digest, v_idle_expires_at, v_old.absolute_expires_at,
        v_old.id_token_ciphertext
    )
    RETURNING id INTO v_session_id;

    UPDATE auth.web_sessions
       SET revoked_at = now(),
           rotated_to = p_new_digest,
           id_token_ciphertext = NULL
     WHERE id = v_old.id;

    PERFORM auth.append_global_event(
        'session_rotated', p_request_id, 'success', v_old.account_id, NULL
    );

    session_id := v_session_id;
    account_id := v_old.account_id;
    idle_expires_at := v_idle_expires_at;
    absolute_expires_at := v_old.absolute_expires_at;
    RETURN NEXT;
END
$rotate$;

ALTER FUNCTION auth.rotate_session(bytea, bytea, uuid)
    OWNER TO opspilot_session_fn_owner;
REVOKE ALL ON FUNCTION auth.rotate_session(bytea, bytea, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.rotate_session(bytea, bytea, uuid)
    TO opspilot_auth;

-- Revocation clears the encrypted hint so it can never be replayed after
-- the session ends. Same signature and semantics as 0003 plus the clear.
CREATE OR REPLACE FUNCTION auth.revoke_session(
    p_session_digest bytea,
    p_request_id uuid,
    p_reason_code text
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $revoke$
DECLARE
    v_account_id uuid;
BEGIN
    IF p_session_digest IS NULL OR octet_length(p_session_digest) <> 32 THEN
        RAISE EXCEPTION 'session digest must be exactly 32 bytes' USING ERRCODE = '22023';
    END IF;
    IF p_request_id IS NULL THEN
        RAISE EXCEPTION 'request_id is required' USING ERRCODE = '22004';
    END IF;
    IF p_reason_code IS NOT NULL
       AND octet_length(p_reason_code) NOT BETWEEN 1 AND 128 THEN
        RAISE EXCEPTION 'invalid reason code' USING ERRCODE = '22023';
    END IF;

    UPDATE auth.web_sessions
       SET revoked_at = now(),
           id_token_ciphertext = NULL
     WHERE session_digest = p_session_digest
       AND revoked_at IS NULL
    RETURNING account_id INTO v_account_id;

    IF v_account_id IS NULL THEN
        RETURN false;
    END IF;

    PERFORM auth.append_global_event(
        'session_revoked', p_request_id, 'success', v_account_id, p_reason_code
    );
    RETURN true;
END
$revoke$;

ALTER FUNCTION auth.revoke_session(bytea, uuid, text)
    OWNER TO opspilot_session_fn_owner;
REVOKE ALL ON FUNCTION auth.revoke_session(bytea, uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.revoke_session(bytea, uuid, text)
    TO opspilot_auth;

INSERT INTO schema_migrations (version)
VALUES ('0012_oidc_logout_hint');

COMMIT;
