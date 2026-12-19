# MVP3 Final Automated Acceptance Report

**Date:** 19 December 2026
**Repository:** Urodin-Tech-Systems/UTS-OpsPilot
**Branch:** `feat/mvp3.5-customer-onboarding-readiness`
**Code under test:** `5d42dae` plus the previously validated MVP3 implementation and the local platform-SMTP Compose wiring
**Environment:** Local Windows development machine; isolated synthetic E2E PostgreSQL/API stack, existing local Keycloak demo realm, and a private ignored `.env.email` overlay for provider verification.

## Executive result

The final automated backend, database, frontend and browser test runs passed. The previously outstanding real-Keycloak checks have now also passed:

- Real Keycloak OIDC login through the OpsPilot demo application.
- Real Keycloak discovery and service workflow through an isolated current-code OpsPilot test stack.
- OpsPilot's own platform SMTP configuration resolved successfully and authenticated against the existing Brevo SMTP account using STARTTLS; no message was sent.

**MVP4 is still on hold.** Actual email delivery and sender approval, validation of a real monitoring collector, and a final human visual review remain outstanding.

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
10. Added explicit document titles for the services and onboarding routes, with browser assertions after client-side navigation to prevent a missing-title accessibility regression.

The new regression tests are in:
- `apps/web/e2e/overview.spec.ts`
- `apps/web/e2e/ui-operations.mock.spec.ts`

Existing service, incident and transfer E2E tests were updated for the drawer interaction.

## Real email-provider configuration check

Both existing local project configurations supplied SMTP credentials that successfully authenticate against the Brevo SMTP relay through OpsPilot's own adapter. AgriFlow's environment declares `EMAIL_PROVIDER=resend`, while its Django email backend and host are configured for Brevo SMTP; this is a mixed configuration, not proof of a working Resend API integration. Its Resend and Brevo API keys returned HTTP 403 authorization errors on the provider account/domain verification endpoints, so they were not treated as usable API credentials.

- OpsPilot platform-provider resolution: **passed** (`smtp`).
- OpsPilot `SmtpAdapter.verify`: **passed** using STARTTLS, SMTP authentication and the server NOOP check.
- Compose configuration: **passed**; the API and background worker both receive the same platform provider, sender, SMTP host, username and password settings.
- A private `.env.email` overlay was created from the existing local MOVA SMTP settings. It is covered by the repository `.env.*` ignore rule. No credentials were written to tracked files, printed, or committed.
- No test email was sent. The source configuration does not establish an explicitly approved test recipient, and its recipient-verification flag is false. SMTP authentication alone does not prove sender approval, message acceptance or inbox delivery.
- MOVA's configured sender is a personal Gmail address; AgriFlow's is a Resend test-domain address despite its Brevo SMTP backend. Neither is accepted as a production sender for OpsPilot without provider-side sender verification. A domain controlled by UTS or the deploying organisation must be verified with SPF, DKIM and DMARC before release.
- The existing persistent demo database predates the current email-provider schema (the `email_providers` table is absent). I did not migrate or alter that database, restart its services, or touch its Docker volumes. The new Compose wiring and ignored email overlay are ready for a current-schema test environment; they are not activated in the older persistent demo stack.

## Operational limitations still open

- **Transactional email:** SMTP account authentication is now verified through OpsPilot, but actual message delivery, approved sender identity, recipient acceptance, inbox receipt and provider quota behaviour remain unverified. The Brevo/Resend API credentials currently available return authorization errors.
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
