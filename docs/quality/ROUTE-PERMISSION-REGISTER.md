# Route-to-permission and QA trace register

- **Status:** Dated snapshot (evidence statuses below are historical, anchored at commit `3860273` / run `47622254409` unless a row cites a later run). `PENDING REVIEW`. Current CI evidence is recorded only in [RELEASE-0.2A-GATE-RECONCILIATION.md](RELEASE-0.2A-GATE-RECONCILIATION.md); do not cite this register as current CI verification (DB-CL-02).
- **Date:** 2026-12-07 (original register 2026-12-01).
- **Scope:** Routes implemented in the repository at the time of this register,
  including the Inventory Core sites/assets API routes added in S3.3 and the
  organisation inventory web page added in S3.4. Future platform and other
  routes are not accepted until they add a row here before implementation. Local
  rows do not imply acceptance.
- **Release effect:** This register does not close Release 0.2A. It records the
  current route surface and the tests that exercise each row.

## Rules

- Every protected route declares one named permission. Unlisted actions deny.
- A request-supplied organisation UUID is only a selector. Tenant context comes
  from the validated membership row, never from the selector.
- Anonymous and transport-only proxy routes are listed explicitly so their
  protection level is not inferred.
- A route is not accepted without a test ID and an evidence status.

## Current route surface

