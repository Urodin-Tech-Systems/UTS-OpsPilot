-- 0011_asset_transfers
--
-- P0.4 asset accountability and transfers: an asset gains an accountable
-- custodian (a member of the same organisation), and custody/site changes
-- are recorded as transfers with an explicit initiate -> complete (or
-- cancel) lifecycle instead of silent edits.
--
-- Boundary:
--   * custodian_member_id is a composite FK to organisation_members, so a
--     custodian can never belong to another tenant.
--   * asset_transfers snapshots the from/to custodian and site, who
--     initiated, who completed (or cancelled), and when. Completion is only
--     valid while the asset still matches the snapshot; the API locks the
--     asset and transfer rows and re-validates destinations in one
--     transaction, so a transfer is never half-applied.
--   * At most one pending transfer per asset (partial unique index).
--   * Tenant runtime role gets SELECT/INSERT/UPDATE only, under forced RLS
--     keyed on the transaction-local app.tenant_id, like sites/assets.
--
-- Not idempotent, by the established migration convention.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.assets') IS NULL THEN
        RAISE EXCEPTION '0005_inventory_core must be applied before 0011';
    END IF;

    IF NOT EXISTS (
        SELECT 1
          FROM schema_migrations
         WHERE version = '0010_member_removed_status'
    ) THEN
        RAISE EXCEPTION '0010_member_removed_status must be applied before 0011';
    END IF;

    IF EXISTS (
        SELECT 1
          FROM schema_migrations
         WHERE version = '0011_asset_transfers'
    ) THEN
        RAISE EXCEPTION '0011_asset_transfers is already recorded';
    END IF;
END
$precheck$;

ALTER TABLE assets
    ADD COLUMN custodian_member_id uuid;

ALTER TABLE assets
    ADD CONSTRAINT assets_organisation_custodian_fk
        FOREIGN KEY (organisation_id, custodian_member_id)
        REFERENCES organisation_members (organisation_id, id)
        ON DELETE RESTRICT;

CREATE TABLE asset_transfers (
    id                          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id             uuid NOT NULL,
    asset_id                    uuid NOT NULL,
    from_custodian_member_id    uuid,
    to_custodian_member_id      uuid,
    from_site_id                uuid,
    to_site_id                  uuid,
    status                      text NOT NULL DEFAULT 'pending',
    notes                       text,
    initiated_by_member_id      uuid NOT NULL,
    completed_by_member_id      uuid,
    cancelled_by_member_id      uuid,
    created_at                  timestamptz NOT NULL DEFAULT now(),
    completed_at                timestamptz,
    cancelled_at                timestamptz,
    CONSTRAINT asset_transfers_organisation_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_organisation_asset_fk
        FOREIGN KEY (organisation_id, asset_id)
        REFERENCES assets (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_from_custodian_fk
        FOREIGN KEY (organisation_id, from_custodian_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_to_custodian_fk
        FOREIGN KEY (organisation_id, to_custodian_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_from_site_fk
        FOREIGN KEY (organisation_id, from_site_id)
        REFERENCES sites (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_to_site_fk
        FOREIGN KEY (organisation_id, to_site_id)
        REFERENCES sites (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_initiator_fk
        FOREIGN KEY (organisation_id, initiated_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_completer_fk
        FOREIGN KEY (organisation_id, completed_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_canceller_fk
        FOREIGN KEY (organisation_id, cancelled_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT asset_transfers_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT asset_transfers_status CHECK (status IN ('pending', 'completed', 'cancelled')),
    CONSTRAINT asset_transfers_notes_bounds CHECK (
        notes IS NULL OR char_length(btrim(notes)) BETWEEN 1 AND 500
    ),
    CONSTRAINT asset_transfers_change_required CHECK (
        from_custodian_member_id IS DISTINCT FROM to_custodian_member_id
        OR from_site_id IS DISTINCT FROM to_site_id
    ),
    CONSTRAINT asset_transfers_lifecycle_consistent CHECK (
        (status = 'pending' AND completed_by_member_id IS NULL AND completed_at IS NULL
            AND cancelled_by_member_id IS NULL AND cancelled_at IS NULL)
        OR (status = 'completed' AND completed_by_member_id IS NOT NULL AND completed_at IS NOT NULL
            AND cancelled_by_member_id IS NULL AND cancelled_at IS NULL)
        OR (status = 'cancelled' AND completed_by_member_id IS NULL AND completed_at IS NULL
            AND cancelled_by_member_id IS NOT NULL AND cancelled_at IS NOT NULL)
    )
);

-- One in-flight transfer per asset; completed/cancelled history is unlimited.
CREATE UNIQUE INDEX asset_transfers_one_pending_per_asset
    ON asset_transfers (organisation_id, asset_id)
    WHERE status = 'pending';

CREATE INDEX asset_transfers_tenant_asset_created
    ON asset_transfers (organisation_id, asset_id, created_at DESC, id);

ALTER TABLE asset_transfers ENABLE ROW LEVEL SECURITY;
ALTER TABLE asset_transfers FORCE ROW LEVEL SECURITY;

CREATE POLICY asset_transfers_tenant_isolation ON asset_transfers
    USING (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    )
    WITH CHECK (
        organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    );

GRANT SELECT, INSERT, UPDATE ON asset_transfers TO opspilot_app;

INSERT INTO schema_migrations (version)
VALUES ('0011_asset_transfers');

COMMIT;
