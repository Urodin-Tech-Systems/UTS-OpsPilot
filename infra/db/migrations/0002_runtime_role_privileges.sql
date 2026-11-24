BEGIN;

GRANT USAGE ON SCHEMA public TO opspilot_app;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON organisations, organisation_members TO opspilot_app;
GRANT SELECT, INSERT ON audit_events TO opspilot_app;

INSERT INTO schema_migrations (version)
VALUES ('0002_runtime_role_privileges');

COMMIT;