| Method | Path | Authentication | Named permission | Scope | Denial behaviour | Test / evidence | Status |
|---|---|---|---|---|---|---|---|
| GET | `/api/v1/health/live` | Anonymous | n/a | Process liveness | n/a | `apps/api/tests/test_health.py` | Implemented |
| GET | `/api/v1/health/ready` | Anonymous | n/a | Database readiness | 503 when unavailable | `apps/api/tests/test_health.py` | Implemented |
| GET | `/api/v1/auth/oidc/start` | Anonymous | n/a | Starts one-time OIDC transaction | 503 `AUTH_NOT_CONFIGURED` / `AUTH_UNAVAILABLE` | `apps/api/tests/test_auth_api.py`; `E2E-AUTH-002`/`003` | Committed + CI evidence (run 47622254409) |
| GET | `/api/v1/auth/oidc/callback` | Anonymous transaction; browser-bound cookie | n/a | Single-use state/nonce/PKCE callback bound to the initiating browser | Generic safe failure redirect; no session on missing, mismatched, expired or replayed binding | `apps/api/tests/test_auth_api.py`, `tests/test_identity_database.py`; `E2E-AUTH-002`/`003` | Committed + CI evidence (run `48013688271` on `3a2af77`); SEC-01 binding added 2026-12-08 |
| GET | `/api/v1/auth/session` | Optional session | n/a | Reports safe session state | 200 unauthenticated state | `apps/api/tests/test_auth_api.py`; `E2E-AUTH-001`, `E2E-SESSION-001` | Committed + CI evidence (run 47622254409) |
| POST | `/api/v1/auth/logout` | Optional session; Origin always; CSRF when authenticated | n/a | Revokes the current session | 403 `CSRF_REJECTED`; idempotent success | `apps/api/tests/test_auth_api.py`; `E2E-CSRF-001`, `E2E-SESSION-003` | Committed + CI evidence (run 47622254409) |
| POST | `/api/v1/auth/renew` | Required session; Origin and session-bound CSRF | n/a | Rotates the current opaque session | 401 `SESSION_INVALID`; 403 `CSRF_REJECTED`; 503 `AUTH_UNAVAILABLE` | `apps/api/tests/test_auth_api.py`, `tests/test_identity_database.py::test_concurrent_rotate_session_allows_exactly_one_winner`; `E2E-SESSION-002` | Committed + CI evidence (run 47622254409) |
| GET | `/api/v1/me` | Required session | n/a | Current account metadata | 401 `UNAUTHENTICATED` | `apps/api/tests/test_auth_api.py`; `E2E-PROXY-001` | Committed + CI evidence (run 47622254409) |
| GET | `/api/v1/me/organisations` | Required session | n/a | Active memberships only | 401 `UNAUTHENTICATED` | `apps/api/tests/test_auth_api.py`; `E2E-TENANT-001`/`003` | Committed + CI evidence (run 47622254409) |
| GET | `/api/v1/organisations/{organisation_id}/inventory/access` | Required session | `inventory.read` | Validated tenant only | 403 `Forbidden` for missing/inactive membership, unknown role, or foreign selector; 503 `TENANT_UNAVAILABLE` on database failure | `apps/api/tests/test_organisations.py`, `apps/api/tests/test_authz.py`; `E2E-TENANT-002`/`003` | Committed + CI evidence (run 47622254409) |
| GET | `/api/v1/organisations/{organisation_id}/sites` | Required session | `inventory.read` | Validated tenant only; status filter, bounded pagination | 403 `ACCESS_DENIED`; 401 `AUTH_REQUIRED` | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| POST | `/api/v1/organisations/{organisation_id}/sites` | Required session; Origin and CSRF | `inventory.manage` | Validated tenant only | 403; 422 validation; 409 archived/conflict | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| GET | `/api/v1/organisations/{organisation_id}/sites/{site_id}` | Required session | `inventory.read` | Validated tenant only | 404 `NOT_FOUND` without foreign detail | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| PATCH | `/api/v1/organisations/{organisation_id}/sites/{site_id}` | Required session; Origin and CSRF | `inventory.manage` | Validated tenant only | 403; 404; 409 `RECORD_ARCHIVED`; 422 | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| POST | `/api/v1/organisations/{organisation_id}/sites/{site_id}/archive` | Required session; Origin and CSRF | `inventory.manage` | Validated tenant only | 409 `SITE_HAS_ACTIVE_ASSETS`; 409 archived | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| POST | `/api/v1/organisations/{organisation_id}/sites/{site_id}/restore` | Required session; Origin and CSRF | `inventory.manage` | Validated tenant only | 403; 404 | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| GET | `/api/v1/organisations/{organisation_id}/assets` | Required session | `inventory.read` | Validated tenant only; status/site filters, bounded pagination | 403; 401 | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| POST | `/api/v1/organisations/{organisation_id}/assets` | Required session; Origin and CSRF | `inventory.write` | Validated tenant only; site must be same tenant and active | 403; 422; 409 archived/conflict | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| GET | `/api/v1/organisations/{organisation_id}/assets/{asset_id}` | Required session | `inventory.read` | Validated tenant only | 404 `NOT_FOUND` without foreign detail | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| PATCH | `/api/v1/organisations/{organisation_id}/assets/{asset_id}` | Required session; Origin and CSRF | `inventory.write` | Validated tenant only; site reassignment constrained | 403; 404; 409; 422 | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| POST | `/api/v1/organisations/{organisation_id}/assets/{asset_id}/archive` | Required session; Origin and CSRF | `inventory.manage` | Validated tenant only | 403; 404; 409 archived | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| POST | `/api/v1/organisations/{organisation_id}/assets/{asset_id}/restore` | Required session; Origin and CSRF | `inventory.manage` | Validated tenant only; the asset's site must be active | 403; 404; 409 `SITE_ARCHIVED` | `apps/api/tests/test_inventory.py` | Committed + CI evidence (run 47622254409) |
| GET | `/api/v1/health/ready` via Next.js proxy | Same-origin transport | n/a | Forwards readiness only | Upstream response | `apps/web` build and proxy tests | Implemented |
| GET | `/api/v1/organisations/{organisation_id}/inventory/access` via Next.js proxy | Same-origin transport | n/a (upstream enforces `inventory.read`) | Transport only; no identity injection | Allowlist and upstream denial | `E2E-TENANT-002`/`003`, `E2E-PROXY-001` | Committed + CI evidence (run 47622254409) |
| Any | `/api/v1/{allowlisted path}` via Next.js proxy | Same-origin transport | n/a | Transport only; no identity injection | Allowlist rejection | `apps/web` build and proxy tests; `E2E-PROXY-001` | Committed + CI evidence (run 47622254409) |
| GET | `/organisations/{organisation_id}/inventory` (web page) | Required session (web); upstream API enforces permissions | `inventory.read` (upstream) | Validated tenant only | Denied/expired state with no data | `E2E-INV-001` to `E2E-INV-013` | Committed + CI evidence (run 47622254409) |
| GET | `/api/v1/organisations/{organisation_id}/organisation` | Required session | `organisation.read` | Validated tenant only; includes caller role and organisation/member permissions for UI scoping | 403 `Forbidden` for missing/inactive membership or foreign selector; 404 `NOT_FOUND` | `apps/api/tests/test_members.py`; `e2e/members.spec.ts` (demo) | Implemented (P0.3) |
| PATCH | `/api/v1/organisations/{organisation_id}/organisation` | Required session; Origin and CSRF | `organisation.manage` (owner only) | Validated tenant only; name only, slug immutable | 403; 404; 422 validation | `apps/api/tests/test_members.py` | Implemented (P0.3) |
| GET | `/api/v1/organisations/{organisation_id}/members` | Required session | `members.read` | Validated tenant only; status filter, bounded pagination; `is_self` marks the caller's row | 403 `Forbidden`; 401 | `apps/api/tests/test_members.py`; `e2e/members.spec.ts` (demo) | Implemented (P0.3) |
| POST | `/api/v1/organisations/{organisation_id}/members` | Required session; Origin and CSRF | `members.invite` | Validated tenant only; creates an `invited`, unlinked membership; admin may invite only member/viewer | 403 (incl. admin assigning owner/admin); 409 `DUPLICATE_MEMBER`; 422 | `apps/api/tests/test_members.py`; `e2e/members.spec.ts` (demo) | Implemented (P0.3) |
| PATCH | `/api/v1/organisations/{organisation_id}/members/{member_id}` | Required session; Origin and CSRF | `members.manage` | Validated tenant only; admin manages only member/viewer and assigns only member/viewer; self-modification refused; last active owner protected | 403; 404; 409 `CANNOT_MODIFY_SELF`/`LAST_OWNER`/`DUPLICATE_MEMBER`; 422 `EMPTY_UPDATE` | `apps/api/tests/test_members.py`; `e2e/members.spec.ts` (demo) | Implemented (P0.3) |
| GET | `/organisations/{organisation_id}/members` (web page) | Required session (web); upstream API enforces permissions | `members.read` (upstream) | Validated tenant only | Denied state with no data for member/viewer roles | `e2e/members.spec.ts` (demo) | Implemented (P0.3) |
| GET | `/api/v1/organisations/{organisation_id}/assets/{asset_id}/transfers` | Required session | `inventory.read` | Validated tenant only; transfer history with custodian/site label snapshots and initiator/completer/canceller labels | 403 `ACCESS_DENIED`; 401 | `apps/api/tests/test_transfers.py`; `e2e/transfers.spec.ts` (demo) | Implemented (P0.4) |
| POST | `/api/v1/organisations/{organisation_id}/assets/{asset_id}/transfers` | Required session; Origin and CSRF | `inventory.manage` | Validated tenant only; destination custodian must be an active member of the same organisation and destination site active in the same organisation; explicit `null` clears, omitted keeps; at most one pending transfer per asset | 403; 404 `NOT_FOUND` without foreign detail; 409 `TRANSFER_PENDING`/`NO_CHANGE`/`RECORD_ARCHIVED`; 422 `INVALID_CUSTODIAN`/`INVALID_SITE` | `apps/api/tests/test_transfers.py`; `e2e/transfers.spec.ts` (demo) | Implemented (P0.4) |
| POST | `/api/v1/organisations/{organisation_id}/assets/{asset_id}/transfers/{transfer_id}/complete` | Required session; Origin and CSRF | `inventory.manage` | Validated tenant only; locks asset and transfer, re-validates snapshots and destination, then applies asset update + transfer completion + audit in one transaction | 403; 404; 409 `TRANSFER_NOT_PENDING`/`STALE_TRANSFER`/`RECORD_ARCHIVED`; 422 destination no longer valid | `apps/api/tests/test_transfers.py`; `e2e/transfers.spec.ts` (demo) | Implemented (P0.4) |
| POST | `/api/v1/organisations/{organisation_id}/assets/{asset_id}/transfers/{transfer_id}/cancel` | Required session; Origin and CSRF | `inventory.manage` | Validated tenant only; pending transfers only; asset unchanged | 403; 404; 409 `TRANSFER_NOT_PENDING` | `apps/api/tests/test_transfers.py`; `e2e/transfers.spec.ts` (demo, read-only viewer assertion) | Implemented (P0.4) |
| GET | `/api/v1/organisations/{organisation_id}/audit/events` | Required session | `audit.read` (owner/admin) | Validated tenant only; read-only list with action/entity/actor/date filters and bounded pagination; sensitive detail keys stripped server-side | 403 `Forbidden` for missing/inactive membership, unknown role, foreign selector or insufficient permission; 401; 422 `INVALID_FILTER`/`INVALID_DATE_RANGE` | `apps/api/tests/test_audit.py`; `e2e/audit.spec.ts` (demo) | Implemented (P0.5) |
| GET | `/api/v1/organisations/{organisation_id}/audit/summary` | Required session | `audit.read` (owner/admin) | Validated tenant only; aggregate counts and breakdowns over recorded events in the validated tenant | 403; 401 | `apps/api/tests/test_audit.py`; `e2e/audit.spec.ts` (demo) | Implemented (P0.5) |
| GET | `/api/v1/organisations/{organisation_id}/audit/export.csv` | Required session | `audit.read` (owner/admin) | Validated tenant only; same filters as events, bounded to 1,000 rows; cells neutralised against spreadsheet formula injection; `Cache-Control: no-store`, attachment disposition | 403; 401; 422 invalid filters | `apps/api/tests/test_audit.py`; `e2e/audit.spec.ts` (demo download assertion) | Implemented (P0.5) |
| GET | `/organisations/{organisation_id}/audit` (web page) | Required session (web); upstream API enforces permissions | `audit.read` (upstream) | Validated tenant only; read-only viewer, summary dashboard and CSV export button; no edit or delete controls | Denied state with no data for member/viewer roles | `e2e/audit.spec.ts` (demo) | Implemented (P0.5) |

