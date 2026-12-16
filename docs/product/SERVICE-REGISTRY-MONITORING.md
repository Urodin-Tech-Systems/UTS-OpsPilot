# Service Registry and Monitoring Foundation (MVP 2A)

- Status: IMPLEMENTED on `feat/mvp2-service-monitoring-core` (from `main`
  @ `d02f21e`); database-tested and unit-tested locally — see
  [QA acceptance matrix](../quality/QA-ACCEPTANCE-MATRIX.md). Browser E2E
  (`E2E-SVC-001`–`006`) is implemented; local execution is recorded in the
  matrix as run or NOT VERIFIED depending on environment. This is not an
  independent review, QA acceptance or production approval: G-13/G-14/G-15
  independent reviews and G-16 acceptance remain deferred.
- Planning basis: MVP 1 on `main` (PR #3 merged; tag
  `v0.3.0-mvp1-internal.1` at `b16494b`), per-tenant PostgreSQL isolation
  under ADR-010 (SEC-001).

## 1. Service registry

An organisation (tenant) registers the IT services it operates. Existing
models are reused — members (`organisation_members`), sites and assets are
referenced, never duplicated.

| Field | Rule |
|---|---|
| `identifier` | Unique per organisation; slug `^[a-z0-9]+([a-z0-9-]*[a-z0-9])?$`, 2–63 chars |
| `name` | 1–160 chars (trimmed) |
| `description` | Optional, ≤1000 chars |
| `category` | Required, 1–80 chars |
| `environment` | `production` \| `staging` \| `development` |
| `criticality` | `critical` \| `high` \| `medium` \| `low` |
| `owner_member_id` | Optional; composite FK to a member of the same organisation (`ON DELETE SET NULL`) |
| `primary_site_id` | Optional; composite FK to a site of the same organisation (`ON DELETE SET NULL`) |
| associated assets | Many-to-many via `service_assets`; every asset must belong to the same organisation |
| `status` | `active` \| `archived` with a consistent `archived_at` check |

Lifecycle is archive/restore (no hard delete, matching Inventory Core).
Archiving a service revokes its active ingestion sources; restoring does
not resurrect old tokens — a new source must be created.

### Permissions

| Permission | Who | Covers |
|---|---|---|
| `services.read` | owner, admin, member, viewer | List/detail services, events, sources metadata |
| `services.write` | owner, admin, member | Create/update services, replace asset set, create/rotate ingestion tokens |
| `services.manage` | owner, admin | Archive/restore services, revoke ingestion sources |

All mutations are audited in the same transaction (`service.created`,
`service.updated`, `service.archived`, `service.restored`,
`service.assets_replaced`, `service.monitoring_source.*`).

## 2. Monitoring foundation

### Tables

- `monitoring_sources` — per-service ingestion credential. Only the
  SHA-256 hash of the token is stored (`opspilot_ing_…` plaintext is shown
  exactly once at creation/rotation, never logged or returned again).
  Status `active`/`revoked`; `last_used_at` updated on successful ingest.
- `monitoring_events` — `source_event_id`, `event_type`
  (`alert`/`heartbeat`/`status_change`), `severity`
  (`ok`/`warning`/`critical`), `occurred_at`, `received_at` (server
  default), optional `asset_id` (must belong to the same organisation).
  `UNIQUE (service_id, source_id, source_event_id)` makes replays
  idempotent: a duplicate delivery returns the existing row with
  `duplicate: true` and changes nothing (the 202 response body carries
  the `duplicate` flag explicitly: `false` for a newly stored event).
- `control.monitoring_token_index` (control plane only) — token hash →
  organisation/service/source routing projection, hashes only.

### Ingestion boundary

`POST /api/v1/services/{service_id}/monitoring-events` (HTTP 202)

- Authority is the ingestion token alone
  (`X-OpsPilot-Ingestion-Token` header). There is no session, organisation
  selector, database name or credential in the request; the tenant and
  service are resolved server-side from the token hash (control index in
  per-tenant mode; the narrow `monitoring_source_lookup()` SECURITY
  DEFINER function in shared mode), and the URL `service_id` must match
  the token's bound service **before any write**.
- The endpoint is deliberately **not** exposed through the Next.js browser
  proxy allowlist; monitoring systems call the API directly.
- Body is capped at 16,384 bytes (413 on excess); malformed JSON or
  invalid fields → 422; unknown/revoked/mismatched token → 401.
- `occurred_at` more than 10 minutes in the future, or older than 30 days,
  is rejected. Delayed/out-of-order events are stored by their own
  `occurred_at` and never overwrite a newer event's effect on health.
- A referenced `asset_id` must exist in the same organisation (422
  otherwise); ingestion into an archived service or via a revoked source
  is rejected.
- No shell execution, remote administration, auto-remediation or
  AI-triggered action exists anywhere in this slice.

### Derived health

Health is computed from the latest event **by `occurred_at`** (received
order does not matter), at read time:

| Latest event | Health |
|---|---|
| none | `unknown` — UI: **Not monitored** |
| `ok` (fresh) | `healthy` |
| `warning` (fresh) | `degraded` |
| `critical` (fresh) | `unavailable` |
| any (older than 30 min) | `stale` — last severity preserved, never shown healthy |

Absence of failure events is **never** reported as healthy. The 30-minute
stale threshold is the `STALE_THRESHOLD` constant in `services_store.py`.

## 3. Tenant isolation (SEC-001 preserved)

- Session-authenticated service/event operations resolve the tenant DB
  through the verified session + active membership exactly like inventory
  (per-tenant database and LOGIN role in production mode; forced RLS as
  defence in depth). Caller-supplied organisation IDs are selectors that
  are re-validated, never authority — a foreign selector yields denial.
- Token ingestion resolves its tenant server-side from the token hash and
  re-verifies service/source state inside the target tenant database
  before writing. A token from tenant A presented against tenant B's
  service URL fails the binding check with no write.
- Provisioning applies `tenant_schema_0002_services.sql` to every tenant
  database (fresh and existing), idempotently; `verify_tenant` fails
  closed unless ledger `tenant_schema_0002` is present.
- `migrate_tenant_data` (shared → per-tenant) now also copies `services`,
  `service_assets`, `monitoring_sources` and `monitoring_events` in
  FK-safe order with orphan checks and row-count reconciliation.

## 4. Limitations / next steps

- No background worker, scheduler or alerting: events are applied
  synchronously at ingestion (sufficient for this foundation slice).
- No per-source rate limiting beyond the body-size cap and token binding;
  add gateway/IP rate limits before production onboarding.
- Event retention/pruning is not implemented.
- No incident workflow, dashboards beyond the workspace timeline, or
  external monitoring-system adapters (Prometheus/Zabbix/etc. remain
  future integrations that would POST to the contract above).
- Recommended next task: MVP 2B incident/alert triage built on this event
  foundation, after independent G-13/G-14/G-15 reviews are scheduled.
