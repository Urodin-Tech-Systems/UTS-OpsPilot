
-- 0020_scheduled_reports_worker_jobs
--
-- MVP 3.2: Scheduled report generation and unified worker job queue.
--
-- Scheduled reports: cron-like schedules per tenant, timezone-aware,
-- idempotent execution tracking, generation history.
-- Worker job queue: generic job types (send_email, generate_report) using
-- the same claim/lease/fencing as outbound_deliveries.
-- Intentionally not idempotent; ledger records once.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0020';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations WHERE version = '0019_email_providers_templates'
    ) THEN
        RAISE EXCEPTION '0019_email_providers_templates must be applied before 0020';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations WHERE version = '0020_scheduled_reports_worker_jobs'
    ) THEN
        RAISE EXCEPTION '0020_scheduled_reports_worker_jobs is already recorded';
    END IF;
END
$precheck$;

-- Worker job types
CREATE TYPE worker_job_type AS ENUM ('send_email', 'generate_report');

-- Generic worker job queue using same claim/lease pattern as outbound_deliveries
CREATE TABLE worker_jobs (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id       uuid NOT NULL,
    job_type              worker_job_type NOT NULL,
    payload               jsonb NOT NULL,
    status                text NOT NULL DEFAULT 'pending',
    attempts              integer NOT NULL DEFAULT 0,
    max_attempts          integer NOT NULL DEFAULT 5,
    next_attempt_at       timestamptz NOT NULL DEFAULT now(),
    last_error            text,
    claimed_by            text,
    claim_token           uuid,
    lease_expires_at      timestamptz,
    completed_at          timestamptz,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT worker_jobs_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT worker_jobs_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT worker_jobs_status CHECK (status IN ('pending', 'processing', 'completed', 'failed', 'dead')),
    CONSTRAINT worker_jobs_attempts_bounds CHECK (attempts >= 0 AND attempts <= 100),
    CONSTRAINT worker_jobs_max_attempts_bounds CHECK (max_attempts >= 1 AND max_attempts <= 100),
    CONSTRAINT worker_jobs_claim_shape CHECK (
        (status = 'processing' AND claimed_by IS NOT NULL AND claim_token IS NOT NULL AND lease_expires_at IS NOT NULL)
        OR (status <> 'processing' AND claimed_by IS NULL AND claim_token IS NULL AND lease_expires_at IS NULL)
    ),
    CONSTRAINT worker_jobs_claimed_by_bounds CHECK (claimed_by IS NULL OR char_length(claimed_by) BETWEEN 1 AND 128),
    CONSTRAINT worker_jobs_error_bounds CHECK (last_error IS NULL OR char_length(last_error) BETWEEN 1 AND 500)
);
CREATE INDEX worker_jobs_claimable ON worker_jobs (organisation_id, next_attempt_at, lease_expires_at) WHERE status IN ('pending', 'processing', 'failed');

-- Scheduled report configurations
CREATE TABLE scheduled_reports (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id       uuid NOT NULL,
    name                  text NOT NULL,
    description           text,
    report_type           text NOT NULL,
    report_config         jsonb NOT NULL DEFAULT '{}',
    schedule_cron         text NOT NULL,
    schedule_timezone     text NOT NULL DEFAULT 'UTC',
    email_recipients      jsonb NOT NULL DEFAULT '[]',
    email_template_category email_message_category,
    enabled               boolean NOT NULL DEFAULT true,
    last_run_at           timestamptz,
    last_run_status       text,
    last_run_error        text,
    next_run_at           timestamptz,
    created_by_member_id  uuid NOT NULL,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT scheduled_reports_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT scheduled_reports_creator_fk
        FOREIGN KEY (organisation_id, created_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT scheduled_reports_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT scheduled_reports_name_bounds CHECK (char_length(btrim(name)) BETWEEN 1 AND 120),
    CONSTRAINT scheduled_reports_report_type CHECK (report_type IN ('incident_summary', 'service_health', 'operational_summary')),
    CONSTRAINT scheduled_reports_schedule_timezone CHECK (schedule_timezone ~ '^[A-Za-z_+/]+/[A-Za-z_+/]+$'),
    CONSTRAINT scheduled_reports_last_run_status CHECK (last_run_status IS NULL OR last_run_status IN ('success', 'failed', 'partial')),
    CONSTRAINT scheduled_reports_last_run_error_bounds CHECK (last_run_error IS NULL OR char_length(last_run_error) BETWEEN 1 AND 500)
);
CREATE INDEX scheduled_reports_org_enabled ON scheduled_reports (organisation_id, enabled) WHERE enabled;
CREATE INDEX scheduled_reports_next_run ON scheduled_reports (next_run_at) WHERE enabled;

-- Scheduled report execution history
CREATE TABLE scheduled_report_executions (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id       uuid NOT NULL,
    scheduled_report_id   uuid NOT NULL,
    scheduled_at          timestamptz NOT NULL,
    started_at            timestamptz NOT NULL DEFAULT now(),
    completed_at          timestamptz,
    status                text NOT NULL DEFAULT 'running',
    output_path           text,
    row_count             integer,
    error                 text,
    worker_job_id         uuid,
    CONSTRAINT scheduled_report_executions_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT scheduled_report_executions_report_fk
        FOREIGN KEY (organisation_id, scheduled_report_id)
        REFERENCES scheduled_reports (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT scheduled_report_executions_job_fk
        FOREIGN KEY (organisation_id, worker_job_id)
        REFERENCES worker_jobs (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT scheduled_report_executions_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT scheduled_report_executions_status CHECK (status IN ('running', 'success', 'failed', 'partial')),
    CONSTRAINT scheduled_report_executions_error_bounds CHECK (error IS NULL OR char_length(error) BETWEEN 1 AND 500),
    CONSTRAINT scheduled_report_executions_output_bounds CHECK (output_path IS NULL OR char_length(output_path) BETWEEN 1 AND 500)
);
CREATE INDEX scheduled_report_executions_report_time ON scheduled_report_executions (scheduled_report_id, scheduled_at DESC);

-- Platform email configuration (control plane)
-- Stored in control database, not per-tenant
-- This migration only creates the table in control schema
-- Actual control plane table would be in a separate control migration

GRANT SELECT, INSERT, UPDATE ON worker_jobs, scheduled_reports, scheduled_report_executions TO opspilot_app;

INSERT INTO schema_migrations (version) VALUES ('0020_scheduled_reports_worker_jobs');

COMMIT;

