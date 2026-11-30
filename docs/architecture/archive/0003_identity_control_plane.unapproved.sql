BEGIN;

CREATE SCHEMA auth;
REVOKE ALL ON SCHEMA auth FROM PUBLIC;

CREATE ROLE opspilot_auth_fn_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA auth TO opspilot_auth_fn_owner;
GRANT USAGE ON SCHEMA auth TO opspilot_auth_login;

CREATE TABLE auth.accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE auth.external_identities (
    issuer text NOT NULL CHECK (length(issuer) BETWEEN 1 AND 512),
    subject text NOT NULL CHECK (length(subject) BETWEEN 1 AND 512),
    account_id uuid NOT NULL REFERENCES auth.accounts(id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (issuer, subject)
);
ALTER TABLE organisation_members ADD COLUMN account_id uuid REFERENCES auth.accounts(id) ON DELETE RESTRICT;
CREATE UNIQUE INDEX organisation_members_org_account_unique
    ON organisation_members (organisation_id, account_id) WHERE account_id IS NOT NULL;

CREATE TABLE auth.web_sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES auth.accounts(id) ON DELETE RESTRICT,
    session_digest bytea NOT NULL UNIQUE CHECK (octet_length(session_digest) = 32),
    idle_expires_at timestamptz NOT NULL,
    absolute_expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz,
    CHECK (idle_expires_at <= absolute_expires_at)
);
CREATE INDEX web_sessions_account_live ON auth.web_sessions(account_id, absolute_expires_at)
    WHERE revoked_at IS NULL;
CREATE TABLE auth.global_audit_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type text NOT NULL CHECK (event_type IN ('login_succeeded', 'session_revoked')),
    actor_account_id uuid REFERENCES auth.accounts(id) ON DELETE RESTRICT,
    request_id uuid NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('success', 'failure')),
    created_at timestamptz NOT NULL DEFAULT now()
);

REVOKE ALL ON ALL TABLES IN SCHEMA auth FROM PUBLIC, opspilot_app, opspilot_auth_login;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA auth FROM PUBLIC, opspilot_app, opspilot_auth_login;
GRANT SELECT ON auth.accounts, auth.external_identities TO opspilot_auth_fn_owner;
GRANT SELECT, INSERT, UPDATE ON auth.web_sessions TO opspilot_auth_fn_owner;
GRANT INSERT ON auth.global_audit_events TO opspilot_auth_fn_owner;

-- Identity lookup and session mutations run only under this non-login owner.
CREATE FUNCTION auth.resolve_verified_identity(p_issuer text, p_subject text)
RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $$
    SELECT a.id
      FROM auth.external_identities AS i
      JOIN auth.accounts AS a ON a.id = i.account_id
     WHERE i.issuer = p_issuer AND i.subject = p_subject AND a.status = 'active'
     LIMIT 1
$$;

