-- Tenant database schema template (SEC-001 / ADR-010).
--
-- Applied by scripts/security/provision_tenant.py into each fresh per-tenant
-- database, after replacing __TENANT_ROLE__ with the validated tenant runtime
-- role name (opspilot_t_<12 hex>). The provisioning tool checks the
-- schema_migrations ledger first and applies this file only when version
-- 'tenant_schema_0001' is absent, which makes provisioning retries safe.
--
-- This is the tenant-data subset of the shared migrations, with the auth
-- schema removed (accounts/sessions stay in the control plane):
--   organisations, organisation_members (account_id is a plain uuid with no
--   FK: the owning account lives in the control plane), audit_events,
--   sites, assets (+custodian), asset_transfers.
--
-- RLS policies key on app.tenant_id/app.user_id exactly as in the shared
-- schema. In a per-tenant database that is defence in depth only: the
-- primary boundary is PostgreSQL-level (one database + one LOGIN role per
-- tenant), so a forged GUC can only ever address this tenant's own rows.
--
-- Objects are created as the database owner (opspilot_migrator); the tenant
-- runtime role receives least-privilege grants only (no DELETE anywhere,
-- no UPDATE/INSERT on organisation_members.account_id).

BEGIN;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version       text PRIMARY KEY,
    applied_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE organisations (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug           text NOT NULL UNIQUE,
    name           text NOT NULL,
    status         text NOT NULL DEFAULT 'active',
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT organisations_slug_format CHECK (slug ~ '^[a-z0-9]+([a-z0-9-]*[a-z0-9])?$'),
    CONSTRAINT organisations_slug_length CHECK (char_length(slug) BETWEEN 2 AND 63),
    CONSTRAINT organisations_name_nonblank CHECK (length(btrim(name)) > 0),
    CONSTRAINT organisations_status CHECK (status IN ('active', 'suspended'))
);

CREATE TABLE organisation_members (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id       uuid NOT NULL,
    identity_subject      text NOT NULL,
    email                 text NOT NULL,
    display_name          text,
    role                  text NOT NULL DEFAULT 'member',
    status                text NOT NULL DEFAULT 'active',
    account_id            uuid,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT organisation_members_tenant_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT organisation_members_identity_unique
        UNIQUE (organisation_id, identity_subject),
    CONSTRAINT organisation_members_email_unique
        UNIQUE (organisation_id, email),
    CONSTRAINT organisation_members_tenant_id_unique
        UNIQUE (organisation_id, id),
    CONSTRAINT organisation_members_identity_nonblank
        CHECK (length(btrim(identity_subject)) > 0),
    CONSTRAINT organisation_members_email_nonblank
        CHECK (length(btrim(email)) > 0),
    CONSTRAINT organisation_members_role
        CHECK (role IN ('owner', 'admin', 'member', 'viewer')),
    CONSTRAINT organisation_members_status
        CHECK (status IN ('active', 'invited', 'suspended', 'removed'))
);

CREATE INDEX organisation_members_active_by_tenant
    ON organisation_members (organisation_id, created_at DESC)
    WHERE status = 'active';
CREATE INDEX organisation_members_account_lookup
    ON organisation_members (account_id, status, organisation_id)
    WHERE account_id IS NOT NULL;
CREATE UNIQUE INDEX organisation_members_org_account_unique
    ON organisation_members (organisation_id, account_id)
    WHERE account_id IS NOT NULL;

