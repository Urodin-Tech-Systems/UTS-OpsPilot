-- 0023_onboarding_readiness
--
-- MVP 3.5: customer onboarding and operational readiness.
--
-- Persists the workspace onboarding completion acknowledgement. Readiness
-- itself is computed from the tenant's current organisation, team, service,
-- monitoring, email, integration, and scheduled-report configuration.
-- Intentionally not idempotent (house convention); ledger records once.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0023';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0022_operations_email_admin'
    ) THEN
        RAISE EXCEPTION '0022_operations_email_admin must be applied before 0023';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0023_onboarding_readiness'
    ) THEN
        RAISE EXCEPTION '0023_onboarding_readiness is already recorded';
    END IF;
END
$precheck$;

CREATE TABLE organisation_onboarding (
    organisation_id        uuid PRIMARY KEY,
    completed_at           timestamptz,
    completed_by_member_id uuid,
    created_at             timestamptz NOT NULL DEFAULT now(),
    updated_at             timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT organisation_onboarding_org_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT organisation_onboarding_member_fk
        FOREIGN KEY (organisation_id, completed_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT organisation_onboarding_completion_shape CHECK (
        (completed_at IS NULL AND completed_by_member_id IS NULL)
        OR (completed_at IS NOT NULL AND completed_by_member_id IS NOT NULL)
    )
);

ALTER TABLE organisation_onboarding ENABLE ROW LEVEL SECURITY;
ALTER TABLE organisation_onboarding FORCE ROW LEVEL SECURITY;

CREATE POLICY organisation_onboarding_tenant_isolation ON organisation_onboarding
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

GRANT SELECT, INSERT, UPDATE ON organisation_onboarding TO opspilot_app;

INSERT INTO schema_migrations (version) VALUES ('0023_onboarding_readiness');

COMMIT;
