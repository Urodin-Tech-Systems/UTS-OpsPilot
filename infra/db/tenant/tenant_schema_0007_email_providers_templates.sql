
-- Tenant schema upgrade 0007: email providers, templates, routing, outbox (MVP 3.2).
-- Mirrors 0019_email_providers_templates. Ledger-guarded by tenant_provisioning.py.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION 'tenant_schema_0001 must be applied before 0007';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations WHERE version = 'tenant_schema_0006'
    ) THEN
        RAISE EXCEPTION 'tenant_schema_0006 must be applied before 0007';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations WHERE version = 'tenant_schema_0007'
    ) THEN
        RAISE EXCEPTION 'tenant_schema_0007 is already recorded';
    END IF;
END
$precheck$;

CREATE TYPE email_provider_type AS ENUM ('smtp', 'sendgrid', 'mailgun', 'ses', 'platform');
CREATE TYPE email_message_category AS ENUM (
    'account_verification', 'invitation', 'password_reset', 'login_security',
    'incident_created', 'incident_escalation', 'incident_assigned', 'incident_status_change',
    'service_health_alert', 'scheduled_report', 'admin_notification'
);

CREATE TABLE email_providers (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id       uuid NOT NULL,
    name                  text NOT NULL,
    type                  email_provider_type NOT NULL,
    status                text NOT NULL DEFAULT 'configured',
    config                jsonb NOT NULL DEFAULT '{}',
    credentials_enc       text,
    credentials_hint      text,
    sender_name           text,
    sender_address        text NOT NULL,
    reply_to_address      text,
    verified_at           timestamptz,
    verification_error    text,
    last_used_at          timestamptz,
    created_by_member_id  uuid NOT NULL,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT email_providers_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT email_providers_creator_fk
        FOREIGN KEY (organisation_id, created_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT email_providers_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT email_providers_name_bounds CHECK (char_length(btrim(name)) BETWEEN 1 AND 120),
    CONSTRAINT email_providers_status CHECK (status IN ('configured', 'verified', 'disabled', 'error')),
    CONSTRAINT email_providers_sender_address_format CHECK (sender_address ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    CONSTRAINT email_providers_reply_to_format CHECK (reply_to_address IS NULL OR reply_to_address ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    CONSTRAINT email_providers_credentials_hint_bounds CHECK (credentials_hint IS NULL OR char_length(credentials_hint) BETWEEN 1 AND 200),
    CONSTRAINT email_providers_verification_error_bounds CHECK (verification_error IS NULL OR char_length(verification_error) BETWEEN 1 AND 500)
);
CREATE INDEX email_providers_org_status ON email_providers (organisation_id, status);
CREATE INDEX email_providers_org_type ON email_providers (organisation_id, type);

CREATE TABLE email_templates (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id       uuid NOT NULL,
    category              email_message_category NOT NULL,
    name                  text NOT NULL,
    version               integer NOT NULL DEFAULT 1,
    subject_template      text NOT NULL,
    html_template         text NOT NULL,
    text_template         text NOT NULL,
    sender_name_override  text,
    sender_address_override text,
    is_active             boolean NOT NULL DEFAULT true,
    is_system             boolean NOT NULL DEFAULT false,
    created_by_member_id  uuid,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT email_templates_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT email_templates_creator_fk
        FOREIGN KEY (organisation_id, created_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT email_templates_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT email_templates_org_category_version_unique UNIQUE (organisation_id, category, version),
    CONSTRAINT email_templates_name_bounds CHECK (char_length(btrim(name)) BETWEEN 1 AND 120),
    CONSTRAINT email_templates_subject_bounds CHECK (char_length(btrim(subject_template)) BETWEEN 1 AND 200),
    CONSTRAINT email_templates_html_bounds CHECK (char_length(html_template) BETWEEN 1 AND 50000),
    CONSTRAINT email_templates_text_bounds CHECK (char_length(text_template) BETWEEN 1 AND 20000),
    CONSTRAINT email_templates_version_positive CHECK (version > 0)
);
CREATE INDEX email_templates_org_category_active ON email_templates (organisation_id, category, is_active) WHERE is_active;

CREATE TABLE email_routing_policies (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id       uuid NOT NULL,
    category              email_message_category NOT NULL,
    primary_provider_id   uuid,
    fallback_provider_id  uuid,
    fallback_policy       text NOT NULL DEFAULT 'platform_if_available',
    enabled               boolean NOT NULL DEFAULT true,
    updated_by_member_id  uuid NOT NULL,
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT email_routing_policies_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT email_routing_policies_updater_fk
        FOREIGN KEY (organisation_id, updated_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT email_routing_policies_primary_fk
        FOREIGN KEY (organisation_id, primary_provider_id)
        REFERENCES email_providers (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT email_routing_policies_fallback_fk
        FOREIGN KEY (organisation_id, fallback_provider_id)
        REFERENCES email_providers (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT email_routing_policies_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT email_routing_policies_org_category_unique UNIQUE (organisation_id, category),
    CONSTRAINT email_routing_policies_fallback_policy CHECK (fallback_policy IN ('platform_if_available', 'fail', 'queue')),
    CONSTRAINT email_routing_policies_no_self_fallback CHECK (primary_provider_id IS DISTINCT FROM fallback_provider_id)
);
CREATE INDEX email_routing_policies_org ON email_routing_policies (organisation_id);

CREATE TABLE email_outbox (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id       uuid NOT NULL,
    notification_id       uuid,
    category              email_message_category NOT NULL,
    recipient_email       text NOT NULL,
    recipient_name        text,
    subject               text NOT NULL,
    html_body             text NOT NULL,
    text_body             text NOT NULL,
    provider_id           uuid,
    provider_type         email_provider_type,
    sender_name           text NOT NULL,
    sender_address        text NOT NULL,
    reply_to_address      text,
    status                text NOT NULL DEFAULT 'pending',
    attempts              integer NOT NULL DEFAULT 0,
    max_attempts          integer NOT NULL DEFAULT 5,
    next_attempt_at       timestamptz NOT NULL DEFAULT now(),
    last_error            text,
    last_response_status  integer,
    sent_at               timestamptz,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT email_outbox_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT email_outbox_notification_fk
        FOREIGN KEY (organisation_id, notification_id)
        REFERENCES notifications (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT email_outbox_provider_fk
        FOREIGN KEY (organisation_id, provider_id)
        REFERENCES email_providers (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT email_outbox_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT email_outbox_recipient_format CHECK (recipient_email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    CONSTRAINT email_outbox_subject_bounds CHECK (char_length(btrim(subject)) BETWEEN 1 AND 200),
    CONSTRAINT email_outbox_html_bounds CHECK (char_length(html_body) BETWEEN 1 AND 50000),
    CONSTRAINT email_outbox_text_bounds CHECK (char_length(text_body) BETWEEN 1 AND 20000),
    CONSTRAINT email_outbox_sender_address_format CHECK (sender_address ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    CONSTRAINT email_outbox_status CHECK (status IN ('pending', 'processing', 'delivered', 'failed', 'dead')),
    CONSTRAINT email_outbox_attempts_bounds CHECK (attempts >= 0 AND attempts <= 100),
    CONSTRAINT email_outbox_max_attempts_bounds CHECK (max_attempts >= 1 AND max_attempts <= 100),
    CONSTRAINT email_outbox_error_bounds CHECK (last_error IS NULL OR char_length(last_error) BETWEEN 1 AND 500)
);
CREATE INDEX email_outbox_claimable ON email_outbox (organisation_id, next_attempt_at, status) WHERE status IN ('pending', 'processing', 'failed');
CREATE INDEX email_outbox_org_category ON email_outbox (organisation_id, category, status);

ALTER TABLE email_providers ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_providers FORCE ROW LEVEL SECURITY;
ALTER TABLE email_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_templates FORCE ROW LEVEL SECURITY;
ALTER TABLE email_routing_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_routing_policies FORCE ROW LEVEL SECURITY;
ALTER TABLE email_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_outbox FORCE ROW LEVEL SECURITY;

CREATE POLICY email_providers_tenant_isolation ON email_providers
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY email_templates_tenant_isolation ON email_templates
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY email_routing_policies_tenant_isolation ON email_routing_policies
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY email_outbox_tenant_isolation ON email_outbox
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

GRANT SELECT, INSERT, UPDATE ON email_providers, email_templates, email_routing_policies, email_outbox TO __TENANT_ROLE__;

INSERT INTO schema_migrations (version) VALUES ('tenant_schema_0007');

COMMIT;

