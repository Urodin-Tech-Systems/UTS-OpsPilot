-- 0013_control_plane_tenant_registry
--
-- SEC-001 / ADR-010 stage 1: shared control plane registry.
--
-- Creates the `control` schema in the control-plane database:
--   * control.tenants           -- one row per provisioned tenant database
--   * control.membership_index  -- routing/discovery projection of linked
--                                  memberships (account -> tenant). The
--                                  authoritative membership row lives in the
--                                  tenant database; this index only gates
--                                  routing and is re-validated per request
--                                  inside the tenant database.
--
-- Credential material is NEVER stored here: `credential_env_var` names the
-- environment variable (in the application/operator secret store) that holds
-- the tenant runtime password. The application reads it at connection time.
--
-- Access model:
--   * Tables are owned by opspilot_migrator (SET LOCAL ROLE below).
--   * RLS is enabled + forced. The only policy role is opspilot_control
--     (NOLOGIN group); opspilot_control_login inherits it. Tenant runtime
--     roles and the shared opspilot_app role have no grants here at all.
--   * Provisioning/migration tooling connects as a cluster administrator.
--
-- Tenant status lifecycle: provisioning -> active <-> suspended, failed.
-- A tenant row in any status other than `active` must never be routed to.
--
-- Intentionally not idempotent (house convention); the ledger records once.

BEGIN;

DO $precheck$
DECLARE
    v_missing text;
BEGIN
    SELECT string_agg(t.role_name, ', ' ORDER BY t.role_name)
      INTO v_missing
      FROM unnest(ARRAY[
          'opspilot_control', 'opspilot_control_login', 'opspilot_migrator'
      ]) AS t(role_name)
     WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = t.role_name);

    IF v_missing IS NOT NULL THEN
        RAISE EXCEPTION
            'Required database roles are missing: %. Run infra/db/provision/10_provision_roles.sql first.',
            v_missing;
    END IF;

    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0013';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0012_oidc_logout_hint'
    ) THEN
        RAISE EXCEPTION '0012_oidc_logout_hint must be applied before 0013';
    END IF;

    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0013_control_plane_tenant_registry'
    ) THEN
        RAISE EXCEPTION '0013_control_plane_tenant_registry is already recorded';
    END IF;

    IF to_regclass('control.tenants') IS NOT NULL THEN
        RAISE EXCEPTION 'control.tenants already exists; 0013 requires a clean pre-0013 state';
    END IF;
END
$precheck$;

-- CREATE SCHEMA must run as the migration session user (the database owner
-- need not be opspilot_migrator); ownership is then handed to the migrator
-- so the tables below are migrator-owned via SET LOCAL ROLE.
CREATE SCHEMA control;
ALTER SCHEMA control OWNER TO opspilot_migrator;

SET LOCAL ROLE opspilot_migrator;

CREATE TABLE control.tenants (
    organisation_id    uuid PRIMARY KEY,
    db_name            text NOT NULL UNIQUE,
    db_role            text NOT NULL UNIQUE,
    credential_env_var text NOT NULL,
    status             text NOT NULL DEFAULT 'provisioning',
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT tenants_db_name_shape
        CHECK (db_name ~ '^opspilot_tenant_[0-9a-f]{12}$'),
    CONSTRAINT tenants_db_role_shape
        CHECK (db_role ~ '^opspilot_t_[0-9a-f]{12}$'),
    CONSTRAINT tenants_credential_env_shape
        CHECK (credential_env_var ~ '^[A-Z][A-Z0-9_]{7,127}$'),
    CONSTRAINT tenants_status
        CHECK (status IN ('provisioning', 'active', 'suspended', 'failed'))
);

CREATE TABLE control.membership_index (
    account_id        uuid NOT NULL,
    organisation_id   uuid NOT NULL REFERENCES control.tenants (organisation_id) ON DELETE RESTRICT,
    membership_id     uuid,
    role              text NOT NULL,
    status            text NOT NULL,
    updated_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (organisation_id, account_id),
    CONSTRAINT membership_index_role
        CHECK (role IN ('owner', 'admin', 'member', 'viewer')),
    CONSTRAINT membership_index_status
        CHECK (status IN ('active', 'invited', 'suspended', 'removed'))
);

CREATE INDEX membership_index_account_lookup
    ON control.membership_index (account_id, organisation_id)
    WHERE status = 'active';

ALTER TABLE control.tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.tenants FORCE ROW LEVEL SECURITY;
ALTER TABLE control.membership_index ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.membership_index FORCE ROW LEVEL SECURITY;

CREATE POLICY tenants_control_plane_access ON control.tenants
    FOR ALL TO opspilot_control
    USING (true) WITH CHECK (true);

CREATE POLICY membership_index_control_plane_access ON control.membership_index
    FOR ALL TO opspilot_control
    USING (true) WITH CHECK (true);

GRANT USAGE ON SCHEMA control TO opspilot_control;
GRANT SELECT ON control.tenants TO opspilot_control;
GRANT SELECT, INSERT, UPDATE ON control.membership_index TO opspilot_control;

RESET ROLE;

INSERT INTO schema_migrations (version)
VALUES ('0013_control_plane_tenant_registry');

COMMIT;