## Platform routes

No platform control-plane route is implemented. Any future
`/api/v1/platform/*` route must add a row here with a `platform.*` permission,
scope, denial behaviour, test ID and evidence before acceptance. A platform route
must not reuse tenant permissions.

## Permission matrix reference

The approved Inventory permission matrix is recorded in
[INVENTORY-CORE-DESIGN.md](../product/INVENTORY-CORE-DESIGN.md): owner/admin get
`inventory.read`, `inventory.write`, `inventory.manage`; member gets
`inventory.read` and `inventory.write`; viewer gets `inventory.read`.

## Evidence status

Evidence is available for commit `3860273` (GitHub Actions run `47622254409`,
all three jobs passed) plus the local runs of 2026-12-06 and 2026-12-07:

- Default backend suite: `118 passed, 43 skipped`.
- Inventory API and constraint mapping: `22 passed`
  (`apps/api/tests/test_inventory.py`, `apps/api/tests/test_inventory_integrity.py`).
- Inventory store/DB integration: `5 passed` against disposable PostgreSQL,
  including deterministic asset-write/site-archive serialisation in both
  directions.
- Identity/session database suite: `32 passed` against disposable PostgreSQL.
- Tenant RLS suite: `6 passed` as `opspilot_app` against the migrated disposable
  database (includes `sites`/`assets`).
