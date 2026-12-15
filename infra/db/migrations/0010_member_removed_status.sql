-- 0010_member_removed_status
--
-- P0.3 organisation and member administration: extend the membership
-- lifecycle status check with the terminal `removed` state defined by the
-- identity and access architecture (docs/architecture/
-- identity-access-architecture.md: membership states are `invited`,
-- `active`, `suspended`, `removed`; only `active` grants access).
--
-- Migrations 0001-0003 predate that lifecycle and only allow
-- `active`/`invited`/`suspended`. Member administration needs a distinct
-- terminal state so a removed member is distinguishable from a temporarily
-- suspended one, and so reactivation semantics stay explicit. Removal is a
-- status UPDATE, never a DELETE: there is no hard-delete path for
-- memberships, and audit history keeps referencing the row.
--
-- No column, grant or policy change: the tenant runtime role already holds
-- column UPDATE on `status` from 0003. This migration replaces only the
-- status CHECK constraint and is intentionally not idempotent.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0010';
    END IF;

    IF NOT EXISTS (
        SELECT 1
          FROM schema_migrations
         WHERE version = '0009_oidc_transaction_prune_skip_locked'
    ) THEN
        RAISE EXCEPTION '0009_oidc_transaction_prune_skip_locked must be applied before 0010';
    END IF;

    IF EXISTS (
        SELECT 1
          FROM schema_migrations
         WHERE version = '0010_member_removed_status'
    ) THEN
        RAISE EXCEPTION '0010_member_removed_status is already recorded';
    END IF;
END
$precheck$;

ALTER TABLE organisation_members
    DROP CONSTRAINT organisation_members_status;

ALTER TABLE organisation_members
    ADD CONSTRAINT organisation_members_status
        CHECK (status IN ('active', 'invited', 'suspended', 'removed'));

INSERT INTO schema_migrations (version)
VALUES ('0010_member_removed_status');

COMMIT;
