-- 0017_integrations_automation
--
-- MVP 2D: Integrations & Automation Foundations.
--
-- integrations: tenant-scoped webhook integrations (inbound/outbound).
-- Inbound secrets are stored only as SHA-256 hashes (control-plane
-- index control.integration_token_index resolves the tenant, mirroring
-- monitoring tokens). Outbound signing secrets are Fernet-encrypted at
-- rest (encryption key supplied only via OPSPILOT_INTEGRATION_KEY).
-- Plaintext secrets are shown once at creation/rotation and never
-- returned again.
--
-- inbound_deliveries: one row per inbound delivery attempt; the
-- (organisation, integration, dedupe_key) unique constraint is the
-- replay/idempotency boundary.
--
-- outbound_deliveries: transactional outbox rows enqueued inside the
-- originating operation's transaction; bounded retries with backoff.
--
-- automation_rules / automation_executions: narrow rules (trigger +
-- conditions + one allowed internal action). Execution rows are
-- unique on (organisation, rule, dedupe_key) so loops and retries
-- cannot re-run the same logical action. Automation-sourced events
-- never re-trigger rules (loop prevention, enforced in the store).
--
-- SEC-001 note: per-tenant mode boundary is the separate tenant
-- database/LOGIN role; mirrored into
-- infra/db/tenant/tenant_schema_0005_integrations.sql.
-- Intentionally not idempotent (house convention); ledger records once.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0017';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0016_notifications_reporting'
    ) THEN
        RAISE EXCEPTION '0016_notifications_reporting must be applied before 0017';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0017_integrations_automation'
    ) THEN
        RAISE EXCEPTION '0017_integrations_automation is already recorded';
    END IF;
    IF to_regclass('public.integrations') IS NOT NULL THEN
        RAISE EXCEPTION 'integrations already exists; 0017 needs a clean pre-0017 state';
    END IF;
END
$precheck$;

ALTER TABLE incidents DROP CONSTRAINT incidents_source;
ALTER TABLE incidents ADD CONSTRAINT incidents_source
    CHECK (source IN ('manual', 'monitoring', 'automation'));

-- Integration-sourced monitoring events have no monitoring source.
ALTER TABLE monitoring_events ALTER COLUMN source_id DROP NOT NULL;