- Browser E2E: `43 passed (1.9m)` with Playwright/Chromium in CI, including 14
  inventory scenarios (`apps/web/e2e/inventory.spec.ts`), owner/mobile a11y
  coverage and `E2E-ERROR-002` database-outage recovery.
- Reviewed visual evidence: five screenshots under
  `docs/quality/evidence/s3.4/`.
- Backend lint and frontend lint/typecheck/build passed.

These are local and CI results, not independent review. Raw browser traces were
not retained or sanitized; only reviewed screenshots were kept. Independent
review remains required before this register is accepted.

## MVP 2A — Service Registry and Monitoring routes (2026-12-15)

Design: [SERVICE-REGISTRY-MONITORING.md](../product/SERVICE-REGISTRY-MONITORING.md).
Permissions mirror inventory: `services.read` (all roles incl. viewer),
`services.write` (owner/admin/member), `services.manage` (owner/admin).

| Method | Route | Auth | Permission | Tenant boundary | Errors (selected) | Tests | Status |
|---|---|---|---|---|---|---|---|
| GET | `/api/v1/organisations/{id}/services/access` | Session | `services.read` | Validated tenant only; returns services.* permissions for the workspace gate | 403; 401; 503 `TENANT_UNAVAILABLE` | `apps/api/tests/test_organisations.py` | Implemented |
| GET | `/api/v1/organisations/{id}/services` | Session | `services.read` | Validated tenant only; search/env/status filters, bounded pagination | 403; 401 | `apps/api/tests/test_services.py`; `tests/test_services_database.py` | Implemented (MVP 2A) |
| POST | `/api/v1/organisations/{id}/services` | Session; Origin+CSRF | `services.write` | Validated tenant; owner/site/assets must be same-tenant | 403; 409 `DUPLICATE_IDENTIFIER`; 422 | `test_services.py`; DB suite | Implemented |
| GET | `/api/v1/organisations/{id}/services/{service_id}` | Session | `services.read` | Validated tenant only | 403; 404 | `test_services.py`; DB suite | Implemented |
| PATCH | `/api/v1/organisations/{id}/services/{service_id}` | Session; Origin+CSRF | `services.write` | Validated tenant; empty patch rejected | 403; 404; 409 `RECORD_ARCHIVED`; 422 | `test_services.py`; DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/services/{service_id}/archive` | Session; Origin+CSRF | `services.manage` | Validated tenant; revokes active ingestion sources | 403; 404; 409 | DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/services/{service_id}/restore` | Session; Origin+CSRF | `services.manage` | Validated tenant | 403; 404; 409 | DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/services/{service_id}/assets` | Session; Origin+CSRF | `services.write` | Replaces the service's asset set; every asset same-tenant | 403; 404; 422 `INVALID_ASSET` | DB suite | Implemented |
| GET | `/api/v1/organisations/{id}/services/{service_id}/monitoring-events` | Session | `services.read` | Validated tenant only; bounded timeline | 403; 404 | DB suite | Implemented |
| GET | `/api/v1/organisations/{id}/services/{service_id}/ingestion-sources` | Session | `services.read` | Validated tenant; token/hash never returned | 403; 404 | `test_services.py` | Implemented |
| POST | `/api/v1/organisations/{id}/services/{service_id}/ingestion-sources` | Session; Origin+CSRF | `services.write` | Plaintext token returned once | 403; 404; 409 archived | `test_services.py`; DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/services/{service_id}/ingestion-sources/{source_id}/rotate` | Session; Origin+CSRF | `services.write` | Old token invalid immediately | 403; 404 | DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/services/{service_id}/ingestion-sources/{source_id}/revoke` | Session; Origin+CSRF | `services.manage` | Token dead for ingestion | 403; 404 | DB suite | Implemented |
| POST | `/api/v1/services/{service_id}/monitoring-events` | **Ingestion token only** (`X-OpsPilot-Ingestion-Token`); no session/CSRF; **not browser-proxied** | n/a (token bound to service) | Tenant resolved server-side from token hash; URL service must match token binding before any write | 401; 413 (>16,384 bytes); 422 | `test_services.py`; DB suite; `E2E-SVC-005/006` | Implemented |
| GET | `/organisations/{id}/services` (web page) | Session (web); upstream enforces | `services.read` (upstream) | Validated tenant only | Denied/expired state with no data | `e2e/services.spec.ts` (`E2E-SVC-001`–`004`) | Implemented |

Browser-proxy allowlist covers the session-authenticated service shapes
only; the token ingestion route is intentionally absent from
`apps/web/src/app/api/v1/[...path]/route.ts`.

## MVP 2B — Incident Management routes (2026-12-15)

Permissions: `incidents.read` (all roles incl. viewer), `incidents.write`
(owner/admin/member: create, acknowledge, assign, investigate, note,
resolve, reopen), `incidents.manage` (owner/admin: severity change, close).
Lifecycle `open -> acknowledged -> investigating -> resolved -> closed`,
reopen `resolved -> investigating`. Monitoring-event creation reuses the
single active incident per service and never auto-resolves on `ok`.

| Method | Route | Auth | Permission | Tenant boundary | Tests | Status |
|---|---|---|---|---|---|---|
| GET | `/api/v1/organisations/{id}/incidents` | Session | `incidents.read` | Validated tenant only; search/status/severity/assignee filters, bounded pagination, summary counts | `test_incidents.py`; DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/incidents` | Session; Origin+CSRF | `incidents.write` | Validated tenant; service/assignee same-tenant | `test_incidents.py`; DB suite; E2E-INC-* | Implemented |
| POST | `/api/v1/organisations/{id}/services/{sid}/monitoring-events/{eid}/incidents` | Session; Origin+CSRF | `incidents.write` | Validated tenant; event must belong to service in same tenant | `test_incidents.py`; DB suite | Implemented |
| GET | `/api/v1/organisations/{id}/incidents/{iid}` | Session | `incidents.read` | Validated tenant only; detail + activity + linked events | `test_incidents.py`; DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/incidents/{iid}/acknowledge` | Session; Origin+CSRF | `incidents.write` | Validated tenant | `test_incidents.py`; DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/incidents/{iid}/start-investigation` | Session; Origin+CSRF | `incidents.write` | Validated tenant | `test_incidents.py` | Implemented |
| POST | `/api/v1/organisations/{id}/incidents/{iid}/assign` | Session; Origin+CSRF | `incidents.write` | Assignee must be active same-tenant member | `test_incidents.py`; DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/incidents/{iid}/severity` | Session; Origin+CSRF | `incidents.manage` | Validated tenant | `test_incidents.py` | Implemented |
| POST | `/api/v1/organisations/{id}/incidents/{iid}/notes` | Session; Origin+CSRF | `incidents.write` | Validated tenant | `test_incidents.py`; DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/incidents/{iid}/resolve` | Session; Origin+CSRF | `incidents.write` | Validated tenant; resolution summary required | `test_incidents.py`; DB suite | Implemented |
| POST | `/api/v1/organisations/{id}/incidents/{iid}/reopen` | Session; Origin+CSRF | `incidents.write` | Validated tenant; only from resolved | `test_incidents.py` | Implemented |
| POST | `/api/v1/organisations/{id}/incidents/{iid}/close` | Session; Origin+CSRF | `incidents.manage` | Validated tenant; only from resolved | `test_incidents.py` | Implemented |
| GET | `/organisations/{id}/incidents` (web page) | Session (web); upstream enforces | `incidents.read` (upstream) | Validated tenant only | `e2e/incidents.spec.ts` | Implemented |

