-- 0008_revoke_tenant_runtime_delete
--
-- Least-privilege hardening (independent database review, DB-CL-04).
--
-- Migration 0002 granted the tenant runtime role opspilot_app
-- SELECT, INSERT, UPDATE and DELETE on organisations and
-- organisation_members. Migration 0003 narrowed INSERT/UPDATE on
-- organisation_members to specific columns but left DELETE in place, and
-- created an RLS DELETE policy for organisation_members. No API route
-- deletes organisations or memberships (lifecycle is status-based), and
-- migration 0005 deliberately issued no DELETE grant for sites/assets.
-- A caller able to execute SQL as opspilot_app could therefore hard-delete
-- tenant rows by forging the app.tenant_id GUC (see SEC-001), a capability
-- the application never uses.
--
-- This migration revokes DELETE on both tables from opspilot_app. The
-- organisation_members DELETE policy from 0003 is intentionally left in
-- place: without the table privilege it admits nothing, and it remains as
-- defence in depth if a DELETE grant is ever deliberately re-issued.
--
-- This migration is intentionally not idempotent. The migration ledger records
-- it once; a re-run raises a clear error before changing anything.

BEGIN;

DO $precheck$
DECLARE
    v_missing text;
BEGIN
    SELECT string_agg(t.role_name, ', ' ORDER BY t.role_name)
      INTO v_missing
      FROM unnest(ARRAY[
          'opspilot_app',
          'opspilot_migrator'
      ]) AS t(role_name)
     WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = t.role_name);

    IF v_missing IS NOT NULL THEN
        RAISE EXCEPTION
            'Required database roles are missing: %. Run infra/db/provision/10_provision_roles.sql first.',
            v_missing;
    END IF;

    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0008';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0007_oidc_transaction_retention'
    ) THEN
        RAISE EXCEPTION '0007_oidc_transaction_retention must be applied before 0008';
    END IF;

    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0008_revoke_tenant_runtime_delete'
    ) THEN
        RAISE EXCEPTION '0008_revoke_tenant_runtime_delete is already recorded';
    END IF;

    IF to_regclass('public.organisations') IS NULL
       OR to_regclass('public.organisation_members') IS NULL THEN
        RAISE EXCEPTION 'organisations or organisation_members is missing; 0001 must be applied first';
    END IF;
END
$precheck$;

REVOKE DELETE ON organisations, organisation_members FROM opspilot_app;

INSERT INTO schema_migrations (version)
VALUES ('0008_revoke_tenant_runtime_delete');

COMMIT;
