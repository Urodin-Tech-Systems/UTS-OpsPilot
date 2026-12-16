-- Tenant schema upgrade 0006: outbound delivery leases (MVP 3.1).
-- Mirrors the outbound_deliveries changes from 0018_outbound_delivery_leases.
-- The shared-mode active_organisation_ids() discovery function is NOT
-- created here: per-tenant mode discovers tenants via control.tenants.
-- Ledger-guarded by tenant_provisioning.py (tenant_schema_0006).

BEGIN;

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

GRANT SELECT, INSERT, UPDATE, DELETE ON outbound_deliveries TO __TENANT_ROLE__;
INSERT INTO schema_migrations (version) VALUES ('tenant_schema_0006');

COMMIT;