## MVP 2C routes (notifications & reporting)

| Method | Route | Permission |
| --- | --- | --- |
| GET | `/organisations/{id}/notifications` | notifications.read |
| POST | `/organisations/{id}/notifications/{notification_id}/read` | notifications.write |
| POST | `/organisations/{id}/notifications/read-all` | notifications.write |
| GET | `/organisations/{id}/notifications/preferences` | notifications.read |
| PUT | `/organisations/{id}/notifications/preferences` | notifications.write |
| GET | `/organisations/{id}/notifications/access` | notifications.read |
| GET | `/organisations/{id}/reports/summary` | reports.read |
| GET | `/organisations/{id}/reports/incidents.csv` | reports.export |
| GET | `/organisations/{id}/reports/access` | reports.read |

All writes require CSRF/Origin validation. Tenant/organisation resolved server-side from session + active membership; notification reads scoped to the authenticated member.

## MVP 2D routes (integrations & automation)

| Method | Route | Permission |
| --- | --- | --- |
| GET | `/organisations/{id}/integrations/access` | integrations.read |
| GET/POST | `/organisations/{id}/integrations` | integrations.read / integrations.write |
| GET/PUT | `/organisations/{id}/integrations/{integration_id}` | integrations.read / integrations.write |
| POST | `/organisations/{id}/integrations/{integration_id}/enable` | integrations.write |
| POST | `/organisations/{id}/integrations/{integration_id}/disable` | integrations.write |
| POST | `/organisations/{id}/integrations/{integration_id}/rotate-secret` | integrations.write |
| GET | `/organisations/{id}/integrations/deliveries/inbound` | integrations.read |
| GET | `/organisations/{id}/integrations/deliveries/outbound` | integrations.read |
| POST | `/organisations/{id}/integrations/deliveries/outbound/process` | integrations.write |
| POST | `/organisations/{id}/integrations/deliveries/outbound/{delivery_id}/retry` | integrations.write |
| GET | `/organisations/{id}/automations/access` | automations.read |
| GET/POST | `/organisations/{id}/automations` | automations.read / automations.write |
| PUT | `/organisations/{id}/automations/{rule_id}` | automations.write |
| POST | `/organisations/{id}/automations/{rule_id}/enable` | automations.write |
| POST | `/organisations/{id}/automations/{rule_id}/disable` | automations.write |
| GET | `/organisations/{id}/automations/executions` | automations.read |
| GET | `/organisations/{id}/automations/{rule_id}/executions` | automations.read |
| POST | `/integrations/inbound` | Bearer integration token (+ optional HMAC signature); **not proxied** |

