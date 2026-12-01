# Inventory Core design

- **Status:** `PROPOSED`. No Inventory Core application code, API, table,
  migration, permission grant, seed or UI exists.
- **Date:** 2026-12-01
- **Scope owner:** Product/engineering. The default permission matrix was approved by the MD on 2026-12-01; the rest of this design still requires review.
- **Dependencies:** the Release 0.2A identity/session boundary, a wired
  `authorize_organisation()` path, an approved route-permission register and a
  reviewed database migration.
- **Release effect:** This design does not clear any Release 0.2A gate.

## 1. Purpose and approved boundary

Inventory Core is the first organisation-scoped operational capability after the
identity/session foundation. It provides a small, reviewable model of physical or
logical **sites** and the **infrastructure assets** placed at those sites.

Approved scope for this design:

- organisation-scoped sites;
- organisation-scoped infrastructure assets;
- optional association of an asset with a site;
- synthetic seed/demo data only;
- archive rather than hard delete;
- server-side tenant and permission enforcement;
- audit events for inventory mutations.

Explicitly excluded from this increment:

- monitoring agents, collectors or telemetry ingestion;
- network discovery or automatic asset creation;
- incident, problem, change or knowledge-management workflows;
- service maps, dependency graphs or CMDB reconciliation;
- AI diagnostics or autonomous remediation;
- billing, MSP administration or cross-organisation inventory sharing;
- hard deletion, bulk import and production data migration;
- a general-purpose policy engine.

The Inventory implementation must not begin until the identity gates in the
[Release 0.2A reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md)
and the permission/route prerequisites below are reviewed.

## 2. Permission model

### 2.1 Named permissions

Inventory uses dedicated permissions. It must **not** reuse the broad
`organisation.manage` or `operations.write` permission for inventory actions.

| Permission | Meaning |
|---|---|
| `inventory.read` | Read sites and assets in the validated tenant. |
| `inventory.write` | Create/edit assets and assign or reassign them to sites within the same organisation. |
| `inventory.manage` | Create/edit sites and archive/restore sites or assets. |

`inventory.manage` does not imply `members.manage`, platform authority or
cross-tenant access. `inventory.write` does not imply site editing, archive or
restore. An unknown role or missing permission denies by default.

### 2.2 Role entitlement matrix

The MD approved this least-privilege split on 2026-12-01. It resolves the earlier
ambiguity where "members manage sites" could be read as either ordinary editing
or lifecycle administration:

| Role | `inventory.read` | `inventory.write` | `inventory.manage` | Result |
|---|---:|---:|---:|---|
| `owner` | Yes | Yes | Yes | Full tenant inventory administration, subject to last-owner and audit controls. |
| `admin` | Yes | Yes | Yes | Manage inventory records and archive/restore, but not owner-only organisation controls. |
| `member` | Yes | Yes | No | Create/edit assets and assign/reassign them; cannot create/edit sites or archive/restore. |
| `viewer` | Yes | No | No | Read-only inventory. |
| unknown role | No | No | No | Deny by default. |

This is the **MD-approved default** for Inventory Core. It is intentionally not
"members can do everything": site editing and lifecycle control stay with
owner/admin. Any later change requires MD approval and corresponding acceptance
test updates; do not leave the matrix ambiguous.

### 2.3 Action-to-permission mapping

| Action | Permission | Notes |
|---|---|---|
| List/read sites | `inventory.read` | Validated tenant only. |
| List/read assets | `inventory.read` | Validated tenant only. |
| Create/edit a site | `inventory.manage` | Organisation comes from the validated route/membership, never the body. |
| Create/edit an asset | `inventory.write` | Includes assigning or clearing an optional site. |
| Reassign an asset to another site | `inventory.write` | Both asset and target site must belong to the validated tenant. |
| Archive/restore a site | `inventory.manage` | Archive fails if non-archived assets remain. |
| Archive/restore an asset | `inventory.manage` | Restoring an asset never restores its site automatically. |
| Hard delete a site or asset | none | Not offered in this increment. |

