-- 0015_incident_management
--
-- MVP 2B: Incident Management.
--
-- Tenant operational tables (incidents, incident_events,
-- incident_activity) follow the established pattern: organisation_id
-- plus composite foreign keys so an incident cannot reference another
-- tenant's service, site, asset, member or monitoring event, forced
-- RLS as defence in depth, and no DELETE grant for the runtime role
-- (lifecycle is status-driven, never hard deletion).
--
-- Lifecycle: open -> acknowledged -> investigating -> resolved ->
-- closed; a resolved incident may be reopened (-> investigating).
-- Monitoring integration: warning/critical events create or associate
-- with the single active incident for their service; ok events are
-- associated as recovery signals but never auto-resolve an incident.
--
-- SEC-001 note: in per-tenant mode the primary boundary is the
-- separate tenant database/LOGIN role; these tables are mirrored into
-- infra/db/tenant/tenant_schema_0003_incidents.sql.
--
-- Intentionally not idempotent (house convention); the ledger records once.

BEGIN;

DO $precheck$
BEGIN
    IF to_regclass('public.schema_migrations') IS NULL THEN
        RAISE EXCEPTION '0001_organisation_members must be applied before 0015';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0014_service_monitoring'
    ) THEN
        RAISE EXCEPTION '0014_service_monitoring must be applied before 0015';
    END IF;
    IF EXISTS (
        SELECT 1 FROM schema_migrations
         WHERE version = '0015_incident_management'
    ) THEN
        RAISE EXCEPTION '0015_incident_management is already recorded';
    END IF;
    IF to_regclass('public.incidents') IS NOT NULL THEN
        RAISE EXCEPTION 'incidents already exists; 0015 requires a clean pre-0015 state';
    END IF;
END
$precheck$;

-- Unqualified sequence so reference numbers are tenant-database local:
-- in per-tenant mode each database has its own sequence, which is
-- exactly the (organisation, reference) uniqueness scope.
CREATE SEQUENCE incidents_reference_seq START WITH 1;

-- Referenced by composite FKs below (0014 did not declare this pair).
ALTER TABLE monitoring_events
    ADD CONSTRAINT monitoring_events_tenant_id_unique UNIQUE (organisation_id, id);

