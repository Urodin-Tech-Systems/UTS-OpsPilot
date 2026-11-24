BEGIN;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version       text PRIMARY KEY,
    applied_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE organisations (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug           text NOT NULL UNIQUE,
    name           text NOT NULL,
    status         text NOT NULL DEFAULT 'active',
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT organisations_slug_format CHECK (slug ~ '^[a-z0-9]+([a-z0-9-]*[a-z0-9])?$'),
    CONSTRAINT organisations_slug_length CHECK (char_length(slug) BETWEEN 2 AND 63),
    CONSTRAINT organisations_name_nonblank CHECK (length(btrim(name)) > 0),
    CONSTRAINT organisations_status CHECK (status IN ('active', 'suspended'))
);

CREATE TABLE organisation_members (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id       uuid NOT NULL,
    identity_subject      text NOT NULL,
    email                 text NOT NULL,
    display_name          text,
    role                  text NOT NULL DEFAULT 'member',
    status                text NOT NULL DEFAULT 'active',
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT organisation_members_tenant_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT organisation_members_identity_unique
        UNIQUE (organisation_id, identity_subject),
    CONSTRAINT organisation_members_email_unique
        UNIQUE (organisation_id, email),
    CONSTRAINT organisation_members_tenant_id_unique
        UNIQUE (organisation_id, id),
    CONSTRAINT organisation_members_identity_nonblank
        CHECK (length(btrim(identity_subject)) > 0),
    CONSTRAINT organisation_members_email_nonblank
        CHECK (length(btrim(email)) > 0),
    CONSTRAINT organisation_members_role
        CHECK (role IN ('owner', 'admin', 'member', 'viewer')),
    CONSTRAINT organisation_members_status
        CHECK (status IN ('active', 'invited', 'suspended'))
);

CREATE INDEX organisation_members_active_by_tenant
    ON organisation_members (organisation_id, created_at DESC)
    WHERE status = 'active';

CREATE TABLE audit_events (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organisation_id     uuid NOT NULL,
    actor_member_id     uuid,
    action              text NOT NULL,
    entity_type         text NOT NULL,
    entity_id           uuid,
    request_id          text,
    details             jsonb NOT NULL DEFAULT '{}'::jsonb,
    occurred_at         timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT audit_events_organisation_fk
        FOREIGN KEY (organisation_id) REFERENCES organisations (id) ON DELETE RESTRICT,
    CONSTRAINT audit_events_actor_tenant_fk
        FOREIGN KEY (organisation_id, actor_member_id)
        REFERENCES organisation_members (organisation_id, id) ON DELETE RESTRICT,
    CONSTRAINT audit_events_action_nonblank CHECK (length(btrim(action)) > 0),
    CONSTRAINT audit_events_entity_type_nonblank CHECK (length(btrim(entity_type)) > 0),
    CONSTRAINT audit_events_details_object CHECK (jsonb_typeof(details) = 'object')
);

CREATE INDEX audit_events_by_tenant_time
    ON audit_events (organisation_id, occurred_at DESC, id DESC);
CREATE INDEX audit_events_by_tenant_entity
    ON audit_events (organisation_id, entity_type, entity_id, occurred_at DESC)
    WHERE entity_id IS NOT NULL;

ALTER TABLE organisations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organisations FORCE ROW LEVEL SECURITY;

CREATE POLICY organisations_tenant_isolation
    ON organisations
    USING (id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (id = nullif(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE organisation_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE organisation_members FORCE ROW LEVEL SECURITY;

CREATE POLICY organisation_members_tenant_isolation
    ON organisation_members
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events FORCE ROW LEVEL SECURITY;

CREATE POLICY audit_events_tenant_isolation
    ON audit_events
    USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
    WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

INSERT INTO schema_migrations (version)
VALUES ('0001_organisation_members');

COMMIT;