The server is authoritative. The UI may hide controls for roles that lack a
permission, but hidden controls are not an authorization control.

## 3. Domain model

The following is a logical schema proposal, not executable SQL.

### 3.1 `sites`

| Column | Type / rule | Notes |
|---|---|---|
| `id` | `uuid` primary key | Server-generated. |
| `organisation_id` | `uuid` not null, FK to `organisations(id)` | Tenant root. |
| `name` | text, trimmed, 1-120 characters | Required. |
| `name_key` | generated/stored normalized name | Used for a tenant-scoped uniqueness rule; case handling must be explicit in the migration. |
| `address` | text, nullable, bounded | No secrets or personal data by policy. |
| `status` | `active` or `archived` | No hard-delete state. |
| `archived_at` | timestamptz nullable | Must be consistent with `status`. |
| `created_at` | timestamptz not null | Database-generated. |
| `updated_at` | timestamptz not null | Database-generated/controlled. |

Proposed constraints:

- unique `(organisation_id, name_key)`;
- unique `(organisation_id, id)` to support composite tenant references;
- `status`/`archived_at` consistency;
- index on `(organisation_id, status, name_key)`.

### 3.2 `assets`

| Column | Type / rule | Notes |
|---|---|---|
| `id` | `uuid` primary key | Server-generated. |
| `organisation_id` | `uuid` not null, FK to `organisations(id)` | Tenant root. |
| `site_id` | `uuid` nullable | Optional site association. |
| `name` | text, trimmed, 1-160 characters | Required. |
| `name_key` | generated/stored normalized name | Tenant-scoped uniqueness with `organisation_id`. |
| `asset_type` | allowlist: `server`, `network`, `storage`, `endpoint`, `other` | Extensible only by reviewed migration. |
| `status` | allowlist: `active`, `maintenance`, `archived` | Archive is not deletion. |
| `hostname` | text nullable, bounded | Does not imply network reachability. |
| `serial_number` | text nullable, bounded | Optional; no secret material. |
| `archived_at` | timestamptz nullable | Must be consistent with `status`. |
| `created_at` | timestamptz not null | Database-generated. |
| `updated_at` | timestamptz not null | Database-generated/controlled. |

Proposed constraints:

- composite FK `(organisation_id, site_id)` to
  `sites(organisation_id, id)` with `ON DELETE RESTRICT`;
- unique `(organisation_id, id)`;
- unique `(organisation_id, name_key)`;
- optional unique `(organisation_id, serial_number)` where non-null if the
  product confirms serial numbers are authoritative; do not assume this without
  review;
- `status`/`archived_at` consistency;
- index on `(organisation_id, status, site_id, name_key)`.

### 3.3 Lifecycle rules

1. A site or asset is archived, never hard-deleted, in this increment.
2. Archived records are read-only. Restore is the only way back to active use.
3. A site cannot be archived while it has any asset whose status is `active` or
   `maintenance`. The API returns `409 SITE_HAS_ACTIVE_ASSETS`; the operator must
   first reassign or archive those assets.
4. An asset may have no site. An asset cannot reference a site in another
   organisation.
5. A new or edited asset cannot be assigned to an archived site. Existing
   associations must be handled explicitly during site archival.
6. Restoring a site does not restore its assets. Restoring an asset does not
   restore or validate its site automatically.
7. All timestamps are generated/validated server-side; clients cannot assert
   authoritative audit timestamps.

## 4. Tenant isolation and audit

### 4.1 Database boundary

Both tables must eventually:

- enable and force RLS;
- use exactly the tenant predicate based on transaction-local
  `app.tenant_id`;
- have no self-service or discovery bypass for inventory;
- grant `opspilot_app` only the required table/column operations;
- add a composite tenant FK so an asset cannot reference a foreign site;
- be verified by catalog assertions for policies, grants and role flags.

The runtime role must not receive `BYPASSRLS`, auth-schema access, function-owner
membership or migration authority. RLS remains defence in depth; it is not a
substitute for the FastAPI authentication/membership/permission chain.

