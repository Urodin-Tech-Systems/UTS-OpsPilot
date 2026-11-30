-- 0003_identity_session_foundation
--
-- Replaces the archived, unapproved 0003_identity_control_plane draft
-- (docs/architecture/archive/0003_identity_control_plane.unapproved.sql).
--
-- Scope: identity and session persistence only. No platform control-plane
-- tables, routes, permissions, or support-grant schema are created here.
--
-- Prerequisites:
--   * infra/db/provision/10_provision_roles.sql has created the cluster roles.
--   * 0001 and 0002 have been applied (Release 0.1 schema and grants).
--
-- Security model:
--   * Cluster roles are provisioned outside migrations, never here.
--   * Runtime roles have no direct auth-schema or auth-table access.
--   * SECURITY DEFINER functions are owned by dedicated NOLOGIN roles.
--   * auth tables use ENABLE + FORCE ROW LEVEL SECURITY and owner-specific policies.
--   * Session and expiry values are derived by the database from now(); callers
--     cannot supply authoritative timestamps or idle intervals.
--   * Raw session tokens are never stored; only a 32-byte digest is accepted.
--   * Tenant GUCs remain forgeable by arbitrary SQL under opspilot_app. RLS is
--     defence in depth, not proof of authentication. The self-membership read
--     path is discovery only and must be validated by FastAPI.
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
          'opspilot_app',
          'opspilot_auth',
          'opspilot_auth_login',
          'opspilot_identity_resolver_owner',
          'opspilot_session_fn_owner',
          'opspilot_audit_fn_owner',
          'opspilot_migrator'
      ]) AS t(role_name)
     WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = t.role_name);

    IF v_missing IS NOT NULL THEN
        RAISE EXCEPTION
            'Required database roles are missing: %. Run infra/db/provision/10_provision_roles.sql first.',
            v_missing;
    END IF;

    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0003';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0001_organisation_members'
    ) OR NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0002_runtime_role_privileges'
    ) THEN
        RAISE EXCEPTION '0001 and 0002 must be applied before 0003';
    END IF;

    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0003_identity_control_plane'
    ) THEN
        RAISE EXCEPTION
            'Unapproved 0003_identity_control_plane is recorded; follow the remediation runbook instead of applying 0003_identity_session_foundation';
    END IF;

    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0003_identity_session_foundation'
    ) THEN
        RAISE EXCEPTION '0003_identity_session_foundation is already recorded';
    END IF;

    IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'auth') THEN
        RAISE EXCEPTION
            'Schema auth already exists; 0003 requires a clean pre-0003 state';
    END IF;
END
$precheck$;

-- The migrator owns the auth schema. The administrative connection that runs
-- this migration is a superuser or a role allowed to transfer ownership.
CREATE SCHEMA auth AUTHORIZATION opspilot_migrator;
REVOKE ALL ON SCHEMA auth FROM PUBLIC;
GRANT USAGE ON SCHEMA auth TO
    opspilot_auth,
    opspilot_auth_login,
    opspilot_identity_resolver_owner,
    opspilot_session_fn_owner,
    opspilot_audit_fn_owner;

-- Create auth-owned tables as the migrator so the ownership model is explicit.
SET LOCAL ROLE opspilot_migrator;

