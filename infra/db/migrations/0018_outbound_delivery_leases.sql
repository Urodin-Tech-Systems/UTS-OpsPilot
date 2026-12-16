-- 0018_outbound_delivery_leases
--
-- MVP 3.1: background worker foundation. Adds atomic lease-claim columns
-- to outbound_deliveries so independent workers can claim due deliveries
-- with SELECT ... FOR UPDATE SKIP LOCKED, and a crashed worker's rows
-- become reclaimable once lease_expires_at passes. claim_token is a
-- per-claim fencing token: only the current holder can finish/release.
-- Shared-mode tenant discovery for the worker uses the narrow
-- SECURITY DEFINER active_organisation_ids() function (ids only),
-- mirroring monitoring_source_lookup().
-- Intentionally not idempotent (house convention); ledger records once.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0018';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0017_integrations_automation'
    ) THEN
        RAISE EXCEPTION '0017_integrations_automation must be applied before 0018';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0018_outbound_delivery_leases'
    ) THEN
        RAISE EXCEPTION '0018_outbound_delivery_leases is already recorded';
    END IF;
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema = 'public' AND table_name = 'outbound_deliveries'
           AND column_name = 'claim_token'
    ) THEN
        RAISE EXCEPTION 'outbound_deliveries.claim_token already exists; 0018 needs a clean pre-state';
    END IF;
END
$precheck$;

ALTER TABLE outbound_deliveries
    ADD COLUMN claimed_by      text,
    ADD COLUMN claim_token     uuid,
    ADD COLUMN lease_expires_at timestamptz;

ALTER TABLE outbound_deliveries DROP CONSTRAINT outbound_deliveries_status;
ALTER TABLE outbound_deliveries ADD CONSTRAINT outbound_deliveries_status
    CHECK (status IN ('pending', 'processing', 'delivered', 'failed', 'dead'));

ALTER TABLE outbound_deliveries ADD CONSTRAINT outbound_deliveries_claim_shape CHECK (
    (status = 'processing' AND claimed_by IS NOT NULL AND claim_token IS NOT NULL
        AND lease_expires_at IS NOT NULL)
    OR (status <> 'processing' AND claimed_by IS NULL AND claim_token IS NULL
        AND lease_expires_at IS NULL)
);
ALTER TABLE outbound_deliveries ADD CONSTRAINT outbound_deliveries_claimed_by_bounds
    CHECK (claimed_by IS NULL OR char_length(claimed_by) BETWEEN 1 AND 128);

CREATE INDEX outbound_deliveries_claimable
    ON outbound_deliveries (organisation_id, next_attempt_at, lease_expires_at)
    WHERE status IN ('pending', 'processing', 'failed');

-- Shared-mode worker tenant discovery: ids of active organisations only.
-- The migrator traversal policy mirrors 0014/0017 lookup functions; the
-- runtime role can execute the function but cannot read organisations
-- directly without tenant context.
CREATE POLICY organisations_lookup_owner_select ON organisations
    FOR SELECT TO opspilot_migrator USING (true);
GRANT SELECT ON organisations TO opspilot_migrator;

CREATE FUNCTION active_organisation_ids()
RETURNS TABLE (organisation_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public
AS $$
    SELECT id FROM organisations WHERE status = 'active'
$$;
ALTER FUNCTION active_organisation_ids() OWNER TO opspilot_migrator;
REVOKE ALL ON FUNCTION active_organisation_ids() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION active_organisation_ids() TO opspilot_app;

INSERT INTO schema_migrations (version) VALUES ('0018_outbound_delivery_leases');

COMMIT;