CREATE TABLE audit_events (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id     uuid NOT NULL,
    actor_member_id     uuid,
    action              text NOT NULL,
    entity_type         text NOT NULL,
    entity_id           uuid,
    request_id          text,
    details             jsonb NOT NULL DEFAULT '{}'::jsonb,
    occurred_at         timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT audit_events_organisation_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT audit_events_actor_tenant_fk
        FOREIGN KEY (organisation_id, actor_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT audit_events_action_nonblank CHECK (length(btrim(action)) > 0),
    CONSTRAINT audit_events_entity_type_nonblank CHECK (length(btrim(entity_type)) > 0),
    CONSTRAINT audit_events_details_object CHECK (jsonb_typeof(details) = 'object')
);

CREATE INDEX audit_events_by_tenant_time
    ON audit_events (organisation_id, occurred_at DESC, id DESC);
CREATE INDEX audit_events_by_tenant_entity
    ON audit_events (organisation_id, entity_type, entity_id, occurred_at DESC)
    WHERE entity_id IS NOT NULL;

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

CREATE TABLE assets (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL,
    site_id         uuid,
    custodian_member_id uuid,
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
    CONSTRAINT assets_organisation_custodian_fk
        FOREIGN KEY (organisation_id, custodian_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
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

CREATE TABLE asset_transfers (
    id                          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id             uuid NOT NULL,
    asset_id                    uuid NOT NULL,
    from_custodian_member_id    uuid,
    to_custodian_member_id      uuid,
    from_site_id                uuid,
    to_site_id                  uuid,
    status                      text NOT NULL DEFAULT 'pending',
    notes                       text,
    initiated_by_member_id      uuid NOT NULL,
    completed_by_member_id      uuid,
    cancelled_by_member_id      uuid,
    created_at                  timestamptz NOT NULL DEFAULT now(),
    completed_at                timestamptz,
    cancelled_at                timestamptz,
    CONSTRAINT asset_transfers_organisation_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_organisation_asset_fk
        FOREIGN KEY (organisation_id, asset_id)
        REFERENCES assets (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_from_custodian_fk
        FOREIGN KEY (organisation_id, from_custodian_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_to_custodian_fk
        FOREIGN KEY (organisation_id, to_custodian_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_from_site_fk
        FOREIGN KEY (organisation_id, from_site_id)
        REFERENCES sites (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_to_site_fk
        FOREIGN KEY (organisation_id, to_site_id)
        REFERENCES sites (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_initiator_fk
        FOREIGN KEY (organisation_id, initiated_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_completer_fk
        FOREIGN KEY (organisation_id, completed_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_canceller_fk
        FOREIGN KEY (organisation_id, cancelled_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT asset_transfers_status CHECK (status IN ('pending', 'completed', 'cancelled')),
    CONSTRAINT asset_transfers_notes_bounds CHECK (
        notes IS NULL OR char_length(btrim(notes)) BETWEEN 1 AND 500
    ),
    CONSTRAINT asset_transfers_change_required CHECK (
        from_custodian_member_id IS DISTINCT FROM to_custodian_member_id
        OR from_site_id IS DISTINCT FROM to_site_id
    ),
    CONSTRAINT asset_transfers_lifecycle_consistent CHECK (
        (status = 'pending' AND completed_by_member_id IS NULL AND completed_at IS NULL
            AND cancelled_by_member_id IS NULL AND cancelled_at IS NULL)
        OR (status = 'completed' AND completed_by_member_id IS NOT NULL AND completed_at IS NOT NULL
            AND cancelled_by_member_id IS NULL AND cancelled_at IS NULL)
        OR (status = 'cancelled' AND completed_by_member_id IS NULL AND completed_at IS NULL
            AND cancelled_by_member_id IS NOT NULL AND cancelled_at IS NOT NULL)
    )
);

CREATE UNIQUE INDEX asset_transfers_one_pending_per_asset
    ON asset_transfers (organisation_id, asset_id)
    WHERE status = 'pending';

CREATE INDEX asset_transfers_tenant_asset_created
    ON asset_transfers (organisation_id, asset_id, created_at DESC, id);

-- ------------------------------------------------------------------- RLS
-- Defence in depth inside the single-tenant database (see header).
ALTER TABLE organisations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organisations FORCE ROW LEVEL SECURITY;
ALTER TABLE organisation_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE organisation_members FORCE ROW LEVEL SECURITY;
ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events FORCE ROW LEVEL SECURITY;
ALTER TABLE sites ENABLE ROW LEVEL SECURITY;
ALTER TABLE sites FORCE ROW LEVEL SECURITY;
ALTER TABLE assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE assets FORCE ROW LEVEL SECURITY;
ALTER TABLE asset_transfers ENABLE ROW LEVEL SECURITY;
ALTER TABLE asset_transfers FORCE ROW LEVEL SECURITY;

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

CREATE POLICY audit_events_tenant_isolation
    ON audit_events
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

CREATE POLICY sites_tenant_isolation ON sites
    USING (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    )
    WITH CHECK (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    );

CREATE POLICY assets_tenant_isolation ON assets
    USING (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    )
    WITH CHECK (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    );

CREATE POLICY asset_transfers_tenant_isolation ON asset_transfers
    USING (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    )
    WITH CHECK (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    );

-- ------------------------------------------------------- runtime grants
-- Least privilege for __TENANT_ROLE__: no DELETE anywhere (lifecycle is
-- status-based), and no INSERT/UPDATE on organisation_members.account_id
-- (account linking is an operator action in the control plane).
GRANT USAGE ON SCHEMA public TO __TENANT_ROLE__;
GRANT SELECT, INSERT, UPDATE ON organisations TO __TENANT_ROLE__;
GRANT SELECT ON organisation_members TO __TENANT_ROLE__;
GRANT INSERT (
    id, organisation_id, identity_subject, email, display_name,
    role, status, created_at, updated_at
) ON organisation_members TO __TENANT_ROLE__;
GRANT UPDATE (
    email, display_name, role, status, updated_at
) ON organisation_members TO __TENANT_ROLE__;
GRANT SELECT, INSERT ON audit_events TO __TENANT_ROLE__;
GRANT SELECT, INSERT, UPDATE ON sites, assets, asset_transfers TO __TENANT_ROLE__;
GRANT SELECT ON schema_migrations TO __TENANT_ROLE__;

INSERT INTO schema_migrations (version)
VALUES ('tenant_schema_0001');

COMMIT;
