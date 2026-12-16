-- 0016_notifications_reporting
--
-- MVP 2C: Notifications & Operational Reporting.
--
-- notifications: per-recipient in-app notifications generated inside the
-- originating incident/service transaction. The (organisation,
-- recipient, dedupe_key) unique constraint is the idempotency boundary:
-- replayed monitoring events or retried operations cannot create a
-- second notification for the same recipient and logical event.
--
-- notification_preferences: user-level (member-level) category toggles
-- applied at generation time. Absence of a row means the sensible
-- defaults (all enabled); only significant health transitions are
-- eligible, so routine healthy/heartbeat events stay silent.
--
-- notification_outbox: transactional outbox. Every notification gets an
-- in_app row (status delivered). An email row is recorded per
-- notification: pending when an SMTP host is configured, otherwise
-- skipped_not_configured (no provider is invented and no secret is
-- required). Email delivery happens in process_email_outbox(), outside
-- incident transactions, so provider failure can never fail an
-- incident operation.
--
-- SEC-001 note: per-tenant mode boundary is the separate tenant
-- database/LOGIN role; this file is mirrored into
-- infra/db/tenant/tenant_schema_0004_notifications.sql.
--
-- Intentionally not idempotent (house convention); the ledger records once.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0016';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0015_incident_management'
    ) THEN
        RAISE EXCEPTION '0015_incident_management must be applied before 0016';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0016_notifications_reporting'
    ) THEN
        RAISE EXCEPTION '0016_notifications_reporting is already recorded';
    END IF;
    IF to_regclass('public.notifications') IS NOT NULL THEN
        RAISE EXCEPTION 'notifications already exists; 0016 requires a clean pre-0016 state';
    END IF;
END
$precheck$;

CREATE TABLE notifications (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id     uuid NOT NULL,
    recipient_member_id uuid NOT NULL,
    category            text NOT NULL,
    event_type          text NOT NULL,
    title               text NOT NULL,
    message             text NOT NULL,
    incident_id         uuid,
    service_id          uuid,
    dedupe_key          text NOT NULL,
    read_at             timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT notifications_recipient_fk
        FOREIGN KEY (organisation_id, recipient_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT notifications_incident_fk
        FOREIGN KEY (organisation_id, incident_id)
        REFERENCES incidents (organisation_id, id) ON DELETE SET NULL (incident_id),
    CONSTRAINT notifications_service_fk
        FOREIGN KEY (organisation_id, service_id)
        REFERENCES services (organisation_id, id) ON DELETE SET NULL (service_id),
    CONSTRAINT notifications_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT notifications_dedupe_unique
        UNIQUE (organisation_id, recipient_member_id, dedupe_key),
    CONSTRAINT notifications_category
        CHECK (category IN ('incidents', 'assignments', 'health')),
    CONSTRAINT notifications_event_type_bounds
        CHECK (char_length(btrim(event_type)) BETWEEN 1 AND 64),
    CONSTRAINT notifications_title_bounds
        CHECK (char_length(btrim(title)) BETWEEN 1 AND 200),
    CONSTRAINT notifications_message_bounds
        CHECK (char_length(btrim(message)) BETWEEN 1 AND 500),
    CONSTRAINT notifications_dedupe_bounds
        CHECK (char_length(btrim(dedupe_key)) BETWEEN 1 AND 256)
);
CREATE INDEX notifications_recipient_inbox
    ON notifications (organisation_id, recipient_member_id, read_at, created_at DESC, id DESC);
CREATE INDEX notifications_tenant_created
    ON notifications (organisation_id, created_at DESC);

CREATE TABLE notification_preferences (
    organisation_id      uuid NOT NULL,
    member_id            uuid NOT NULL,
    incidents_enabled    boolean NOT NULL DEFAULT true,
    assignments_enabled  boolean NOT NULL DEFAULT true,
    health_enabled       boolean NOT NULL DEFAULT true,
    updated_at           timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (organisation_id, member_id),
    CONSTRAINT notification_preferences_member_fk
        FOREIGN KEY (organisation_id, member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT
);

CREATE TABLE notification_outbox (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL,
    notification_id uuid NOT NULL,
    channel         text NOT NULL,
    status          text NOT NULL,
    recipient_email text,
    attempts        integer NOT NULL DEFAULT 0,
    last_error      text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT notification_outbox_notification_fk
        FOREIGN KEY (organisation_id, notification_id)
        REFERENCES notifications (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT notification_outbox_channel_unique
        UNIQUE (organisation_id, notification_id, channel),
    CONSTRAINT notification_outbox_channel
        CHECK (channel IN ('in_app', 'email')),
    CONSTRAINT notification_outbox_status
        CHECK (status IN ('pending', 'delivered', 'failed', 'skipped_not_configured')),
    CONSTRAINT notification_outbox_attempts
        CHECK (attempts >= 0 AND attempts <= 100),
    CONSTRAINT notification_outbox_email_bounds
        CHECK (recipient_email IS NULL OR char_length(recipient_email) BETWEEN 3 AND 320),
    CONSTRAINT notification_outbox_error_bounds
        CHECK (last_error IS NULL OR char_length(last_error) BETWEEN 1 AND 200)
);
CREATE INDEX notification_outbox_pending
    ON notification_outbox (organisation_id, channel, status, created_at);

ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE notifications FORCE ROW LEVEL SECURITY;
ALTER TABLE notification_preferences ENABLE ROW LEVEL SECURITY;
ALTER TABLE notification_preferences FORCE ROW LEVEL SECURITY;
ALTER TABLE notification_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE notification_outbox FORCE ROW LEVEL SECURITY;

CREATE POLICY notifications_tenant_isolation ON notifications
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY notification_preferences_tenant_isolation ON notification_preferences
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY notification_outbox_tenant_isolation ON notification_outbox
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

GRANT SELECT, INSERT, UPDATE ON notifications, notification_preferences, notification_outbox TO opspilot_app;

INSERT INTO schema_migrations (version) VALUES ('0016_notifications_reporting');

COMMIT;
