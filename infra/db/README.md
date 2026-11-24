# Local PostgreSQL and migrations

The development database is started from the repository root:

```powershell
docker compose up -d db
```

Defaults are synthetic and local only: database and migration/admin role
`opspilot`, and host port `5432` bound to loopback. Set both `POSTGRES_PASSWORD`
and `APP_DB_PASSWORD` in your local, untracked `.env` file before starting the
service; neither has a Compose fallback. The
initialization script creates `opspilot_app` as a separate `NOSUPERUSER`
`NOBYPASSRLS` runtime login. Override `POSTGRES_DB`, `POSTGRES_USER`,
`POSTGRES_PASSWORD`, and `POSTGRES_PORT` locally as needed. Do not use these
development settings outside local development.

Configure the API's `DATABASE_URL` with the runtime role, not the migration/admin
role. For SQLAlchemy with psycopg, use
`postgresql+psycopg://opspilot_app:<URL-encoded-APP_DB_PASSWORD>@localhost:5432/opspilot`.
Supply the password through the API's local environment, and URL-encode reserved
characters. The admin credential is only for migrations and local administration.

Apply the checked-in migrations from the repository root:

```powershell
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0001_organisation_members.sql
docker compose exec -T db psql -U opspilot -d opspilot -v ON_ERROR_STOP=1 -f /migrations/0002_runtime_role_privileges.sql
```

If database name or user was overridden, use those values with `psql`. Migrations
are intentionally explicit and are not run automatically by the container entrypoint.
The SQL creates `schema_migrations` and records each applied version; apply each
version once, in ascending order. Back up data before applying future migrations
that alter or remove existing structures.

The official PostgreSQL image runs `infra/db/init` only when it initializes an
empty data directory. The runtime role is created on first initialization. On
an existing data volume, the initialization script is skipped; do not remove or
reset that volume. Provision `opspilot_app` through an approved local admin
session before applying migration 0002 and using the app connection string.

## Tenant access contract

`organisations` is the tenant root. Every `organisation_members` row carries its
tenant ID. Audit events use a composite foreign key for actor membership so an
actor cannot be attributed across organisations. Member identity subjects can belong to multiple organisations but
are unique within one organisation; email uniqueness is also scoped to the
organisation. The schema stores identity references and profile metadata, not
passwords or authentication secrets.

Row-level security is enabled and forced on all three domain tables. Each application transaction
must derive the tenant from the authenticated identity and set
`app.tenant_id` transaction-locally before accessing membership rows, for example:

```sql
BEGIN;
SELECT set_config('app.tenant_id', $1, true);
-- Execute parameterised tenant-scoped queries in this transaction.
COMMIT;
```

The placeholder must be bound by the database driver. Never take the tenant ID
from an untrusted request parameter. A missing or invalid tenant context denies
membership reads and writes. Database roles with `BYPASSRLS` (including
superusers) bypass this protection and must not be used by the application. The
migration grants the runtime role read/write access to organisations and members,
and read/insert access to audit events; row-level policies still apply. Audit
events have the same forced tenant policy. Treat audit rows as append-only at the
application layer; event details must not contain credentials or secrets.
