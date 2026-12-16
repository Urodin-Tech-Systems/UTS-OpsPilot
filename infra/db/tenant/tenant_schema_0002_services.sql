-- Tenant schema upgrade 0002: Service Registry and Monitoring Foundation.
--
-- Applied by tenant_provisioning.py to each per-tenant database when ledger
-- version 'tenant_schema_0002' is absent (fresh tenants: immediately after
-- tenant_schema_0001; existing tenants: on next provisioning run). Retries
-- are safe: the ledger check in the provisioning tool prevents re-runs.
-- Mirrors the tenant tables in infra/db/migrations/0014_service_monitoring.sql
-- (without the control-plane token index, which lives only in the control DB).

BEGIN;

CREATE TABLE services (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL,
    identifier      text NOT NULL,
    name            text NOT NULL,
    description     text,
    category        text NOT NULL,
    environment     text NOT NULL,
    criticality     text NOT NULL,
    owner_member_id uuid,
    primary_site_id uuid,
    status          text NOT NULL DEFAULT 'active',
    archived_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT services_organisation_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT services_owner_fk
        FOREIGN KEY (organisation_id, owner_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT services_site_fk
        FOREIGN KEY (organisation_id, primary_site_id)
        REFERENCES sites (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT services_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT services_org_identifier_unique UNIQUE (organisation_id, identifier),
    CONSTRAINT services_identifier_shape
        CHECK (identifier ~ '^[a-z0-9]+([a-z0-9-]*[a-z0-9])?$'
               AND char_length(identifier) BETWEEN 2 AND 63),
    CONSTRAINT services_name_bounds CHECK (char_length(btrim(name)) BETWEEN 1 AND 160),
    CONSTRAINT services_description_bounds
        CHECK (description IS NULL OR char_length(description) BETWEEN 0 AND 1000),
    CONSTRAINT services_category_bounds CHECK (char_length(btrim(category)) BETWEEN 1 AND 80),
    CONSTRAINT services_environment
        CHECK (environment IN ('production', 'staging', 'development')),
    CONSTRAINT services_criticality
        CHECK (criticality IN ('critical', 'high', 'medium', 'low')),
    CONSTRAINT services_status CHECK (status IN ('active', 'archived')),
    CONSTRAINT services_archived_at_consistent CHECK (
        (status = 'archived' AND archived_at IS NOT NULL)
        OR (status = 'active' AND archived_at IS NULL)
    )
);
CREATE INDEX services_tenant_status_env ON services (organisation_id, status, environment);

CREATE TABLE service_assets (
    organisation_id uuid NOT NULL,
    service_id      uuid NOT NULL,
    asset_id        uuid NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (service_id, asset_id),
    CONSTRAINT service_assets_service_fk
        FOREIGN KEY (organisation_id, service_id)
        REFERENCES services (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT service_assets_asset_fk
        FOREIGN KEY (organisation_id, asset_id)
        REFERENCES assets (organisation_id, id) ON DELETE RESTRICT
);
CREATE INDEX service_assets_asset_idx ON service_assets (organisation_id, asset_id);

CREATE TABLE monitoring_sources (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL,
    service_id      uuid NOT NULL,
    label           text NOT NULL,
    token_hash      text NOT NULL UNIQUE,
    status          text NOT NULL DEFAULT 'active',
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    last_used_at    timestamptz,
    CONSTRAINT monitoring_sources_service_fk
        FOREIGN KEY (organisation_id, service_id)
        REFERENCES services (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT monitoring_sources_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT monitoring_sources_label_bounds
        CHECK (char_length(btrim(label)) BETWEEN 1 AND 80),
    CONSTRAINT monitoring_sources_token_hash_shape
        CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT monitoring_sources_status CHECK (status IN ('active', 'revoked'))
);
CREATE INDEX monitoring_sources_service_idx
    ON monitoring_sources (organisation_id, service_id, status);

CREATE TABLE monitoring_events (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL,
    service_id      uuid NOT NULL,
    asset_id        uuid,
    source_id       uuid NOT NULL,
    source_event_id text NOT NULL,
    event_type      text NOT NULL,
    severity        text NOT NULL,
    message         text,
    occurred_at     timestamptz NOT NULL,
    received_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT monitoring_events_service_fk
        FOREIGN KEY (organisation_id, service_id)
        REFERENCES services (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT monitoring_events_asset_fk
        FOREIGN KEY (organisation_id, asset_id)
        REFERENCES assets (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT monitoring_events_source_fk
        FOREIGN KEY (organisation_id, source_id)
        REFERENCES monitoring_sources (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT monitoring_events_dedup_unique
        UNIQUE (service_id, source_id, source_event_id),
    CONSTRAINT monitoring_events_source_event_bounds
        CHECK (char_length(btrim(source_event_id)) BETWEEN 1 AND 128),
    CONSTRAINT monitoring_events_type
        CHECK (event_type IN ('alert', 'heartbeat', 'status_change')),
    CONSTRAINT monitoring_events_severity
        CHECK (severity IN ('ok', 'warning', 'critical')),
    CONSTRAINT monitoring_events_message_bounds
        CHECK (message IS NULL OR char_length(message) BETWEEN 0 AND 1000)
);
CREATE INDEX monitoring_events_service_timeline
    ON monitoring_events (organisation_id, service_id, occurred_at DESC, received_at DESC);

ALTER TABLE services ENABLE ROW LEVEL SECURITY;
ALTER TABLE services FORCE ROW LEVEL SECURITY;
ALTER TABLE service_assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE service_assets FORCE ROW LEVEL SECURITY;
ALTER TABLE monitoring_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE monitoring_sources FORCE ROW LEVEL SECURITY;
ALTER TABLE monitoring_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE monitoring_events FORCE ROW LEVEL SECURITY;

CREATE POLICY services_tenant_isolation ON services
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY service_assets_tenant_isolation ON service_assets
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY monitoring_sources_tenant_isolation ON monitoring_sources
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY monitoring_events_tenant_isolation ON monitoring_events
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

-- Narrow owner policies for monitoring_source_lookup() (see 0014): the
-- NOLOGIN migrator owner is reachable only via that SECURITY DEFINER
-- function, which returns only ids for an exact token-hash match.
CREATE POLICY services_lookup_owner_select ON services
    FOR SELECT TO opspilot_migrator USING (true);
CREATE POLICY monitoring_sources_lookup_owner_select ON monitoring_sources
    FOR SELECT TO opspilot_migrator USING (true);
GRANT SELECT ON services, monitoring_sources TO opspilot_migrator;

GRANT SELECT, INSERT, UPDATE ON services, monitoring_sources TO __TENANT_ROLE__;
GRANT SELECT, INSERT, UPDATE, DELETE ON service_assets TO __TENANT_ROLE__;
GRANT SELECT, INSERT ON monitoring_events TO __TENANT_ROLE__;

CREATE FUNCTION monitoring_source_lookup(p_token_hash text)
RETURNS TABLE (organisation_id uuid, service_id uuid, source_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public
AS $$
    SELECT s.organisation_id, s.service_id, s.id
      FROM monitoring_sources s
      JOIN services svc ON svc.id = s.service_id AND svc.organisation_id = s.organisation_id
     WHERE s.token_hash = p_token_hash
       AND s.status = 'active'
       AND svc.status = 'active'
$$;
ALTER FUNCTION monitoring_source_lookup(text) OWNER TO opspilot_migrator;
REVOKE ALL ON FUNCTION monitoring_source_lookup(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION monitoring_source_lookup(text) TO __TENANT_ROLE__;

INSERT INTO schema_migrations (version) VALUES ('tenant_schema_0002');

COMMIT;
