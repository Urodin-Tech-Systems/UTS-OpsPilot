-- Cluster-level role provisioning for OpsPilot.
--
-- This script is intentionally separate from database migrations. It is
-- idempotent and safe to re-run on a fresh cluster or an existing Docker
-- volume. The PostgreSQL entrypoint only runs infra/db/init on an empty data
-- directory, so existing volumes must run this file explicitly through an
-- administrative psql session:
--
--   docker compose exec -T db sh -c \
--     'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 \
--        -f /provision/10_provision_roles.sql'
--
-- Required environment variables (supplied by Compose or the operator):
--   POSTGRES_DB, APP_DB_PASSWORD, AUTH_DB_PASSWORD
--
-- The script never creates database objects and never applies migrations.
-- Passwords are updated on every run so the cluster matches the configured
-- local environment. Use local/synthetic credentials only.

\set ON_ERROR_STOP on

\getenv app_db_password APP_DB_PASSWORD
\getenv auth_db_password AUTH_DB_PASSWORD
\getenv postgres_db POSTGRES_DB

SET opspilot.provision.app_db_password = :'app_db_password';
SET opspilot.provision.auth_db_password = :'auth_db_password';
SET opspilot.provision.database_name = :'postgres_db';

DO $provision$
DECLARE
    v_app_password text := current_setting('opspilot.provision.app_db_password');
    v_auth_password text := current_setting('opspilot.provision.auth_db_password');
    v_database text := current_setting('opspilot.provision.database_name');
BEGIN
    IF v_app_password IS NULL OR length(v_app_password) < 16 THEN
        RAISE EXCEPTION 'APP_DB_PASSWORD must be at least 16 characters';
    END IF;
    IF v_auth_password IS NULL OR length(v_auth_password) < 16 THEN
        RAISE EXCEPTION 'AUTH_DB_PASSWORD must be at least 16 characters';
    END IF;
    IF v_database IS NULL OR length(v_database) = 0 THEN
        RAISE EXCEPTION 'POSTGRES_DB is required';
    END IF;

    -- Runtime tenant pool. Never superuser, never BYPASSRLS, no role inheritance.
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'opspilot_app') THEN
        EXECUTE format(
            'CREATE ROLE opspilot_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE '
            'NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD %L',
            v_app_password
        );
    ELSE
        EXECUTE format(
            'ALTER ROLE opspilot_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE '
            'NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD %L',
            v_app_password
        );
    END IF;

    -- Auth function-execution group. Holds only schema USAGE and function EXECUTE.
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'opspilot_auth') THEN
        EXECUTE 'CREATE ROLE opspilot_auth NOLOGIN NOSUPERUSER NOCREATEDB '
             || 'NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    ELSE
        EXECUTE 'ALTER ROLE opspilot_auth NOLOGIN NOSUPERUSER NOCREATEDB '
             || 'NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    END IF;

    -- Runtime auth pool. Inherits only the auth group's schema USAGE and EXECUTE.
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'opspilot_auth_login') THEN
        EXECUTE format(
            'CREATE ROLE opspilot_auth_login LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE '
            'INHERIT NOREPLICATION NOBYPASSRLS PASSWORD %L',
            v_auth_password
        );
    ELSE
        EXECUTE format(
            'ALTER ROLE opspilot_auth_login LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE '
            'INHERIT NOREPLICATION NOBYPASSRLS PASSWORD %L',
            v_auth_password
        );
    END IF;

    -- Dedicated NOLOGIN function owners. They cannot be assumed by runtime roles.
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'opspilot_identity_resolver_owner') THEN
        EXECUTE 'CREATE ROLE opspilot_identity_resolver_owner NOLOGIN NOSUPERUSER '
             || 'NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    ELSE
        EXECUTE 'ALTER ROLE opspilot_identity_resolver_owner NOLOGIN NOSUPERUSER '
             || 'NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'opspilot_session_fn_owner') THEN
        EXECUTE 'CREATE ROLE opspilot_session_fn_owner NOLOGIN NOSUPERUSER '
             || 'NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    ELSE
        EXECUTE 'ALTER ROLE opspilot_session_fn_owner NOLOGIN NOSUPERUSER '
             || 'NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'opspilot_audit_fn_owner') THEN
        EXECUTE 'CREATE ROLE opspilot_audit_fn_owner NOLOGIN NOSUPERUSER '
             || 'NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    ELSE
        EXECUTE 'ALTER ROLE opspilot_audit_fn_owner NOLOGIN NOSUPERUSER '
             || 'NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    END IF;

    -- Schema/object owner for reviewed migrations. NOLOGIN: operators apply
    -- migrations through a controlled administrative connection.
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'opspilot_migrator') THEN
        EXECUTE 'CREATE ROLE opspilot_migrator NOLOGIN NOSUPERUSER NOCREATEDB '
             || 'NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    ELSE
        EXECUTE 'ALTER ROLE opspilot_migrator NOLOGIN NOSUPERUSER NOCREATEDB '
             || 'NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS';
    END IF;

    -- Membership: the auth login inherits the auth execution group only.
    EXECUTE 'GRANT opspilot_auth TO opspilot_auth_login';

    -- Enforce separation of duties on every run. Revoke unintended memberships.
    EXECUTE 'REVOKE opspilot_identity_resolver_owner, opspilot_session_fn_owner, '
         || 'opspilot_audit_fn_owner, opspilot_migrator '
         || 'FROM opspilot_app, opspilot_auth, opspilot_auth_login';
    EXECUTE 'REVOKE opspilot_auth FROM opspilot_app, opspilot_identity_resolver_owner, '
         || 'opspilot_session_fn_owner, opspilot_audit_fn_owner, opspilot_migrator';

    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO opspilot_app, opspilot_auth_login',
        v_database
    );
END
$provision$;
