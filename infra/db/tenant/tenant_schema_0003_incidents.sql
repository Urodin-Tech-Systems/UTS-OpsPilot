-- Tenant schema upgrade 0003: Incident Management (MVP 2B).
--
-- Applied by tenant_provisioning.py to each per-tenant database when
-- ledger version 'tenant_schema_0003' is absent (fresh tenants:
-- immediately after tenant_schema_0002; existing tenants: on next
-- provisioning run). Retries are safe: the ledger check in the
-- provisioning tool prevents re-runs. Mirrors the tenant tables in
-- infra/db/migrations/0015_incident_management.sql.

BEGIN;

CREATE SEQUENCE incidents_reference_seq START WITH 1;

-- Referenced by composite FKs below (tenant 0002 did not declare this pair).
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

GRANT SELECT, INSERT, UPDATE ON incidents, incident_activity TO __TENANT_ROLE__;
GRANT SELECT, INSERT ON incident_events TO __TENANT_ROLE__;
GRANT USAGE, SELECT ON SEQUENCE incidents_reference_seq TO __TENANT_ROLE__;

INSERT INTO schema_migrations (version) VALUES ('tenant_schema_0003');

COMMIT;