All session writes require CSRF/Origin validation. Secrets are returned exactly once (create/rotate) and never in list/get responses.

## MVP 3.5 routes (customer onboarding and readiness)

Design: [CUSTOMER-ONBOARDING-READINESS.md](../product/CUSTOMER-ONBOARDING-READINESS.md).

| Method | Route | Permission | Notes |
| --- | --- | --- | --- |
| GET | `/api/v1/organisations/{id}/onboarding` | `organisation.read` | Validated tenant only; computed readiness plus persisted completion; `Cache-Control: no-store`; step actions hidden without the step read permission |
| POST | `/api/v1/organisations/{id}/onboarding/complete` | `organisation.manage` (owner only) | Session + Origin/CSRF; `409 ONBOARDING_NOT_READY`; audit row on transition |
| POST | `/api/v1/organisations/{id}/onboarding/reopen` | `organisation.manage` (owner only) | Session + Origin/CSRF; clears acknowledgement; audit row on transition |
| GET | `/organisations/{id}/onboarding` (web page) | Session (web); upstream enforces | Validated tenant only; owner completion/reopen controls and read-only role views |

The Next.js proxy allowlists only these three API route shapes. Tests:
`apps/api/tests/test_onboarding.py`, `tests/test_onboarding_database.py`,
`apps/web/src/lib/onboarding.unit.spec.ts`, `apps/web/e2e/onboarding.spec.ts`.
