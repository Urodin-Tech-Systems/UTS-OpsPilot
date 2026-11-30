-- Fresh-volume entrypoint hook.
--
-- The PostgreSQL official image runs this directory only when it initialises
-- an empty data directory. The actual role provisioning lives in a separate,
-- idempotent script so it can also be run manually on an existing volume:
--
--   docker compose exec -T db sh -c \
--     'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 \
--        -f /provision/10_provision_roles.sql'
--
-- Compose mounts ./infra/db/provision at /provision (read-only).

\set ON_ERROR_STOP on
\i /provision/10_provision_roles.sql