CREATE FUNCTION auth.create_web_session(
    p_issuer text, p_subject text, p_digest bytea,
    p_idle_expiry timestamptz, p_absolute_expiry timestamptz, p_request_id uuid
) RETURNS TABLE(session_id uuid, account_id uuid, idle_expires_at timestamptz, absolute_expires_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, auth
AS $$
DECLARE v_account uuid;
BEGIN
    IF p_digest IS NULL OR octet_length(p_digest) <> 32
       OR p_idle_expiry <= now() OR p_absolute_expiry <= p_idle_expiry
       OR p_absolute_expiry > now() + interval '12 hours' THEN
        RETURN;
    END IF;
    v_account := auth.resolve_verified_identity(p_issuer, p_subject);
    IF v_account IS NULL THEN RETURN; END IF;
    INSERT INTO auth.web_sessions(account_id, session_digest, idle_expires_at, absolute_expires_at)
    VALUES (v_account, p_digest, p_idle_expiry, p_absolute_expiry)
    RETURNING id, auth.web_sessions.account_id, auth.web_sessions.idle_expires_at,
              auth.web_sessions.absolute_expires_at
         INTO session_id, account_id, idle_expires_at, absolute_expires_at;
    INSERT INTO auth.global_audit_events(event_type, actor_account_id, request_id, outcome)
    VALUES ('login_succeeded', v_account, p_request_id, 'success');
    RETURN NEXT;
END
$$;

CREATE FUNCTION auth.validate_web_session(p_digest bytea, p_now timestamptz, p_idle interval)
RETURNS TABLE(session_id uuid, account_id uuid, idle_expires_at timestamptz, absolute_expires_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, auth
AS $$
BEGIN
    IF p_digest IS NULL OR octet_length(p_digest) <> 32 OR p_idle <= interval '0' THEN RETURN; END IF;
    RETURN QUERY
    UPDATE auth.web_sessions AS s
       SET last_seen_at = p_now,
           idle_expires_at = least(s.absolute_expires_at, p_now + p_idle)
      FROM auth.accounts AS a
     WHERE s.session_digest = p_digest AND a.id = s.account_id AND a.status = 'active'
       AND s.revoked_at IS NULL AND s.idle_expires_at > p_now AND s.absolute_expires_at > p_now
    RETURNING s.id, s.account_id, s.idle_expires_at, s.absolute_expires_at;
END
$$;

CREATE FUNCTION auth.revoke_web_session(p_digest bytea, p_request_id uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, auth
AS $$
DECLARE v_id uuid; v_account uuid;
BEGIN
    UPDATE auth.web_sessions SET revoked_at = now()
     WHERE session_digest = p_digest AND revoked_at IS NULL
     RETURNING id, account_id INTO v_id, v_account;
    IF v_id IS NULL THEN RETURN false; END IF;
    INSERT INTO auth.global_audit_events(event_type, actor_account_id, request_id, outcome)
    VALUES ('session_revoked', v_account, p_request_id, 'success');
    RETURN true;
END
$$;

ALTER FUNCTION auth.resolve_verified_identity(text, text) OWNER TO opspilot_auth_fn_owner;
ALTER FUNCTION auth.create_web_session(text, text, bytea, timestamptz, timestamptz, uuid) OWNER TO opspilot_auth_fn_owner;
ALTER FUNCTION auth.validate_web_session(bytea, timestamptz, interval) OWNER TO opspilot_auth_fn_owner;
ALTER FUNCTION auth.revoke_web_session(bytea, uuid) OWNER TO opspilot_auth_fn_owner;
REVOKE ALL ON FUNCTION auth.resolve_verified_identity(text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.create_web_session(text, text, bytea, timestamptz, timestamptz, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.validate_web_session(bytea, timestamptz, interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.revoke_web_session(bytea, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.resolve_verified_identity(text, text) TO opspilot_auth_login;
GRANT EXECUTE ON FUNCTION auth.create_web_session(text, text, bytea, timestamptz, timestamptz, uuid) TO opspilot_auth_login;
GRANT EXECUTE ON FUNCTION auth.validate_web_session(bytea, timestamptz, interval) TO opspilot_auth_login;
GRANT EXECUTE ON FUNCTION auth.revoke_web_session(bytea, uuid) TO opspilot_auth_login;

-- Replace broad foundation grants with read-only API access.
REVOKE INSERT, UPDATE, DELETE ON organisations, organisation_members, audit_events FROM opspilot_app;
REVOKE SELECT ON audit_events FROM opspilot_app;
GRANT SELECT ON organisations TO opspilot_app;
GRANT SELECT (id, organisation_id, account_id, email, display_name, role, status, created_at, updated_at)
    ON organisation_members TO opspilot_app;
CREATE POLICY organisation_members_select_self ON organisation_members FOR SELECT
    USING (account_id = nullif(current_setting('app.user_id', true), '')::uuid);
CREATE POLICY organisations_select_self ON organisations FOR SELECT
    USING (EXISTS (SELECT 1 FROM organisation_members m
                   WHERE m.organisation_id = organisations.id
                     AND m.account_id = nullif(current_setting('app.user_id', true), '')::uuid
                     AND m.status = 'active' AND organisations.status = 'active'));

INSERT INTO schema_migrations(version) VALUES ('0003_identity_control_plane');
COMMIT;
