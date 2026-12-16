-- Tenant schema upgrade 0009: email delivery pipeline (MVP 3.3).
-- Mirrors 0021_email_delivery_pipeline. Ledger-guarded by tenant_provisioning.py.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION 'tenant_schema_0001 must be applied before 0009';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations WHERE version = 'tenant_schema_0008'
    ) THEN
        RAISE EXCEPTION 'tenant_schema_0008 must be applied before 0009';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations WHERE version = 'tenant_schema_0009'
    ) THEN
        RAISE EXCEPTION 'tenant_schema_0009 is already recorded';
    END IF;
END
$precheck$;

ALTER TABLE email_outbox
    ADD COLUMN dedupe_key             text,
    ADD COLUMN template_id            uuid,
    ADD COLUMN template_version       integer,
    ADD COLUMN routing_policy_id      uuid,
    ADD COLUMN claimed_by             text,
    ADD COLUMN claim_token            uuid,
    ADD COLUMN lease_expires_at       timestamptz,
    ADD COLUMN provider_message_id    text,
    ADD COLUMN last_attempt_at        timestamptz,
    ADD COLUMN fallback_used          boolean NOT NULL DEFAULT false,
    ADD COLUMN fallback_reason        text;

ALTER TABLE email_outbox
    ADD CONSTRAINT email_outbox_template_fk
        FOREIGN KEY (organisation_id, template_id)
        REFERENCES email_templates (organisation_id, id) ON DELETE SET NULL,
    ADD CONSTRAINT email_outbox_routing_policy_fk
        FOREIGN KEY (organisation_id, routing_policy_id)
        REFERENCES email_routing_policies (organisation_id, id) ON DELETE SET NULL;

ALTER TABLE email_outbox DROP CONSTRAINT email_outbox_status;
ALTER TABLE email_outbox ADD CONSTRAINT email_outbox_status
    CHECK (status IN ('pending', 'processing', 'delivered', 'failed', 'dead'));

ALTER TABLE email_outbox ADD CONSTRAINT email_outbox_claim_shape CHECK (
    (status = 'processing' AND claimed_by IS NOT NULL AND claim_token IS NOT NULL
        AND lease_expires_at IS NOT NULL)
    OR (status <> 'processing' AND claimed_by IS NULL AND claim_token IS NULL
        AND lease_expires_at IS NULL)
);
ALTER TABLE email_outbox ADD CONSTRAINT email_outbox_claimed_by_bounds
    CHECK (claimed_by IS NULL OR char_length(claimed_by) BETWEEN 1 AND 128);
ALTER TABLE email_outbox ADD CONSTRAINT email_outbox_dedupe_bounds
    CHECK (dedupe_key IS NULL OR char_length(dedupe_key) BETWEEN 1 AND 256);
ALTER TABLE email_outbox ADD CONSTRAINT email_outbox_provider_message_id_bounds
    CHECK (provider_message_id IS NULL OR char_length(provider_message_id) BETWEEN 1 AND 255);
ALTER TABLE email_outbox ADD CONSTRAINT email_outbox_fallback_reason_bounds
    CHECK (fallback_reason IS NULL OR char_length(fallback_reason) BETWEEN 1 AND 200);

CREATE UNIQUE INDEX email_outbox_org_dedupe_unique
    ON email_outbox (organisation_id, dedupe_key)
    WHERE dedupe_key IS NOT NULL;

CREATE INDEX email_outbox_claimable_lease
    ON email_outbox (organisation_id, next_attempt_at, lease_expires_at)
    WHERE status IN ('pending', 'processing', 'failed');

CREATE TABLE email_delivery_attempts (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id     uuid NOT NULL,
    outbox_id           uuid NOT NULL,
    attempt_number      integer NOT NULL,
    provider_id         uuid,
    provider_type       email_provider_type,
    sender_address      text NOT NULL,
    recipient_email     text NOT NULL,
    status              text NOT NULL,
    error_code          text,
    response_status     integer,
    provider_message_id text,
    started_at          timestamptz NOT NULL DEFAULT now(),
    finished_at         timestamptz,
    CONSTRAINT email_delivery_attempts_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT email_delivery_attempts_outbox_fk
        FOREIGN KEY (organisation_id, outbox_id)
        REFERENCES email_outbox (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT email_delivery_attempts_provider_fk
        FOREIGN KEY (organisation_id, provider_id)
        REFERENCES email_providers (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT email_delivery_attempts_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT email_delivery_attempts_number_positive CHECK (attempt_number > 0),
    CONSTRAINT email_delivery_attempts_status
        CHECK (status IN ('delivered', 'failed', 'permanent')),
    CONSTRAINT email_delivery_attempts_error_bounds
        CHECK (error_code IS NULL OR char_length(error_code) BETWEEN 1 AND 100)
);
CREATE INDEX email_delivery_attempts_outbox
    ON email_delivery_attempts (organisation_id, outbox_id, attempt_number);

CREATE TABLE email_branding (
    organisation_id uuid PRIMARY KEY,
    brand_name      text,
    primary_color   text NOT NULL DEFAULT '#1f4e79',
    logo_url        text,
    support_email   text,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT email_branding_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT email_branding_brand_name_bounds
        CHECK (brand_name IS NULL OR char_length(btrim(brand_name)) BETWEEN 1 AND 120),
    CONSTRAINT email_branding_primary_color_format
        CHECK (primary_color ~ '^#[0-9A-Fa-f]{6}$'),
    CONSTRAINT email_branding_logo_url_bounds
        CHECK (logo_url IS NULL OR char_length(logo_url) BETWEEN 1 AND 2048),
    CONSTRAINT email_branding_support_email_format
        CHECK (support_email IS NULL OR support_email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$')
);

ALTER TABLE email_delivery_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_delivery_attempts FORCE ROW LEVEL SECURITY;
ALTER TABLE email_branding ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_branding FORCE ROW LEVEL SECURITY;

CREATE POLICY email_delivery_attempts_tenant_isolation ON email_delivery_attempts
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY email_branding_tenant_isolation ON email_branding
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

GRANT SELECT, INSERT, UPDATE ON email_delivery_attempts, email_branding TO __TENANT_ROLE__;

INSERT INTO schema_migrations (version) VALUES ('tenant_schema_0009');

COMMIT;