CREATE TABLE incidents (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL,
    reference       text NOT NULL,
    title           text NOT NULL,
    description     text,
    severity        text NOT NULL,
    status          text NOT NULL DEFAULT 'open',
    service_id      uuid NOT NULL,
    site_id         uuid,
    asset_id        uuid,
    source          text NOT NULL,
    triggering_event_id uuid,
    creator_member_id uuid,
    assignee_member_id uuid,
    acknowledged_at timestamptz,
    acknowledged_by_member_id uuid,
    resolved_at     timestamptz,
    resolved_by_member_id uuid,
    resolution_summary text,
    closed_at       timestamptz,
    closed_by_member_id uuid,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT incidents_organisation_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT incidents_service_fk
        FOREIGN KEY (organisation_id, service_id)
        REFERENCES services (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT incidents_site_fk
        FOREIGN KEY (organisation_id, site_id)
        REFERENCES sites (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT incidents_asset_fk
        FOREIGN KEY (organisation_id, asset_id)
        REFERENCES assets (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT incidents_trigger_event_fk
        FOREIGN KEY (organisation_id, triggering_event_id)
        REFERENCES monitoring_events (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT incidents_creator_fk
        FOREIGN KEY (organisation_id, creator_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT incidents_assignee_fk
        FOREIGN KEY (organisation_id, assignee_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT incidents_ack_by_fk
        FOREIGN KEY (organisation_id, acknowledged_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT incidents_resolver_fk
        FOREIGN KEY (organisation_id, resolved_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT incidents_closer_fk
        FOREIGN KEY (organisation_id, closed_by_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT incidents_tenant_id_unique UNIQUE (organisation_id, id),
    CONSTRAINT incidents_org_reference_unique UNIQUE (organisation_id, reference),
    CONSTRAINT incidents_reference_shape
        CHECK (reference ~ '^INC-[0-9]{6,}$'),
    CONSTRAINT incidents_title_bounds CHECK (char_length(btrim(title)) BETWEEN 1 AND 200),
    CONSTRAINT incidents_description_bounds
        CHECK (description IS NULL OR char_length(description) BETWEEN 0 AND 2000),
    CONSTRAINT incidents_severity
        CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    CONSTRAINT incidents_status
        CHECK (status IN ('open', 'acknowledged', 'investigating', 'resolved', 'closed')),
    CONSTRAINT incidents_source
        CHECK (source IN ('manual', 'monitoring')),
    CONSTRAINT incidents_ack_consistent CHECK (
        (status = 'open' AND acknowledged_at IS NULL)
        OR (status <> 'open' AND acknowledged_at IS NOT NULL)
    ),
    CONSTRAINT incidents_resolved_consistent CHECK (
        (status IN ('resolved', 'closed')
            AND resolved_at IS NOT NULL
            AND resolution_summary IS NOT NULL
            AND char_length(btrim(resolution_summary)) BETWEEN 1 AND 2000)
        OR (status NOT IN ('resolved', 'closed')
            AND resolved_at IS NULL
            AND resolution_summary IS NULL)
    ),
    CONSTRAINT incidents_closed_consistent CHECK (
        (status = 'closed' AND closed_at IS NOT NULL)
        OR (status <> 'closed' AND closed_at IS NULL)
    )
);
CREATE INDEX incidents_tenant_status_severity
    ON incidents (organisation_id, status, severity);
CREATE INDEX incidents_service_status
    ON incidents (organisation_id, service_id, status);
CREATE INDEX incidents_assignee_status
    ON incidents (organisation_id, assignee_member_id, status);

CREATE TABLE incident_events (
    organisation_id uuid NOT NULL,
    incident_id     uuid NOT NULL,
    event_id        uuid NOT NULL,
    associated_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (incident_id, event_id),
    CONSTRAINT incident_events_incident_fk
        FOREIGN KEY (organisation_id, incident_id)
        REFERENCES incidents (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT incident_events_event_fk
        FOREIGN KEY (organisation_id, event_id)
        REFERENCES monitoring_events (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT incident_events_event_unique UNIQUE (event_id)
);
CREATE INDEX incident_events_incident_idx
    ON incident_events (organisation_id, incident_id, associated_at);

CREATE TABLE incident_activity (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id uuid NOT NULL,
    incident_id     uuid NOT NULL,
    actor_member_id uuid,
    action          text NOT NULL,
    note            text,
    from_status     text,
    to_status       text,
    from_severity   text,
    to_severity     text,
    related_event_id uuid,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT incident_activity_incident_fk
        FOREIGN KEY (organisation_id, incident_id)
        REFERENCES incidents (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT incident_activity_actor_fk
        FOREIGN KEY (organisation_id, actor_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT incident_activity_event_fk
        FOREIGN KEY (organisation_id, related_event_id)
        REFERENCES monitoring_events (organisation_id, id) ON DELETE SET NULL,
    CONSTRAINT incident_activity_action_bounds
        CHECK (char_length(btrim(action)) BETWEEN 1 AND 64),
    CONSTRAINT incident_activity_note_bounds
        CHECK (note IS NULL OR char_length(note) BETWEEN 0 AND 2000),
    CONSTRAINT incident_activity_from_status
        CHECK (from_status IS NULL OR from_status IN ('open', 'acknowledged', 'investigating', 'resolved', 'closed')),
    CONSTRAINT incident_activity_to_status
        CHECK (to_status IS NULL OR to_status IN ('open', 'acknowledged', 'investigating', 'resolved', 'closed')),
    CONSTRAINT incident_activity_from_severity
        CHECK (from_severity IS NULL OR from_severity IN ('low', 'medium', 'high', 'critical')),
    CONSTRAINT incident_activity_to_severity
        CHECK (to_severity IS NULL OR to_severity IN ('low', 'medium', 'high', 'critical'))
);
CREATE INDEX incident_activity_incident_timeline
    ON incident_activity (organisation_id, incident_id, created_at, id);

ALTER TABLE incidents ENABLE ROW LEVEL SECURITY;
ALTER TABLE incidents FORCE ROW LEVEL SECURITY;
ALTER TABLE incident_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE incident_events FORCE ROW LEVEL SECURITY;
ALTER TABLE incident_activity ENABLE ROW LEVEL SECURITY;
ALTER TABLE incident_activity FORCE ROW LEVEL SECURITY;

CREATE POLICY incidents_tenant_isolation ON incidents
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY incident_events_tenant_isolation ON incident_events
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY incident_activity_tenant_isolation ON incident_activity
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

GRANT SELECT, INSERT, UPDATE ON incidents, incident_activity TO opspilot_app;
GRANT SELECT, INSERT ON incident_events TO opspilot_app;
GRANT USAGE, SELECT ON SEQUENCE incidents_reference_seq TO opspilot_app;

INSERT INTO schema_migrations (version) VALUES ('0015_incident_management');

COMMIT;
