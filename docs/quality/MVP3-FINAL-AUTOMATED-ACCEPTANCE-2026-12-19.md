# MVP3 Final Automated Acceptance Report

**Date:** 19 December 2026
**Repository:** Urodin-Tech-Systems/UTS-OpsPilot
**Branch:** `feat/mvp3.5-customer-onboarding-readiness`
**Code under test:** `7519778` plus the previously validated MVP3 implementation
**Environment:** Local Windows development machine; isolated synthetic E2E PostgreSQL/API stack and the existing local Keycloak demo realm.

## Executive result

The final automated backend, database, frontend and browser test runs passed. The previously outstanding real-Keycloak checks have now also passed:

- Real Keycloak OIDC login through the OpsPilot demo application.
- Real Keycloak discovery and service workflow through an isolated current-code OpsPilot test stack.

**MVP4 is still on hold.** Live transactional-email delivery with real provider credentials, validation of a real monitoring collector, and a final human visual review remain outstanding.

## Automated test results

| Area | Result |
|---|---:|
| Backend unit/API tests | **439 passed** |
| Backend Ruff | **Passed** |
| PostgreSQL integration suites | **132 passed** |
| PostgreSQL schema migrations | **23 shared migrations; tenant schema through 0011** |
| Frontend unit tests | **97 passed** |
| TypeScript typecheck | **Passed** |
| ESLint | **Passed** |
| Next.js production build | **Passed** |
| Full Playwright browser E2E | **84 passed, 9 skipped** |
| Operations overview targeted E2E | **2 passed** (included in full browser suite) |
| New operations UI regression tests | **4 passed** (included in full browser suite) |
| Real Keycloak service acceptance | **1 passed** |
| Real Keycloak OIDC login and inventory smoke test | **1 passed** |

The PostgreSQL integration total combines 88 passing database tests from the main integration run and 44 passing identity-database tests. The identity suite was run on the host because the isolated API test container does not include the Docker CLI required by that suite. No product failures remained in those suites.

The backend unit run reported five upstream Starlette/httpx deprecation warnings; no test failures.

## Real Keycloak acceptance evidence

### 1. Actual OpsPilot login through Keycloak

**Test:** `apps/web/e2e/demo.spec.ts`
**Command:** `E2E_DEMO=1 E2E_NGINX_PROXY=1 E2E_BASE_URL=https://localhost:8443 E2E_IGNORE_HTTPS_ERRORS=1 npx playwright test e2e/demo.spec.ts --project=chromium`
**Result:** **1 passed**.

Verified:
- OpsPilot redirected the browser to the actual `opspilot-demo` realm on Keycloak at `http://localhost:8081`.
- The seeded demo identity authenticated successfully through Keycloak.
- OpsPilot established an authenticated application session.
- The expected organisation and owner role were visible.
- Inventory sites loaded; asset pagination, serial-number search and asset detail display worked.
- No browser console or page errors were reported.

The test only read organisation and inventory data. It created a normal authentication session as part of login; it did not create, edit or delete business records.

### 2. Keycloak monitored as a real service in OpsPilot

**Test:** `apps/web/e2e/real-keycloak-acceptance.spec.ts`
**Result:** **1 passed** (14.9-second test; 28.0 seconds total).

This test used the real running Keycloak 26.3.2 realm as its target and the isolated synthetic OpsPilot E2E database/API for application records.

| Check | Result |
|---|---|
| Keycloak OIDC discovery before test | HTTP 200; issuer and endpoints validated |
| Register Keycloak service in OpsPilot | Passed |
| Create monitoring ingestion source | Passed |
| Submit healthy event | HTTP 202 |
| Submit controlled critical event | HTTP 202; incident created |
| Replay the same event ID | HTTP 202; duplicate correctly identified |
| Submit invalid ingestion token | HTTP 401 |
| Acknowledge and investigate incident | Passed |
| Add investigation note | Passed |
| Resolve incident | Passed |
| Submit recovery event | HTTP 202; service returned to Healthy |
| Recheck real Keycloak discovery | HTTP 200 |
| Browser page errors | None |

Evidence:
- Service ID: `5985891f-a99c-403b-b950-9e7a4541e0a4`
- Service identifier: `keycloak-idp-20261219131854`
- Screenshot: `apps/web/test-results/real-keycloak-opspilot-acceptance.png`
- Browser screenshot from real login/inventory test: `apps/web/test-results/demo-inventory.png`

The critical condition was a controlled synthetic monitoring event. No Keycloak process, container or authentication endpoint was stopped. The OpsPilot service/incident records were written to the isolated E2E database, not the persistent demo database.

### 3. Authentication security regression coverage

OpsPilot's broader login/session security cases also passed in `apps/web/e2e/auth.spec.ts`, using the isolated OIDC test stub. These cover successful and failed OIDC callbacks, state/nonce/issuer/audience validation, expiry, replay, session renewal, logout and disabled identities. These tests complement, but do not replace, the real Keycloak login above.

## Frontend corrections delivered

1. Added an organisation **Operations Overview** as the default entry point after organisation selection.
2. Added service-health and active-incident summaries, quick navigation, last-updated information and 15-second refresh.
3. Added 15-second visible-tab refresh for service and incident workspaces, preserving the current list during refresh and retaining incident form drafts.
4. Added stale/update-failed indication when a service or incident refresh fails.
5. Replaced asset, service and incident detail panels that appeared after long lists with dismissible, keyboard-closeable detail drawers.
6. Moved asset transfer history into the selected asset drawer and added a dedicated **View details** action.
7. Moved one-time monitoring ingestion-token disclosure into the service drawer so it remains visible and interactive.
8. Corrected modal/drawer stacking, dashboard colour contrast, responsive layout and navigation back to the operational overview.
9. Anchored Next.js output tracing to the repository root to avoid unrelated lockfile discovery.

The new regression tests are in:
- `apps/web/e2e/overview.spec.ts`
- `apps/web/e2e/ui-operations.mock.spec.ts`

Existing service, incident and transfer E2E tests were updated for the drawer interaction.

## Operational limitations still open

- **Transactional email:** Brevo and Resend provider configuration paths are covered by automated tests, but no real provider credentials were used. Actual message delivery, provider quota behaviour and sender-domain authentication (SPF/DKIM/DMARC) remain unverified.
- **Monitoring:** the overview refreshes the latest state received by OpsPilot. The Keycloak exercise validated real OIDC discovery and the event-ingestion workflow, but the monitoring events were submitted by the test. It did **not** establish autonomous scheduled HTTP polling, Prometheus scraping, Zabbix integration, or a production monitoring agent. A real collector or supported adapter must be validated.
- **Visual acceptance:** automated responsive and accessibility checks passed, but a final human review of all operational screens is still required before MVP3 is declared ready for external pilots.

## Test environment safety

- The Keycloak service workflow used the dedicated `opspilot-e2e-db` database and isolated E2E API/OIDC containers with synthetic test records.
- The real OIDC login smoke test used the existing demo application and Keycloak realm. It created a normal authentication session and read the seeded organisation/inventory; no business records were created, edited or deleted.
- No database reset, Docker volume deletion, or persistent demo business-data cleanup was performed.
- The existing demo stack and its volumes were left intact.
- No merge or deployment was performed.

## Recommendation

**Hold MVP4.** Real Keycloak login and service acceptance are now complete. Finish live transactional-email delivery, validate a real monitoring collector, and perform the final visual review before declaring MVP3 operationally accepted.
