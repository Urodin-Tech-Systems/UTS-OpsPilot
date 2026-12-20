# MVP3 Final Automated Acceptance Report

**Date:** 19 December 2026
**Repository:** Urodin-Tech-Systems/UTS-OpsPilot
**Merged baseline:** `main` at `b64bdf7` (PR #13)
**Code under test:** final MVP 3 feature head `72be9b0`, merged into `main`
**Environment:** Local Windows development machine; isolated synthetic E2E PostgreSQL/API stack, existing local Keycloak demo realm, and a private ignored `.env.email` overlay for provider verification.

## Executive result

The current MVP3 feature branch has passed the complete GitHub Actions pipeline (backend, frontend, browser E2E and Nginx E2E: 4/4). The recorded local backend, PostgreSQL, frontend and browser suites also passed. Real Keycloak login and service-ingestion acceptance passed in the isolated current-code test stack, and a controlled live SMTP message was delivered to the account owner's Gmail Inbox through OpsPilot's platform SMTP adapter.

**MVP3 is ready to progress into MVP4 development.** This is an engineering milestone acceptance, not approval for a customer-facing production launch. Custom-domain sender verification, a continuously running production monitoring collector, and full human visual sign-off remain MVP4/pilot-readiness work.

## Automated test results

| Area | Result |
|---|---:|
| Backend unit/API tests | **439 passed** |
| Backend Ruff | **Passed** |
| PostgreSQL integration suites | **132 passed** |
| PostgreSQL schema migrations | **24 shared migrations; tenant schema through 0012** |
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
- A controlled live delivery test was completed through OpsPilot's own platform-provider resolver and SMTP adapter send method, using the existing private .env.email configuration. The message was sent only to the configured account owner's own mailbox.
- Brevo accepted the complete SMTP transaction, including the message body, and returned success to OpsPilot. Gmail independently confirmed the message arrived in the recipient's Inbox (not merely the Sent folder); the message content and subject matched the test. **Live SMTP relay delivery: PASSED.**
- Gmail displayed the sender as a Brevo-managed shared-domain address with the configured UTS OpsPilot display name. This proves the shared Brevo relay can deliver a real message, but it does not establish a verified UTS-owned sender domain or a production-branded sender identity.
- MOVA's configured sender is a personal Gmail address; AgriFlow's is a Resend test-domain address despite its Brevo SMTP backend. Neither is a production sender identity for OpsPilot. Before customer-facing production, configure a sender on a domain controlled by UTS or the deploying organisation and verify SPF, DKIM and DMARC with the provider.
- This live check exercised the platform SMTP adapter directly. The outbox, routing, retries, and worker pipeline remain covered by automated integration tests; a live customer-like message traversing the full outbox-to-worker path was not separately exercised.
- The existing persistent demo database predates the current email-provider schema (the `email_providers` table is absent). The acceptance exercise did not migrate or alter that database, restart its services, or modify its Docker volumes. The new Compose wiring and ignored email overlay are ready for a current-schema test environment; they are not activated in the older persistent demo stack.

## Operational limitations still open

- **Transactional email:** real message delivery through the platform SMTP adapter to the owner's Gmail Inbox is verified. The shared Brevo sender identity is not a UTS-owned production identity; custom-domain sender verification, SPF/DKIM/DMARC, provider quota monitoring, and a live outbox-to-worker acceptance run remain before customer production. The Brevo/Resend API credentials currently available return authorization errors.
- **Monitoring:** a real HTTP probe of Keycloak OIDC discovery and the OpsPilot authenticated ingestion path passed in the isolated acceptance stack, including healthy, controlled critical, duplicate replay, invalid-token rejection, incident lifecycle and recovery. MVP3 provides the secure ingestion contract; it does not ship a continuously running native HTTP/Prometheus/Zabbix collector. Select and validate the first production collector as an MVP4 capability.
- **Visual acceptance:** automated responsive/browser and accessibility checks passed. A manual screenshot spot-check of the asset workspace was also performed. A full human review across all operational screens and target device sizes remains a pre-pilot sign-off item.
- **Legacy demo environment drift:** a repeat read-only OIDC/inventory smoke test against the long-running persistent demo stack authenticated successfully and loaded the 25-asset inventory, but its legacy pagination assertion did not advance from the first 20 records after clicking Next. This stack predates the current email schema and is not the isolated current-code acceptance environment. The acceptance exercise did not rebuild it, migrate its database, or alter its volumes. Current-branch browser E2E and CI remain green; refresh/diagnose the legacy demo stack separately before using it as a customer demo.

## Test environment safety

- The Keycloak service workflow used the dedicated `opspilot-e2e-db` database and isolated E2E API/OIDC containers with synthetic test records.
- The real OIDC login smoke test used the existing demo application and Keycloak realm. It created a normal authentication session and read the seeded organisation/inventory; no business records were created, edited or deleted.
- No database reset, Docker volume deletion, or persistent demo business-data cleanup was performed.
- The existing demo stack and its volumes were left intact.
- The acceptance test run itself did not deploy the application. PR #13 was subsequently merged into `main`; no production deployment was performed.

## Recommendation

**Proceed to MVP4 development.** MVP3 implementation, automated regression coverage, real Keycloak acceptance and live SMTP adapter delivery are sufficiently validated to move forward. Keep production/pilot release gated on a UTS-controlled verified sender domain, the first continuously running monitoring collector, a current demo-stack refresh, and final human visual sign-off.
