-- 0022_operations_email_admin
--
-- MVP 3.4: email administration and operational visibility.
--
-- Adds provider routing priority, worker heartbeats, idempotent worker jobs,
-- richer scheduled-report execution tracking, fixes the timezone constraint
-- to accept UTC, and closes the shared-mode RLS gap on MVP 3.2/3.3 tables.
-- Intentionally not idempotent (house convention); ledger records once.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0022';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0021_email_delivery_pipeline'
    ) THEN
        RAISE EXCEPTION '0021_email_delivery_pipeline must be applied before 0022';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0022_operations_email_admin'
    ) THEN
        RAISE EXCEPTION '0022_operations_email_admin is already recorded';
    END IF;
END
$precheck$;

ALTER TABLE email_providers
    ADD COLUMN priority integer NOT NULL DEFAULT 100;
ALTER TABLE email_providers
    ADD CONSTRAINT email_providers_priority_bounds CHECK (priority BETWEEN 0 AND 1000);
CREATE INDEX email_providers_org_priority
    ON email_providers (organisation_id, priority, created_at, id);

ALTER TABLE worker_jobs
    ADD COLUMN dedupe_key text;
ALTER TABLE worker_jobs
    ADD CONSTRAINT worker_jobs_dedupe_bounds
    CHECK (dedupe_key IS NULL OR char_length(dedupe_key) BETWEEN 1 AND 256);
CREATE UNIQUE INDEX worker_jobs_org_dedupe_unique
    ON worker_jobs (organisation_id, dedupe_key)
    WHERE dedupe_key IS NOT NULL;
CREATE INDEX worker_jobs_org_type_status
    ON worker_jobs (organisation_id, job_type, status);

ALTER TABLE scheduled_reports
    DROP CONSTRAINT scheduled_reports_schedule_timezone;
ALTER TABLE scheduled_reports
    ADD CONSTRAINT scheduled_reports_schedule_timezone
    CHECK (schedule_timezone ~ '^[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+)*$');

ALTER TABLE scheduled_report_executions
    ADD COLUMN retry_count integer NOT NULL DEFAULT 0,
    ADD COLUMN result_summary jsonb NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN email_count integer NOT NULL DEFAULT 0;
ALTER TABLE scheduled_report_executions
    DROP CONSTRAINT scheduled_report_executions_status;
ALTER TABLE scheduled_report_executions
    ADD CONSTRAINT scheduled_report_executions_status
    CHECK (status IN ('queued', 'running', 'success', 'failed', 'partial'));
ALTER TABLE scheduled_report_executions
    ADD CONSTRAINT scheduled_report_executions_retry_bounds
    CHECK (retry_count BETWEEN 0 AND 100);
ALTER TABLE scheduled_report_executions
    ADD CONSTRAINT scheduled_report_executions_email_count_bounds
    CHECK (email_count BETWEEN 0 AND 1000);
CREATE UNIQUE INDEX scheduled_report_executions_report_occurrence_unique
    ON scheduled_report_executions (organisation_id, scheduled_report_id, scheduled_at);
CREATE INDEX scheduled_report_executions_org_started
    ON scheduled_report_executions (organisation_id, started_at DESC);

CREATE TABLE worker_heartbeats (
    organisation_id    uuid NOT NULL,
    worker_id          text NOT NULL,
    status             text NOT NULL DEFAULT 'idle',
    started_at         timestamptz,
    last_poll_at       timestamptz NOT NULL DEFAULT now(),
    last_success_at    timestamptz,
    polls              integer NOT NULL DEFAULT 0,
    claimed            integer NOT NULL DEFAULT 0,
    delivered          integer NOT NULL DEFAULT 0,
    failed             integer NOT NULL DEFAULT 0,
    dead               integer NOT NULL DEFAULT 0,
    lost_lease         integer NOT NULL DEFAULT 0,
    released           integer NOT NULL DEFAULT 0,
    tenant_failures    integer NOT NULL DEFAULT 0,
    discovery_failures integer NOT NULL DEFAULT 0,
    last_error_type    text,
    updated_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (organisation_id, worker_id),
    CONSTRAINT worker_heartbeats_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT worker_heartbeats_worker_bounds
        CHECK (char_length(worker_id) BETWEEN 1 AND 128),
    CONSTRAINT worker_heartbeats_status
        CHECK (status IN ('running', 'idle', 'stopped', 'error')),
    CONSTRAINT worker_heartbeats_counts CHECK (
        polls >= 0 AND claimed >= 0 AND delivered >= 0 AND failed >= 0
        AND dead >= 0 AND lost_lease >= 0 AND released >= 0
        AND tenant_failures >= 0 AND discovery_failures >= 0
    ),
    CONSTRAINT worker_heartbeats_error_bounds
        CHECK (last_error_type IS NULL OR char_length(last_error_type) BETWEEN 1 AND 100)
);
CREATE INDEX worker_heartbeats_org_poll
    ON worker_heartbeats (organisation_id, last_poll_at DESC);

ALTER TABLE email_providers ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_providers FORCE ROW LEVEL SECURITY;
ALTER TABLE email_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_templates FORCE ROW LEVEL SECURITY;
ALTER TABLE email_routing_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_routing_policies FORCE ROW LEVEL SECURITY;
ALTER TABLE email_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_outbox FORCE ROW LEVEL SECURITY;
ALTER TABLE email_delivery_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_delivery_attempts FORCE ROW LEVEL SECURITY;
ALTER TABLE email_branding ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_branding FORCE ROW LEVEL SECURITY;
ALTER TABLE worker_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE worker_jobs FORCE ROW LEVEL SECURITY;
ALTER TABLE scheduled_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE scheduled_reports FORCE ROW LEVEL SECURITY;
ALTER TABLE scheduled_report_executions ENABLE ROW LEVEL SECURITY;
ALTER TABLE scheduled_report_executions FORCE ROW LEVEL SECURITY;
ALTER TABLE worker_heartbeats ENABLE ROW LEVEL SECURITY;
ALTER TABLE worker_heartbeats FORCE ROW LEVEL SECURITY;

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
CREATE POLICY email_delivery_attempts_tenant_isolation ON email_delivery_attempts
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY email_branding_tenant_isolation ON email_branding
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY worker_jobs_tenant_isolation ON worker_jobs
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY scheduled_reports_tenant_isolation ON scheduled_reports
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY scheduled_report_executions_tenant_isolation ON scheduled_report_executions
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY worker_heartbeats_tenant_isolation ON worker_heartbeats
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON worker_heartbeats TO opspilot_app;

INSERT INTO schema_migrations (version) VALUES ('0022_operations_email_admin');

COMMIT;
