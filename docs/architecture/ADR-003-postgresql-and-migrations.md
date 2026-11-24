# ADR-003: PostgreSQL as system of record with versioned migrations

- **Status:** Accepted for foundation
- **Date:** 2026-11-24
- **Context:** The application needs durable organization, identity, and initial domain data with transactional consistency. The agreed database is PostgreSQL.
- **Decision:** Use PostgreSQL as the primary system of record. The foundation uses reviewed, version-controlled SQL migration files under `infra/db/migrations`, applied explicitly in ascending order by the migration/admin role. Keep organization ownership explicit in the schema and constrain relationships where applicable. Do not mutate deployed schemas automatically at application startup.
- **Options considered:** PostgreSQL with migrations; schema created ad hoc at startup; separate databases per organization from day one.
- **Rationale:** Relational constraints and transactions fit the foundation and keep operations straightforward. A shared database with logical isolation matches the initial shared deployment while allowing later evolution if customer isolation requirements demand it.
- **Consequences:** Migration review, migration execution ownership, backup/restore, and compatibility planning are required operational practices. The current scripts are applied manually once and do not yet provide a version-aware runner. PostgreSQL features such as PostGIS and pgvector are deferred until a concrete need exists.
- **Open decisions:** Whether to add a migration runner or adopt Alembic as schema complexity grows, database hosting, retention, backup frequency, and recovery objectives.
- **Risks:** Shared-database tenant isolation is security-critical; enforce scope in the application and test isolation. Destructive migrations can lose data; review them and define production recovery procedures before deployment.