### 4.2 Request boundary

For every inventory request:

1. Resolve the session and verified account.
2. Treat the organisation route/selector as untrusted input.
3. Call `authorize_organisation(account_id, organisation_id, permission)`.
4. Set tenant context from the validated membership row only.
5. Execute parameterized tenant-scoped queries in the same transaction.
6. Commit or roll back; never return an open transaction to the pool.

Cross-tenant selectors must return a non-enumerating denial (normally `403` for
a known selector/route contract; do not expose another tenant's record). Missing
or malformed session returns `401`. A caller cannot set actor, tenant, role or
permission fields.

### 4.3 Audit events

Proposed tenant audit actions:

| Action | Trigger |
|---|---|
| `inventory.site.created` | Site created. |
| `inventory.site.updated` | Editable site fields changed. |
| `inventory.site.archived` | Site archived. |
| `inventory.site.restored` | Site restored. |
| `inventory.asset.created` | Asset created. |
| `inventory.asset.updated` | Editable asset fields or site association changed. |
| `inventory.asset.archived` | Asset archived. |
| `inventory.asset.restored` | Asset restored. |

Each event must use the validated tenant and actor, a database-generated UTC
timestamp, a request/correlation ID, target type/ID, outcome and a bounded detail
object. Details must exclude secrets, credentials, session values and
unnecessary personal data. Audit failure for a sensitive mutation must roll back
the mutation or return the approved fail-closed response.

## 5. API proposal

All routes are under the API v1 prefix and require a valid session. Every unsafe
method requires CSRF and trusted-Origin validation.

| Method | Route | Permission | Purpose |
|---|---|---|---|
| GET | `/api/v1/organisations/{organisation_id}/sites` | `inventory.read` | List sites; filters by status, bounded pagination. |
| POST | `/api/v1/organisations/{organisation_id}/sites` | `inventory.manage` | Create a site. |
| GET | `/api/v1/organisations/{organisation_id}/sites/{site_id}` | `inventory.read` | Read one site. |
| PATCH | `/api/v1/organisations/{organisation_id}/sites/{site_id}` | `inventory.manage` | Edit name/address. |
| POST | `/api/v1/organisations/{organisation_id}/sites/{site_id}/archive` | `inventory.manage` | Archive with active-asset invariant. |
| POST | `/api/v1/organisations/{organisation_id}/sites/{site_id}/restore` | `inventory.manage` | Restore site. |
| GET | `/api/v1/organisations/{organisation_id}/assets` | `inventory.read` | List assets; filters by status/site, bounded pagination. |
| POST | `/api/v1/organisations/{organisation_id}/assets` | `inventory.write` | Create an asset. |
| GET | `/api/v1/organisations/{organisation_id}/assets/{asset_id}` | `inventory.read` | Read one asset. |
| PATCH | `/api/v1/organisations/{organisation_id}/assets/{asset_id}` | `inventory.write` | Edit fields or reassign site. |
| POST | `/api/v1/organisations/{organisation_id}/assets/{asset_id}/archive` | `inventory.manage` | Archive asset. |
| POST | `/api/v1/organisations/{organisation_id}/assets/{asset_id}/restore` | `inventory.manage` | Restore asset. |

No delete route exists. No route accepts an authoritative `organisation_id` in a
body or header as a substitute for the path selector and membership check.

### Error contract

| Condition | Response |
|---|---|
| No/invalid/expired/revoked session | `401` `AUTH_REQUIRED` or the existing authentication contract. |
| Missing/inactive membership, inactive organisation, insufficient permission | `403` `ACCESS_DENIED`. |
| Record not found in the validated tenant | `404` `NOT_FOUND` without foreign-tenant detail. |
| Invalid input/trimmed name/status | `422` with field-level validation. |
| Site has active assets during archive | `409` `SITE_HAS_ACTIVE_ASSETS`. |
| Archived record mutation | `409` `RECORD_ARCHIVED`. |
| Database/audit unavailable | `503` with a non-sensitive code. |
| CSRF/Origin failure | `403` `CSRF_REJECTED`. |

## 6. Web experience

A future organisation inventory page (for example
`/organisations/{organisation_id}/inventory`) should provide:

- a loading state with accessible status text;
- an empty state that explains how to add the first site or asset;
- an error/retry state that never displays protected data;
- a denied/expired state with no data and no redirect loop;
- site and asset lists with status and optional site association;
- create/edit forms with clear validation;
- archive/restore confirmation only for users with `inventory.manage`;
- read-only presentation for `viewer`;
- keyboard navigation, focus handling for dialogs, labels and screen-reader
  roles;
- no optimistic display of a mutation until the server confirms it.

The UI must call the same-origin API, preserve the session cookie and send the
CSRF token on unsafe methods. Hiding a button is not authorization.

## 7. Acceptance and test plan

IDs are proposed; they become stable when approved.

| ID | Test | Expected result |
|---|---|---|
| `INV-AUTH-01` | No session on every inventory route | `401`; no tenant context, data or mutation. |
| `INV-RBAC-01` | Viewer/member/admin/owner/unknown role exercise each action | Exact permission matrix; denied actions make no state change. |
| `INV-RBAC-02` | Member attempts site create/edit or archive/restore | `403`; record remains unchanged. |
| `INV-RBAC-03` | Member creates/edits an asset and reassigns it within the tenant | Allowed by `inventory.write`; foreign site remains rejected. |
| `INV-TEN-01` | Member of org A reads/updates A's records | Own sentinel only; foreign records unchanged. |
| `INV-TEN-02` | Forge org B selector/body/header through proxy and direct API | `403`; no foreign data; no tenant context from selector. |
| `INV-TEN-03` | No/inactive membership or inactive organisation | `403`; no data or mutation. |
| `INV-RLS-01` | Catalog inspection of inventory policies/grants | Forced RLS, single intended tenant predicate per command, least-privilege grants. |
| `INV-RLS-02` | Missing/empty/malformed tenant context | Zero rows or denial; malformed UUID rolls back safely. |
| `INV-LIFE-01` | Archive site with active/maintenance assets | `409 SITE_HAS_ACTIVE_ASSETS`; nothing archived. |
| `INV-LIFE-02` | Archive/restore asset and site; mutate archived record | Archived records read-only; restore works; no hard delete. |
| `INV-LIFE-03` | Assign asset to foreign/archived site | Rejected; asset unchanged. |
| `INV-AUD-01` | Create/update/archive/restore each entity | One correct tenant audit event per action; actor/tenant derived server-side. |
| `INV-AUD-02` | Force audit write failure | Mutation rolls back or returns approved fail-closed response. |
| `INV-API-01` | Validation, pagination boundaries, duplicate names, missing records | Stable error contract; no information leak. |
| `INV-E2E-01` | Browser flow for member/admin/viewer | Correct controls and denied states; no protected data in denied states. |

Database tests must run as the non-superuser, non-`BYPASSRLS` runtime role against
a disposable database. They must not use `SET ROLE` to fake an authenticated
principal. API tests must use synthetic accounts, memberships and session
fixtures.

## 8. Implementation prerequisites

Before code or migrations:

1. MD approval of the permission matrix and member write entitlement (recorded
   2026-12-01).
2. Approval of the site/asset fields and lifecycle rules.
3. A reviewed route-permission register covering all current and new routes.
4. Wiring and verification of `authorize_organisation()` on a real tenant route.
5. Database review of the proposed tables, composite FKs, RLS policies and grants.
6. A decision on the migration number and runner; no migration is created here.
7. Approval of audit action names and detail bounds.
8. Browser E2E harness availability for `INV-E2E-01`.

## 9. Explicit non-goals and non-claims

This document is not an approval, migration, implementation or test result. It
does not claim that Inventory Core exists, that members are authorised, that RLS
is installed, that audit works, or that the browser flow is available. Those
claims require reviewed code and executed evidence.
