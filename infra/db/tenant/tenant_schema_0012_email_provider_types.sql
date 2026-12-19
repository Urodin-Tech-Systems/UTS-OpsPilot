-- Tenant schema upgrade 0012: Brevo and Resend provider enum values.
-- Ledger-guarded by tenant_provisioning.py. The role token is intentionally
-- unused by this enum-only migration, but retained for the provisioner template contract: __TENANT_ROLE__

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION 'tenant_schema_0001 must be applied before 0012';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations WHERE version = 'tenant_schema_0011'
    ) THEN
        RAISE EXCEPTION 'tenant_schema_0011 must be applied before 0012';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations WHERE version = 'tenant_schema_0012'
    ) THEN
        RAISE EXCEPTION 'tenant_schema_0012 is already recorded';
    END IF;
END
$precheck$;

ALTER TYPE email_provider_type ADD VALUE IF NOT EXISTS 'brevo';
ALTER TYPE email_provider_type ADD VALUE IF NOT EXISTS 'resend';

INSERT INTO schema_migrations (version) VALUES ('tenant_schema_0012');

COMMIT;
