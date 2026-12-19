# MVP3 Final Automated Acceptance Report

**Date:** 19 December 2026
**Repository:** Urodin-Tech-Systems/UTS-OpsPilot
**Branch:** `feat/mvp3.5-customer-onboarding-readiness`
**Starting commit:** `31a79fd`
**Environment:** Local Windows development machine; dedicated synthetic E2E PostgreSQL database and isolated API/OIDC test containers.

## Executive result

The current MVP3 implementation has passed the final automated backend, database, frontend and browser test runs after the frontend operational-experience corrections in this report.

**MVP4 is not authorised by this report.** MVP3 still requires a controlled manual visual review, live transactional-email delivery with real provider credentials, validation of real monitoring collectors, and the dedicated real-Keycloak acceptance run.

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
| Real Keycloak service acceptance | **Skipped / not run in final suite** |
| New operations UI regression tests | **4 passed** (included in full browser suite) |

The PostgreSQL integration total combines 88 passing database tests from the main integration run and 44 passing identity-database tests. The identity suite was run on the host because the isolated API test container does not include the Docker CLI required by that suite. No product failures remained in those suites.

The backend unit run reported five upstream Starlette/httpx deprecation warnings; no test failures.

## Keycloak and authentication evidence

- OpsPilot login/session security cases passed in `apps/web/e2e/auth.spec.ts`, using the isolated OIDC test stub. These cover successful and failed OIDC callbacks, state/nonce/issuer/audience validation, expiry, replay, session renewal, logout and disabled identities.
- `apps/web/e2e/real-keycloak-acceptance.spec.ts` is present but was **skipped** in the final full browser run because it requires `E2E_DEMO=1`. It exercises the actual Keycloak realm as a monitored service, including discovery, synthetic monitoring ingestion, incident handling and recovery.
- **Keycloak limitation:** the real realm/service acceptance was not completed in this final run, and a live user login against the actual Keycloak realm was not tested. The authentication test results are from the isolated OIDC stub.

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
- **Monitoring:** the overview refreshes the latest state received by OpsPilot. It does not independently probe servers or network devices. Continuous health updates require an active collector or integration to send monitoring events.
- **Real Keycloak validation:** the dedicated real-Keycloak service acceptance test was skipped in this final run. Actual realm discovery, service monitoring integration and live user login remain to be executed.
- **Visual acceptance:** automated responsive and accessibility checks passed, but a final human review of all operational screens is still required before MVP3 is declared ready for external pilots.

## Test environment safety

- Tests used the dedicated `opspilot-e2e-db` database container and synthetic data.
- Temporary E2E API containers and the E2E database container were stopped after testing; their Docker volumes were retained.
- The existing OpsPilot demo stack remained running and healthy.
- The persistent OpsPilot demo database and its data were not reset or modified by these acceptance runs.
- No merge or deployment was performed.

## Recommendation

**Hold MVP4.** Continue MVP3 stabilisation and frontend quality work, then complete controlled live email delivery, monitoring-collector validation and the real-Keycloak acceptance run before declaring MVP3 operationally accepted.
