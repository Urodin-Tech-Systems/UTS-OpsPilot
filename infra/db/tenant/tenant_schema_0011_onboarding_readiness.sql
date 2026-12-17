-- Tenant schema upgrade 0011: onboarding readiness (MVP 3.5).
-- Mirrors 0023_onboarding_readiness. Ledger-guarded by tenant_provisioning.py.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION 'tenant_schema_0001 must be applied before 0011';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations WHERE version = 'tenant_schema_0010'
    ) THEN
        RAISE EXCEPTION 'tenant_schema_0010 must be applied before 0011';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations WHERE version = 'tenant_schema_0011'
    ) THEN
        RAISE EXCEPTION 'tenant_schema_0011 is already recorded';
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

GRANT SELECT, INSERT, UPDATE ON organisation_onboarding TO __TENANT_ROLE__;

INSERT INTO schema_migrations (version) VALUES ('tenant_schema_0011');

COMMIT;