CREATE TABLE integrations (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id     uuid NOT NULL,
    name                text NOT NULL,
    description         text NOT NULL DEFAULT '',
    type                text NOT NULL,
    status              text NOT NULL DEFAULT 'enabled',
    config              jsonb NOT NULL DEFAULT '{}'::jsonb,
    secret_hash         text,
    secret_hint         text,
    signing_secret_enc  text,
    last_success_at     timestamptz,
    last_failure_at     timestamptz,
    last_error_code     text,
    created_by_member_id uuid NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT integrations_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT integrations_creator_fk
        FOREIGN KEY (organisation_id, created_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT integrations_name_bounds
        CHECK (char_length(btrim(name)) BETWEEN 1 AND 120),
    CONSTRAINT integrations_desc_bounds
        CHECK (char_length(description) BETWEEN 0 AND 1000),
    CONSTRAINT integrations_type
        CHECK (type IN ('inbound_webhook', 'outbound_webhook')),
    CONSTRAINT integrations_status
        CHECK (status IN ('enabled', 'disabled')),
    CONSTRAINT integrations_secret_shape CHECK (
        (type = 'inbound_webhook' AND secret_hash ~ '^[0-9a-f]{64}$'
            AND signing_secret_enc IS NULL)
        OR (type = 'outbound_webhook' AND secret_hash IS NULL
            AND signing_secret_enc IS NOT NULL AND char_length(signing_secret_enc) > 0)
    ),
    CONSTRAINT integrations_error_bounds
        CHECK (last_error_code IS NULL OR char_length(last_error_code) BETWEEN 1 AND 64)
);
CREATE INDEX integrations_tenant_status
    ON integrations (organisation_id, status, created_at DESC);

CREATE TABLE inbound_deliveries (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id   uuid NOT NULL,
    integration_id    uuid NOT NULL,
    provider_event_id text NOT NULL,
    dedupe_key        text NOT NULL,
    payload_hash      text NOT NULL,
    status            text NOT NULL,
    service_id        uuid,
    incident_id       uuid,
    monitoring_event_id uuid,
    error_code        text,
    received_at       timestamptz NOT NULL DEFAULT now(),
    processed_at      timestamptz,
    CONSTRAINT inbound_deliveries_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT inbound_deliveries_integration_fk
        FOREIGN KEY (organisation_id, integration_id)
        REFERENCES integrations (organisation_id, id) ON DELETE CASCADE,
    CONSTRAINT inbound_deliveries_service_fk
        FOREIGN KEY (organisation_id, service_id)
        REFERENCES services (organisation_id, id) ON DELETE SET NULL (service_id),
    CONSTRAINT inbound_deliveries_incident_fk
        FOREIGN KEY (organisation_id, incident_id)
        REFERENCES incidents (organisation_id, id) ON DELETE SET NULL (incident_id),
    CONSTRAINT inbound_deliveries_event_fk
        FOREIGN KEY (organisation_id, monitoring_event_id)
        REFERENCES monitoring_events (organisation_id, id)
        ON DELETE SET NULL (monitoring_event_id),
    CONSTRAINT inbound_deliveries_dedupe_unique
        UNIQUE (organisation_id, integration_id, dedupe_key),
    CONSTRAINT inbound_deliveries_status
        CHECK (status IN ('received', 'processed', 'duplicate', 'rejected', 'failed')),
    CONSTRAINT inbound_deliveries_provider_bounds
        CHECK (char_length(btrim(provider_event_id)) BETWEEN 1 AND 128),
    CONSTRAINT inbound_deliveries_dedupe_bounds
        CHECK (char_length(btrim(dedupe_key)) BETWEEN 1 AND 256),
    CONSTRAINT inbound_deliveries_hash_shape
        CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT inbound_deliveries_error_bounds
        CHECK (error_code IS NULL OR char_length(error_code) BETWEEN 1 AND 64)
);
CREATE INDEX inbound_deliveries_recent
    ON inbound_deliveries (organisation_id, integration_id, received_at DESC);

CREATE TABLE outbound_deliveries (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id     uuid NOT NULL,
    integration_id      uuid NOT NULL,
    event_type          text NOT NULL,
    payload             jsonb NOT NULL DEFAULT '{}'::jsonb,
    dedupe_key          text NOT NULL,
    status              text NOT NULL DEFAULT 'pending',
    attempts            integer NOT NULL DEFAULT 0,
    max_attempts        integer NOT NULL DEFAULT 5,
    next_attempt_at     timestamptz NOT NULL DEFAULT now(),
    last_response_status integer,
    last_error          text,
    delivered_at        timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT outbound_deliveries_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT outbound_deliveries_integration_fk
        FOREIGN KEY (organisation_id, integration_id)
        REFERENCES integrations (organisation_id, id) ON DELETE CASCADE,
    CONSTRAINT outbound_deliveries_dedupe_unique
        UNIQUE (organisation_id, integration_id, dedupe_key),
    CONSTRAINT outbound_deliveries_status
        CHECK (status IN ('pending', 'delivered', 'failed', 'dead')),
    CONSTRAINT outbound_deliveries_attempts_bounds
        CHECK (attempts >= 0 AND attempts <= 100 AND max_attempts BETWEEN 1 AND 20),
    CONSTRAINT outbound_deliveries_event_bounds
        CHECK (char_length(btrim(event_type)) BETWEEN 1 AND 64),
    CONSTRAINT outbound_deliveries_dedupe_bounds
        CHECK (char_length(btrim(dedupe_key)) BETWEEN 1 AND 256),
    CONSTRAINT outbound_deliveries_error_bounds
        CHECK (last_error IS NULL OR char_length(last_error) BETWEEN 1 AND 200)
);
CREATE INDEX outbound_deliveries_due
    ON outbound_deliveries (organisation_id, status, next_attempt_at);
CREATE INDEX outbound_deliveries_recent
    ON outbound_deliveries (organisation_id, integration_id, created_at DESC);

CREATE TABLE automation_rules (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id     uuid NOT NULL,
    name                text NOT NULL,
    description         text NOT NULL DEFAULT '',
    trigger_event_type  text NOT NULL,
    conditions          jsonb NOT NULL DEFAULT '{}'::jsonb,
    action_type         text NOT NULL,
    action_config       jsonb NOT NULL DEFAULT '{}'::jsonb,
    status              text NOT NULL DEFAULT 'enabled',
    created_by_member_id uuid NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT automation_rules_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT automation_rules_creator_fk
        FOREIGN KEY (organisation_id, created_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT automation_rules_name_bounds
        CHECK (char_length(btrim(name)) BETWEEN 1 AND 120),
    CONSTRAINT automation_rules_desc_bounds
        CHECK (char_length(description) BETWEEN 0 AND 1000),
    CONSTRAINT automation_rules_trigger_bounds
        CHECK (char_length(btrim(trigger_event_type)) BETWEEN 1 AND 64),
    CONSTRAINT automation_rules_action
        CHECK (action_type IN ('create_incident', 'notify_admins')),
    CONSTRAINT automation_rules_status
        CHECK (status IN ('enabled', 'disabled'))
);
CREATE INDEX automation_rules_trigger
    ON automation_rules (organisation_id, trigger_event_type, status);

CREATE TABLE automation_executions (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id     uuid NOT NULL,
    rule_id             uuid NOT NULL,
    trigger_event_type  text NOT NULL,
    trigger_ref         text NOT NULL,
    dedupe_key          text NOT NULL,
    status              text NOT NULL,
    detail              text,
    error_code          text,
    incident_id         uuid,
    executed_at         timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT automation_executions_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT automation_executions_rule_fk
        FOREIGN KEY (organisation_id, rule_id)
        REFERENCES automation_rules (organisation_id, id) ON DELETE CASCADE,
    CONSTRAINT automation_executions_incident_fk
        FOREIGN KEY (organisation_id, incident_id)
        REFERENCES incidents (organisation_id, id) ON DELETE SET NULL (incident_id),
    CONSTRAINT automation_executions_dedupe_unique
        UNIQUE (organisation_id, rule_id, dedupe_key),
    CONSTRAINT automation_executions_status
        CHECK (status IN ('succeeded', 'failed', 'skipped')),
    CONSTRAINT automation_executions_ref_bounds
        CHECK (char_length(btrim(trigger_ref)) BETWEEN 1 AND 256),
    CONSTRAINT automation_executions_dedupe_bounds
        CHECK (char_length(btrim(dedupe_key)) BETWEEN 1 AND 256),
    CONSTRAINT automation_executions_detail_bounds
        CHECK (detail IS NULL OR char_length(detail) BETWEEN 0 AND 500),
    CONSTRAINT automation_executions_error_bounds
        CHECK (error_code IS NULL OR char_length(error_code) BETWEEN 1 AND 64)
);
CREATE INDEX automation_executions_recent
    ON automation_executions (organisation_id, rule_id, executed_at DESC);

CREATE TABLE control.integration_token_index (
    token_hash      text PRIMARY KEY,
    organisation_id uuid NOT NULL,
    integration_id  uuid NOT NULL,
    status          text NOT NULL DEFAULT 'active',
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT integration_token_index_hash_shape CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT integration_token_index_status CHECK (status IN ('active', 'revoked'))
);
ALTER TABLE control.integration_token_index OWNER TO opspilot_migrator;

ALTER TABLE integrations ENABLE ROW LEVEL SECURITY;
ALTER TABLE integrations FORCE ROW LEVEL SECURITY;
ALTER TABLE inbound_deliveries ENABLE ROW LEVEL SECURITY;
ALTER TABLE inbound_deliveries FORCE ROW LEVEL SECURITY;
ALTER TABLE outbound_deliveries ENABLE ROW LEVEL SECURITY;
ALTER TABLE outbound_deliveries FORCE ROW LEVEL SECURITY;
ALTER TABLE automation_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE automation_rules FORCE ROW LEVEL SECURITY;
ALTER TABLE automation_executions ENABLE ROW LEVEL SECURITY;
ALTER TABLE automation_executions FORCE ROW LEVEL SECURITY;

CREATE POLICY integrations_tenant_isolation ON integrations
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY inbound_deliveries_tenant_isolation ON inbound_deliveries
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY outbound_deliveries_tenant_isolation ON outbound_deliveries
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY automation_rules_tenant_isolation ON automation_rules
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY automation_executions_tenant_isolation ON automation_executions
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE control.integration_token_index ENABLE ROW LEVEL SECURITY;
ALTER TABLE control.integration_token_index FORCE ROW LEVEL SECURITY;
CREATE POLICY integration_token_index_control_access ON control.integration_token_index
    FOR ALL TO opspilot_control USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE, DELETE
    ON integrations, outbound_deliveries, automation_rules TO opspilot_app;
GRANT SELECT, INSERT, UPDATE ON inbound_deliveries, automation_executions TO opspilot_app;
GRANT SELECT, INSERT, UPDATE ON control.integration_token_index TO opspilot_control;

-- Shared-mode tenant location: narrow SECURITY DEFINER lookup, mirroring
-- monitoring_source_lookup(). Returns only ids for an exact token-hash
-- match; tenant context and status are re-checked in the store.
CREATE POLICY integrations_lookup_owner_select ON integrations
    FOR SELECT TO opspilot_migrator USING (true);
GRANT SELECT ON integrations TO opspilot_migrator;

CREATE FUNCTION integration_token_lookup(p_token_hash text)
RETURNS TABLE (organisation_id uuid, integration_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public
AS $$
    SELECT i.organisation_id, i.id
      FROM integrations i
     WHERE i.secret_hash = p_token_hash
       AND i.type = 'inbound_webhook'
       AND i.status = 'enabled'
$$;
ALTER FUNCTION integration_token_lookup(text) OWNER TO opspilot_migrator;
REVOKE ALL ON FUNCTION integration_token_lookup(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION integration_token_lookup(text) TO opspilot_app;

INSERT INTO schema_migrations (version) VALUES ('0017_integrations_automation');

COMMIT;
