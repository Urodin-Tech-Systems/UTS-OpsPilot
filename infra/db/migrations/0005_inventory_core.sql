-- 0005_inventory_core
--
-- Adds the first organisation-scoped operational capability: sites and the
-- infrastructure assets placed at those sites.
--
-- Scope: tenant inventory schema, constraints, indexes, forced RLS and
-- least-privilege runtime grants. No control-plane, monitoring, discovery or
-- billing schema is created here.
--
-- Approved boundary:
--   * The MD approved the inventory.read / inventory.write / inventory.manage
--     permission matrix on 2026-12-01.
--   * Field, lifecycle and audit details are the design baseline in
--     docs/product/INVENTORY-CORE-DESIGN.md. They are implemented here as the
--     proposed baseline and remain subject to independent database review.
--   * No serial-number uniqueness is enforced, because the design states it must
--     not be assumed without explicit product review.
--
-- Security model:
--   * Tenant rows carry organisation_id and are protected by enabled + forced
--     RLS using the transaction-local app.tenant_id value.
--   * A composite foreign key prevents an asset from referencing a site in a
--     different organisation.
--   * The runtime tenant role gets SELECT/INSERT/UPDATE only. There is no
--     hard-delete grant and no delete route; lifecycle uses archive/restore.
--   * Archive is represented by status plus archived_at, kept consistent by a
--     table check constraint.
--   * Audit uses the existing tenant audit_events table and append-only grants.
--     The API writes the audit row in the same transaction as the mutation.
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
      FROM unnest(ARRAY['opspilot_app', 'opspilot_migrator']) AS t(role_name)
     WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = t.role_name);

    IF v_missing IS NOT NULL THEN
        RAISE EXCEPTION
            'Required database roles are missing: %. Run infra/db/provision/10_provision_roles.sql first.',
            v_missing;
    END IF;

    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0005';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0004_oidc_transaction_store'
    ) THEN
        RAISE EXCEPTION '0004_oidc_transaction_store must be applied before 0005';
    END IF;

    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0005_inventory_core'
    ) THEN
        RAISE EXCEPTION '0005_inventory_core is already recorded';
    END IF;

    IF to_regclass('public.sites') IS NOT NULL
       OR to_regclass('public.assets') IS NOT NULL THEN
        RAISE EXCEPTION
            'sites or assets already exists; 0005 requires a clean pre-0005 state';
    END IF;
END
$precheck$;

-- ---------------------------------------------------------------- sites
CREATE TABLE sites (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL,
    name            text NOT NULL,
    name_key        text GENERATED ALWAYS AS (lower(btrim(name))) STORED,
    address         text,
    status          text NOT NULL DEFAULT 'active',
    archived_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT sites_organisation_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT sites_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT sites_organisation_name_key_unique UNIQUE (organisation_id, name_key),
    CONSTRAINT sites_name_bounds CHECK (
        char_length(btrim(name)) BETWEEN 1 AND 120
    ),
    CONSTRAINT sites_address_bounds CHECK (
        address IS NULL OR char_length(address) BETWEEN 0 AND 500
    ),
    CONSTRAINT sites_status CHECK (status IN ('active', 'archived')),
    CONSTRAINT sites_archived_at_consistent CHECK (
        (status = 'archived' AND archived_at IS NOT NULL)
        OR (status = 'active' AND archived_at IS NULL)
    )
);

CREATE INDEX sites_tenant_status_name
    ON sites (organisation_id, status, name_key);

-- ---------------------------------------------------------------- assets
CREATE TABLE assets (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL,
    site_id         uuid,
    name            text NOT NULL,
    name_key        text GENERATED ALWAYS AS (lower(btrim(name))) STORED,
    asset_type      text NOT NULL,
    status          text NOT NULL DEFAULT 'active',
    hostname        text,
    serial_number   text,
    archived_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT assets_organisation_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT assets_organisation_site_fk
        FOREIGN KEY (organisation_id, site_id)
        REFERENCES sites (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT assets_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT assets_organisation_name_key_unique UNIQUE (organisation_id, name_key),
    CONSTRAINT assets_name_bounds CHECK (
        char_length(btrim(name)) BETWEEN 1 AND 160
    ),
    CONSTRAINT assets_asset_type CHECK (
        asset_type IN ('server', 'network', 'storage', 'endpoint', 'other')
    ),
    CONSTRAINT assets_status CHECK (
        status IN ('active', 'maintenance', 'archived')
    ),
    CONSTRAINT assets_archived_at_consistent CHECK (
        (status = 'archived' AND archived_at IS NOT NULL)
        OR (status <> 'archived' AND archived_at IS NULL)
    ),
    CONSTRAINT assets_hostname_bounds CHECK (
        hostname IS NULL OR char_length(hostname) BETWEEN 0 AND 255
    ),
    CONSTRAINT assets_serial_number_bounds CHECK (
        serial_number IS NULL OR char_length(serial_number) BETWEEN 0 AND 160
    )
);

CREATE INDEX assets_tenant_status_site_name
    ON assets (organisation_id, status, site_id, name_key);
CREATE INDEX assets_tenant_site
    ON assets (organisation_id, site_id)
    WHERE site_id IS NOT NULL;

-- ---------------------------------------------------------------- RLS
ALTER TABLE sites ENABLE ROW LEVEL SECURITY;
ALTER TABLE sites FORCE ROW LEVEL SECURITY;

CREATE POLICY sites_tenant_isolation ON sites
    USING (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    )
    WITH CHECK (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    );

ALTER TABLE assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE assets FORCE ROW LEVEL SECURITY;

CREATE POLICY assets_tenant_isolation ON assets
    USING (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    )
    WITH CHECK (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    );

-- ---------------------------------------------------------------- grants
-- The runtime tenant pool may read, create and update. Archive/restore are
-- UPDATE operations. No DELETE grant is issued: lifecycle is archive-only.
GRANT SELECT, INSERT, UPDATE ON sites, assets TO opspilot_app;

INSERT INTO schema_migrations (version)
VALUES ('0005_inventory_core');

COMMIT;