CREATE TABLE auth.accounts (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    status      text NOT NULL DEFAULT 'active'
                CHECK (status IN ('pending', 'active', 'disabled')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    disabled_at timestamptz,
    CONSTRAINT accounts_disabled_at_consistent CHECK (
        (status = 'disabled' AND disabled_at IS NOT NULL)
        OR (status <> 'disabled' AND disabled_at IS NULL)
    )
);

CREATE TABLE auth.external_identities (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id  uuid NOT NULL REFERENCES auth.accounts(id) ON DELETE RESTRICT,
    issuer      text NOT NULL,
    subject     text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT external_identities_issuer_bounds
        CHECK (octet_length(issuer) BETWEEN 1 AND 2048),
    CONSTRAINT external_identities_subject_bounds
        CHECK (octet_length(subject) BETWEEN 1 AND 1024),
    CONSTRAINT external_identities_issuer_subject_unique UNIQUE (issuer, subject)
);

CREATE INDEX external_identities_account_lookup
    ON auth.external_identities (account_id);

CREATE TABLE auth.web_sessions (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id          uuid NOT NULL REFERENCES auth.accounts(id) ON DELETE RESTRICT,
    session_digest      bytea NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    last_seen_at        timestamptz NOT NULL DEFAULT now(),
    idle_expires_at     timestamptz NOT NULL,
    absolute_expires_at timestamptz NOT NULL,
    revoked_at          timestamptz,
    rotated_to          bytea,
    CONSTRAINT web_sessions_digest_length
        CHECK (octet_length(session_digest) = 32),
    CONSTRAINT web_sessions_rotated_to_length
        CHECK (rotated_to IS NULL OR octet_length(rotated_to) = 32),
    CONSTRAINT web_sessions_digest_unique UNIQUE (session_digest),
    CONSTRAINT web_sessions_expiry_order
        CHECK (idle_expires_at <= absolute_expires_at)
);

CREATE INDEX web_sessions_account_live
    ON auth.web_sessions (account_id, absolute_expires_at)
    WHERE revoked_at IS NULL;

CREATE INDEX web_sessions_expiry_cleanup
    ON auth.web_sessions (absolute_expires_at)
    WHERE revoked_at IS NULL;

CREATE TABLE auth.global_audit_events (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type       text NOT NULL,
    actor_account_id uuid REFERENCES auth.accounts(id) ON DELETE RESTRICT,
    request_id       uuid NOT NULL,
    outcome          text NOT NULL,
    reason_code      text,
    details          jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at       timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT global_audit_events_type CHECK (
        event_type IN (
            'login_succeeded',
            'login_failed',
            'session_revoked',
            'session_rotated'
        )
    ),
    CONSTRAINT global_audit_events_outcome
        CHECK (outcome IN ('success', 'failure')),
    CONSTRAINT global_audit_events_reason_bounds
        CHECK (reason_code IS NULL OR octet_length(reason_code) BETWEEN 1 AND 128),
    CONSTRAINT global_audit_events_details_object CHECK (
        jsonb_typeof(details) = 'object'
        AND octet_length(details::text) <= 4096
    )
);

CREATE INDEX global_audit_events_time
    ON auth.global_audit_events (created_at DESC, id DESC);

CREATE INDEX global_audit_events_actor
    ON auth.global_audit_events (actor_account_id, created_at DESC)
    WHERE actor_account_id IS NOT NULL;

ALTER TABLE auth.accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth.accounts FORCE ROW LEVEL SECURITY;
ALTER TABLE auth.external_identities ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth.external_identities FORCE ROW LEVEL SECURITY;
ALTER TABLE auth.web_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth.web_sessions FORCE ROW LEVEL SECURITY;
ALTER TABLE auth.global_audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth.global_audit_events FORCE ROW LEVEL SECURITY;

-- Dedicated owners receive only the row access required by their function.
CREATE POLICY accounts_identity_resolver_select ON auth.accounts
    FOR SELECT TO opspilot_identity_resolver_owner USING (true);
CREATE POLICY accounts_session_owner_select ON auth.accounts
    FOR SELECT TO opspilot_session_fn_owner USING (true);

CREATE POLICY external_identities_identity_resolver_select
    ON auth.external_identities
    FOR SELECT TO opspilot_identity_resolver_owner USING (true);

CREATE POLICY web_sessions_session_owner_select ON auth.web_sessions
    FOR SELECT TO opspilot_session_fn_owner USING (true);
CREATE POLICY web_sessions_session_owner_insert ON auth.web_sessions
    FOR INSERT TO opspilot_session_fn_owner WITH CHECK (true);
CREATE POLICY web_sessions_session_owner_update ON auth.web_sessions
    FOR UPDATE TO opspilot_session_fn_owner USING (true) WITH CHECK (true);

CREATE POLICY global_audit_events_audit_owner_insert
    ON auth.global_audit_events
    FOR INSERT TO opspilot_audit_fn_owner WITH CHECK (true);

-- Column-level grants keep each owner to the minimum it needs.
GRANT SELECT (id, status) ON auth.accounts
    TO opspilot_identity_resolver_owner;
GRANT SELECT (issuer, subject, account_id) ON auth.external_identities
    TO opspilot_identity_resolver_owner;

GRANT SELECT (id, status) ON auth.accounts
    TO opspilot_session_fn_owner;
GRANT SELECT, INSERT ON auth.web_sessions
    TO opspilot_session_fn_owner;
GRANT UPDATE (last_seen_at, idle_expires_at, revoked_at, rotated_to)
    ON auth.web_sessions TO opspilot_session_fn_owner;

GRANT INSERT ON auth.global_audit_events
    TO opspilot_audit_fn_owner;

RESET ROLE;

-- The administrative connection now owns function creation and ownership
-- transfer. Function bodies run as their dedicated NOLOGIN owners.
CREATE FUNCTION auth.append_global_event(
    p_event_type text,
    p_request_id uuid,
    p_outcome text,
    p_actor_account_id uuid,
    p_reason_code text
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $append$
BEGIN
    IF p_event_type IS NULL OR p_event_type NOT IN (
        'login_succeeded', 'login_failed', 'session_revoked', 'session_rotated'
    ) THEN
        RAISE EXCEPTION 'invalid audit event type' USING ERRCODE = '22023';
    END IF;
    IF p_outcome IS NULL OR p_outcome NOT IN ('success', 'failure') THEN
        RAISE EXCEPTION 'invalid audit outcome' USING ERRCODE = '22023';
    END IF;
    IF p_request_id IS NULL THEN
        RAISE EXCEPTION 'request_id is required' USING ERRCODE = '22004';
    END IF;
    IF p_reason_code IS NOT NULL
       AND octet_length(p_reason_code) NOT BETWEEN 1 AND 128 THEN
        RAISE EXCEPTION 'invalid reason code' USING ERRCODE = '22023';
    END IF;

    INSERT INTO auth.global_audit_events (
        event_type, actor_account_id, request_id, outcome, reason_code
    )
    VALUES (
        p_event_type, p_actor_account_id, p_request_id, p_outcome, p_reason_code
    );
END
$append$;

CREATE FUNCTION auth.resolve_verified_identity(
    p_issuer text,
    p_subject text
) RETURNS TABLE(account_id uuid, account_status text)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $resolve$
    SELECT a.id, a.status
      FROM auth.external_identities AS e
      JOIN auth.accounts AS a ON a.id = e.account_id
     WHERE e.issuer = p_issuer
       AND e.subject = p_subject
       AND octet_length(p_issuer) BETWEEN 1 AND 2048
       AND octet_length(p_subject) BETWEEN 1 AND 1024
     GROUP BY a.id, a.status
    HAVING count(*) = 1
       AND a.status = 'active'
$resolve$;

CREATE FUNCTION auth.create_session(
    p_issuer text,
    p_subject text,
    p_session_digest bytea,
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
AS $create$
DECLARE
    v_account_id uuid;
    v_account_status text;
    v_session_id uuid;
    v_idle_expires_at timestamptz;
    v_absolute_expires_at timestamptz;
BEGIN
    IF p_session_digest IS NULL OR octet_length(p_session_digest) <> 32 THEN
        RAISE EXCEPTION 'session digest must be exactly 32 bytes' USING ERRCODE = '22023';
    END IF;
    IF p_request_id IS NULL THEN
        RAISE EXCEPTION 'request_id is required' USING ERRCODE = '22004';
    END IF;

    SELECT r.account_id, r.account_status
      INTO v_account_id, v_account_status
      FROM auth.resolve_verified_identity(p_issuer, p_subject) AS r;

    IF v_account_id IS NULL OR v_account_status IS DISTINCT FROM 'active' THEN
        PERFORM auth.append_global_event(
            'login_failed', p_request_id, 'failure', NULL,
            'identity_not_provisioned'
        );
        RETURN;
    END IF;

    -- Expiry is derived by the database. Callers cannot supply authoritative
    -- timestamps or idle intervals.
    v_idle_expires_at := now() + interval '30 minutes';
    v_absolute_expires_at := now() + interval '12 hours';

    INSERT INTO auth.web_sessions (
        account_id, session_digest, idle_expires_at, absolute_expires_at
    )
    VALUES (
        v_account_id, p_session_digest, v_idle_expires_at, v_absolute_expires_at
    )
    RETURNING id INTO v_session_id;

    PERFORM auth.append_global_event(
        'login_succeeded', p_request_id, 'success', v_account_id, NULL
    );

    session_id := v_session_id;
    account_id := v_account_id;
    idle_expires_at := v_idle_expires_at;
    absolute_expires_at := v_absolute_expires_at;
    RETURN NEXT;
END
$create$;

CREATE FUNCTION auth.validate_session(
    p_session_digest bytea
) RETURNS TABLE(
    session_id uuid,
    account_id uuid,
    idle_expires_at timestamptz,
    absolute_expires_at timestamptz
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $validate$
BEGIN
    IF p_session_digest IS NULL OR octet_length(p_session_digest) <> 32 THEN
        RETURN;
    END IF;

    RETURN QUERY
    UPDATE auth.web_sessions AS s
       SET last_seen_at = now(),
           idle_expires_at = least(
               s.absolute_expires_at,
               now() + interval '30 minutes'
           )
      FROM auth.accounts AS a
     WHERE s.session_digest = p_session_digest
       AND a.id = s.account_id
       AND a.status = 'active'
       AND s.revoked_at IS NULL
       AND s.idle_expires_at > now()
       AND s.absolute_expires_at > now()
    RETURNING
        s.id,
        s.account_id,
        s.idle_expires_at,
        s.absolute_expires_at;
END
$validate$;

CREATE FUNCTION auth.rotate_session(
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
        account_id, session_digest, idle_expires_at, absolute_expires_at
    )
    VALUES (
        v_old.account_id, p_new_digest, v_idle_expires_at, v_old.absolute_expires_at
    )
    RETURNING id INTO v_session_id;

    UPDATE auth.web_sessions
       SET revoked_at = now(),
           rotated_to = p_new_digest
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

CREATE FUNCTION auth.revoke_session(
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
       SET revoked_at = now()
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

CREATE FUNCTION auth.record_login_failure(
    p_request_id uuid,
    p_reason_code text
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $failure$
BEGIN
    PERFORM auth.append_global_event(
        'login_failed', p_request_id, 'failure', NULL, p_reason_code
    );
END
$failure$;

ALTER FUNCTION auth.append_global_event(text, uuid, text, uuid, text)
    OWNER TO opspilot_audit_fn_owner;
ALTER FUNCTION auth.resolve_verified_identity(text, text)
    OWNER TO opspilot_identity_resolver_owner;
ALTER FUNCTION auth.create_session(text, text, bytea, uuid)
    OWNER TO opspilot_session_fn_owner;
ALTER FUNCTION auth.validate_session(bytea)
    OWNER TO opspilot_session_fn_owner;
ALTER FUNCTION auth.rotate_session(bytea, bytea, uuid)
    OWNER TO opspilot_session_fn_owner;
ALTER FUNCTION auth.revoke_session(bytea, uuid, text)
    OWNER TO opspilot_session_fn_owner;
ALTER FUNCTION auth.record_login_failure(uuid, text)
    OWNER TO opspilot_audit_fn_owner;

REVOKE ALL ON FUNCTION auth.append_global_event(text, uuid, text, uuid, text)
    FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.resolve_verified_identity(text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.create_session(text, text, bytea, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.validate_session(bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.rotate_session(bytea, bytea, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.revoke_session(bytea, uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.record_login_failure(uuid, text) FROM PUBLIC;

-- Runtime auth pool executes the public boundary only.
GRANT EXECUTE ON FUNCTION auth.resolve_verified_identity(text, text)
    TO opspilot_auth;
GRANT EXECUTE ON FUNCTION auth.create_session(text, text, bytea, uuid)
    TO opspilot_auth;
GRANT EXECUTE ON FUNCTION auth.validate_session(bytea)
    TO opspilot_auth;
GRANT EXECUTE ON FUNCTION auth.rotate_session(bytea, bytea, uuid)
    TO opspilot_auth;
GRANT EXECUTE ON FUNCTION auth.revoke_session(bytea, uuid, text)
    TO opspilot_auth;
GRANT EXECUTE ON FUNCTION auth.record_login_failure(uuid, text)
    TO opspilot_auth;

-- Internal function owners call each other; runtime roles never execute these
-- internal helpers directly.
GRANT EXECUTE ON FUNCTION auth.resolve_verified_identity(text, text)
    TO opspilot_session_fn_owner;
GRANT EXECUTE ON FUNCTION auth.append_global_event(text, uuid, text, uuid, text)
    TO opspilot_session_fn_owner, opspilot_audit_fn_owner;

-- Tenant schema: add the nullable account link and replace the single ALL
-- policies with command-specific policies. The tenant predicate is preserved
-- for every command. The additional SELECT path is self-membership discovery
-- only; it is not authentication and does not permit self-service writes.
ALTER TABLE organisation_members
    ADD COLUMN account_id uuid REFERENCES auth.accounts(id) ON DELETE RESTRICT;

CREATE INDEX organisation_members_account_lookup
    ON organisation_members (account_id, status, organisation_id)
    WHERE account_id IS NOT NULL;

CREATE UNIQUE INDEX organisation_members_org_account_unique
    ON organisation_members (organisation_id, account_id)
    WHERE account_id IS NOT NULL;

DROP POLICY organisations_tenant_isolation ON organisations;
DROP POLICY organisation_members_tenant_isolation ON organisation_members;

CREATE POLICY organisations_select ON organisations
    FOR SELECT USING (
        id = nullif(current_setting('app.tenant_id', true), '')::uuid
        OR EXISTS (
            SELECT 1
              FROM organisation_members AS m
             WHERE m.organisation_id = organisations.id
               AND m.account_id = nullif(current_setting('app.user_id', true), '')::uuid
               AND m.status = 'active'
               AND organisations.status = 'active'
        )
    );
CREATE POLICY organisations_insert ON organisations
    FOR INSERT WITH CHECK (
        id = nullif(current_setting('app.tenant_id', true), '')::uuid
    );
CREATE POLICY organisations_update ON organisations
    FOR UPDATE
    USING (id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY organisations_delete ON organisations
    FOR DELETE USING (
        id = nullif(current_setting('app.tenant_id', true), '')::uuid
    );

CREATE POLICY organisation_members_select ON organisation_members
    FOR SELECT USING (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
        OR account_id = nullif(current_setting('app.user_id', true), '')::uuid
    );
CREATE POLICY organisation_members_insert ON organisation_members
    FOR INSERT WITH CHECK (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    );
CREATE POLICY organisation_members_update ON organisation_members
    FOR UPDATE
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY organisation_members_delete ON organisation_members
    FOR DELETE USING (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    );

-- The tenant application may manage membership profile/role/status fields but
-- may not link an account_id. Account linking is an administrative identity
-- action and must not be available to the tenant runtime pool.
REVOKE INSERT, UPDATE ON organisation_members FROM opspilot_app;
GRANT INSERT (
    id, organisation_id, identity_subject, email, display_name,
    role, status, created_at, updated_at
) ON organisation_members TO opspilot_app;
GRANT UPDATE (
    email, display_name, role, status, updated_at
) ON organisation_members TO opspilot_app;

-- audit_events keeps its existing tenant policy and append-only grants from
-- 0001/0002. This migration does not remove the tenant audit path.

INSERT INTO schema_migrations (version)
VALUES ('0003_identity_session_foundation');

COMMIT;
