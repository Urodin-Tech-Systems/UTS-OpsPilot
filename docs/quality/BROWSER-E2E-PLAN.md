# Browser E2E plan

- **Status:** `IMPLEMENTED / LOCAL + CI EVIDENCE; QA REVIEW OPEN`.
  A Playwright harness, deterministic local OIDC fixture and synthetic fixtures
  exist. A local browser run passed `43` tests on 2026-12-06 (29 auth/tenant +
  14 inventory), including the database-outage scenario `E2E-ERROR-002`, desktop
  and mobile accessibility checks. CI run
  [`47622254409`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/47622254409)
  on commit `3860273` passed the same `43` tests (`43 passed (1.9m)`) in a
  2m50s `Browser E2E checks` job.
  A 2026-12-09 local run added `E2E-PROXY-003` (multiple `Set-Cookie`
  forwarding) and passed `45` tests with the Nginx-only `E2E-PROXY-002`
  skipped. CI run
  [`48270423502`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48270423502)
  on `1849319` passed the `Browser E2E checks` job.
  A separate `Nginx E2E checks` job runs `E2E-PROXY-002` through the real Nginx
  reverse proxy. The local 2026-12-09 run passed, and CI run `48281286191` on
  `2041b2a` passed all four jobs.
- **Date:** 2026-12-09 (original plan 2026-12-01).
- **Release effect:** The browser gate is no longer blocked on execution, but it
  still requires the committed evidence, a sanitized evidence-retention decision
  and independent QA acceptance. The runs do not satisfy `WEB-01`, `WEB-02`,
  `PCP-WEB-01` or `PCP-WEB-02` by themselves, and they do not change **Release
  0.2A NOT READY**.

## Why this is a gate

Source checks, `next build`, HTTP `200` on a proxy endpoint, curl and API tests
do not prove browser behaviour. A browser gate requires an executed browser test
that records the fixture, command, environment and sanitized evidence. A
blocked or unverified test can never be summarised as passing.

The repository now has a Next.js workspace, a same-origin proxy, a tenant-scoped
operational route, an Inventory Core web experience, a Playwright harness, a
deterministic test-only OIDC fixture and synthetic seed data. The runs below and
the CI runs are implementation evidence only: raw artifacts are not retained as
sanitized release evidence, and no independent QA review has accepted them.

## Recommended tooling

**Recommendation: Playwright with Chromium only for the first gate.** Reasons:

- It drives a real browser and real cookies through the same-origin Next.js
  route.
- It can assert redirects, request headers, response headers, storage and
  accessibility-oriented roles.
- It works headless on Linux CI after the harness is deliberately added.
- It can capture traces/screenshots, which must be sanitized before retention.

Adopted for the local harness on 2026-12-02: `@playwright/test` `1.65.2` and
`axe-core` were added to `apps/web`, and Chromium was installed locally. On
2026-12-06 a `Browser E2E checks` job was added to `.github/workflows/ci.yml`; it
has since executed successfully (first by run `47622254409` on `3860273`).

Alternative: a manual browser checklist may produce useful exploratory notes,
but it is not a substitute for repeatable release-gate evidence.

## Deterministic identity provider

Do not use a real provider for the gate. The implemented test-only OIDC fixture
(`tests/e2e/oidc_stub.py`) provides:

- Serves discovery and JWKS from a loopback test issuer.
- Uses generated test keys; no repository key material is reused in another
  environment.
- Implements authorization and token endpoints for a small set of synthetic
  users.
- Supports deliberate failure modes: denied authorization, invalid state,
  replayed state/code, invalid nonce, wrong issuer/audience, expired token,
  unknown key and token-endpoint failure.
- Returns only synthetic claims. No real names, emails or customer identifiers.
- Is unreachable from production and is never enabled by a production config.
- Uses a fixed, documented callback and test origin.

Local fixture contract used by the run: issuer `http://localhost:9000`, client
`opspilot-e2e`, synthetic users `E2E-USER-ACTIVE`, `E2E-USER-VIEWER`,
`E2E-USER-NO-MEMBERSHIP`, `E2E-USER-DISABLED`, `E2E-USER-OWNER` and
`E2E-USER-ADMIN`, and failure modes `deny`,
`bad_state`, `bad_nonce`, `bad_issuer`, `bad_audience`, `expired` and
`token_error`. The API points at this issuer with local-only secrets. The web app
uses `OIDC_ISSUER`/`OPSPILOT_OIDC_ISSUER` consistent with the fixture. Local HTTP
login requires `SESSION_COOKIE_SECURE=false`; that setting must never be used
outside local/test environments.

## Test environment

| Component | Requirement |
|---|---|
| Database | Disposable PostgreSQL 16 with roles and migrations `0001`-`0005`; no persistent volume and no production data. |
| API | Local FastAPI process or test container with synthetic settings and the test issuer. |
| Web | Next.js production build or dev server on a fixed loopback port, with the same-origin proxy target set. |
| Identity | Deterministic OIDC fixture described above. |
| Fixtures | Seeded via SQL or a test-only setup script; no debug route in the production API. |
| Isolation | Disposable Docker network/containers per run; synthetic rows are reset before each test; cleanup runs after the suite. |
| Network | No real provider or external identity dependency. |
| Runner | Playwright `1.65.2` with Chromium headless on the Windows host; Next dev on `:3000`; API/OIDC container on `:8010`/`:9000`; PostgreSQL on `:55432`. |

### Required fixtures

| Fixture ID | State | Purpose |
|---|---|---|
| `E2E-USER-ACTIVE` | Active account, active membership, role `member`, one active organisation | Happy path and protected data. |
| `E2E-USER-VIEWER` | Active account, active membership, role `viewer` | Read-only permission presentation. |
| `E2E-USER-NO-MEMBERSHIP` | Active account, no active membership | Signed-in but no organization access. |
| `E2E-USER-DISABLED` | Disabled account with a previously valid session | Session/account denial. |
| `E2E-ORG-A` | Active synthetic organisation with sentinel data | Own-tenant data assertion. |
| `E2E-ORG-B` | Active synthetic organisation with different sentinel data | Cross-tenant denial assertion. |
| `E2E-SESSION-EXPIRED` | Session expired by controlled fixture update | Expiry state. |
| `E2E-SESSION-REVOKED` | Session revoked through the supported logout/revocation path | Replay denial. |

The implemented stable IDs are:

| Fixture | Stable ID |
|---|---|
| Active account | `11111111-1111-4111-8111-111111111111` |
| Viewer account | `22222222-2222-4222-8222-222222222222` |
| No-membership account | `33333333-3333-4333-8333-333333333333` |
| Disabled account | `44444444-4444-4444-8444-444444444444` |
| Owner account | `55555555-5555-4555-8555-555555555555` |
| Admin account | `66666666-6666-4666-8666-666666666666` |
| Organisation A | `aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa` |
| Organisation B | `bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb` |

Expired and revoked sessions are induced by controlled database updates during
the tests rather than by separate seed rows. Do not seed rows with real names or
customer data.

## Scenario catalogue

The "Current prerequisite" column records the original 2026-12-01 gap analysis.
The 2026-12-06 local execution record below is authoritative for executed
status.

| ID | Scenario | Assertions | Current prerequisite |
|---|---|---|---|
| `E2E-AUTH-001` | Unauthenticated visitor opens `/` | Sign-in state is shown; no account/organisation sentinel data; `/api/v1/auth/session` reports unauthenticated; no session cookie is set by the page. | Harness plus fixture environment. |
| `E2E-AUTH-002` | Successful OIDC login for `E2E-USER-ACTIVE` | Browser follows start -> stub authorize -> callback -> safe local `/`; authenticated workspace appears; organisation `E2E-ORG-A` is shown; no token or code is stored in `localStorage`/`sessionStorage`; cookie is `HttpOnly`, `SameSite=Lax`, `Path=/`, host-only, and `Secure` in secure environments. | OIDC fixture and seeded membership. |
| `E2E-AUTH-003` | Callback failure modes | Denied authorization, invalid state, replayed state, invalid nonce, wrong issuer/audience, expired token and token-endpoint failure all lead to the generic failure state; no session cookie and no protected data. | OIDC fixture failure modes and API. |
| `E2E-SESSION-001` | Session retrieval and expiry | The workspace reflects authenticated session; after the fixture expires/revokes the session, the next protected request returns the sign-in/expired state and no protected data. | Expiry fixture; renewal route now exists locally. |
| `E2E-SESSION-002` | Rotation and old-session replay | If `/api/v1/auth/renew` is approved, a rotation produces a new cookie; the old cookie is rejected; concurrent rotation has one winner. | Implemented locally; see the execution record. |
| `E2E-SESSION-003` | Logout and back-button replay | Logout clears the cookie, shows the signed-out state, and browser back/refresh does not restore protected data or a valid session. | Current logout route plus harness. |
| `E2E-SESSION-004` | Disabled account/inactive membership during a session | Next protected request is denied; no protected data is shown; signed-in state is cleared or replaced by a denied/expired state. | Fixture and protected route. |
| `E2E-TENANT-001` | No-membership user | Signed-in UI shows the no-organisation state; no `E2E-ORG-A`/`E2E-ORG-B` data appears. | Current `/` empty state plus fixture. |
| `E2E-TENANT-002` | Forged organisation selector | A browser request with a foreign organisation ID is denied; foreign sentinel data is unchanged; no tenant context is established from the selector. | Tenant route implemented locally; see the execution record. |
| `E2E-TENANT-003` | Own tenant versus foreign tenant | Authorized user sees only own sentinel data; a separate request for the other tenant is denied and does not change foreign data. | Tenant route implemented locally; see the execution record. |
| `E2E-CSRF-001` | Missing/wrong CSRF and Origin on logout | Request is rejected without state change; a valid token plus exact trusted Origin succeeds. | Harness plus current logout route. |
| `E2E-ERROR-001` | API unavailable | Workspace shows a non-sensitive service-unavailable state with retry; no protected data; recovery reload works. | Harness plus controllable API process. |
| `E2E-ERROR-002` | Database unavailable | Readiness/session-dependent UI fails safely; no secrets or stack traces; recovery is observable. | Controllable database and API. |
| `E2E-PROXY-001` | Proxy header/cookie behavior | A proxied `Set-Cookie` keeps its attributes; spoofed identity headers do not reach upstream; only allowlisted paths are forwarded; direct API call without a cookie is denied. | Harness; browser-level header observation. |
| `E2E-PROXY-002` | Authenticated write through local Nginx | A public-Origin write traverses Nginx, Next.js and FastAPI (`201`) and appears in the UI; the session cookie survives with its attributes; foreign, missing, internal-bind and forwarded-header-spoofed origins and a cross-site `Sec-Fetch-Site` are rejected; security headers are present and the Nginx version is not advertised. | Nginx image, TLS certificate, production Next.js server and disposable stack. |
| `E2E-PROXY-003` | Multiple `Set-Cookie` forwarding | Zero, one and two simultaneous `Set-Cookie` headers are forwarded independently: no comma-joining, dropping or attribute bleed; paths, `Max-Age`, comma-bearing `Expires`, `HttpOnly` and `SameSite` survive; no CORS or authentication header leakage. | Implemented 2026-12-09; see execution record. |
| `E2E-A11Y-001` | Keyboard and semantic states | Sign-in, loading, empty, error, denied and signed-in states are reachable by keyboard and expose appropriate roles/labels. | Harness plus review criteria. |
| `E2E-INV-001` | Inventory unauthenticated state | Sign-in prompt; no site/asset data. | S3.4 UI implemented locally. |
| `E2E-INV-002` | Inventory no-membership and forged selector | Denied state; no protected data; foreign selector rejected. | S3.4 UI implemented locally. |
| `E2E-INV-003` | Viewer read-only inventory | Lists visible; create/edit/archive controls absent or disabled; no mutation. | S3.4 UI implemented locally. |
| `E2E-INV-004` | Member asset write, site manage denied | Member can create/edit assets; site create/manage and archive/restore denied. | S3.4 UI implemented locally. |
| `E2E-INV-005` | Admin full inventory lifecycle | Create/edit/archive/restore sites and assets succeed with server confirmation. | S3.4 UI implemented locally. |
| `E2E-INV-006` | Site archive with active assets | `SITE_HAS_ACTIVE_ASSETS` shown in context; nothing archived. | S3.4 UI implemented locally. |
| `E2E-INV-007` | Archived records read-only, explicit restore | Archived records reject edits; restore works; no hard delete. | S3.4 UI implemented locally. |
| `E2E-INV-008` | Inventory validation and duplicates | Field-level errors and duplicate-name errors shown in context. | S3.4 UI implemented locally. |
| `E2E-INV-009` | Site pagination | Next/Previous scoped to the Sites panel; page advances. | S3.4 UI implemented locally. |
| `E2E-INV-010` | Inventory keyboard/accessibility | Tabs and controls keyboard operable; axe serious/critical clean. | S3.4 UI implemented locally. |
| `E2E-INV-011` | Inventory CSRF/Origin | Unsafe requests without Origin/CSRF rejected; valid token accepted. | S3.4 UI implemented locally. |
| `E2E-INV-012` | Owner full inventory management | Owner can create/archive/restore sites and assets. | S3.4 UI implemented locally. |
| `E2E-INV-013` | Mobile inventory layout/a11y | 390x844: no horizontal overflow; axe clean on sites/form/assets. | S3.4 UI implemented locally. |

The inventory catalogue defines 13 IDs (`E2E-INV-001` to `E2E-INV-013`).
`E2E-INV-002` executes two browser cases (no-membership and forged selector), so
the run reports 14 inventory tests. The manual
[S3.4 acceptance guide](S3.4-MANUAL-ACCEPTANCE-TEST-GUIDE.md) adds 15 operator
scenarios; it is exploratory evidence only and does not replace these automated
scenarios.

### Local execution record (2026-12-06)

- **Command:** `powershell -ExecutionPolicy Bypass -File scripts/e2e/run-e2e.ps1`
  provisions the disposable stack, runs `npx playwright test` from `apps/web`
  with `OPSPILOT_API_BASE_URL=http://localhost:8010`,
  `OPSPILOT_OIDC_ISSUER=http://localhost:9000` and
  `E2E_DB_CONTAINER=opspilot-e2e-db`, then removes the resources.
- **Environment:** Windows host, Playwright `1.65.2`/Chromium headless, Next dev,
  disposable PostgreSQL 16, FastAPI and the OIDC stub in one container. The
  runner uses a pinned `ghcr.io/astral-sh/uv:python3.13-bookworm-slim` image and
  real database readiness queries.
- **Result:** `43 passed` (29 auth/tenant + 14 inventory) on 2026-12-06.
  `E2E-ERROR-002` passed in `20.7s`: readiness returned `503`, the session lookup
  returned a safe `503` without credential/traceback leakage, the page showed
  "Service temporarily unavailable", and recovery succeeded after the database
  restarted.
- **Defect found and fixed:** `E2E-SESSION-004` initially failed under Playwright
  strict mode because Next.js also renders a `role="alert"` route announcer. The
  locator is now scoped to the sign-in alert; the product message already warned
  that the account may be disabled or unprovisioned.
- **Evidence status:** committed on `release/0.2a-verification` and CI-verified
  by run `47622254409` (`43 passed (1.9m)`, 2m50s job). Raw traces remain under the
  gitignored `apps/web/test-results/` and `apps/web/playwright-report/`; the CI
  job uploads them as a seven-day artefact. Five reviewed screenshots are
  retained under `docs/quality/evidence/s3.4/`. Raw traces are not release
  evidence until sanitized and accepted by QA.

### Set-Cookie forwarding execution record (2026-12-09)

- **Command:** `powershell -ExecutionPolicy Bypass -File scripts/e2e/run-e2e.ps1`
  for the browser suite, then `npx playwright test --config
  playwright.unit.config.ts` from `apps/web` for the browser-free integration
  matrix.
- **Scope:** `E2E-PROXY-003` walks the real Next.js proxy and FastAPI through
  OIDC start -> stub authorize -> callback with redirects disabled, so each
  response's raw headers are inspected. `route.unit.spec.ts` calls the exported
  route handler against a stubbed upstream response.
- **Result:** browser suite `45 passed, 1 skipped` in 2.9 minutes (the skip is
  the Nginx-only `E2E-PROXY-002`); both `E2E-PROXY-003` cases passed (324 ms and
  303 ms). Frontend unit suite `17 passed`, including four new proxy
  `Set-Cookie` cases.
- **What it proves:** the OIDC callback response carries the new session cookie
  and the binding-clearing cookie as two separate headers. Their paths, `Max-Age`,
  comma-bearing `Expires`, `HttpOnly` and `SameSite` attributes survive without
  comma-joining or cross-cookie bleed; a single-cookie response and a response
  with no `Set-Cookie` are forwarded correctly; and only allowlisted upstream
  headers are copied.
- **Limitation:** the local HTTP stack sets `SESSION_COOKIE_SECURE=false`, so
  `Secure` is not present on these wire-level cookies. Preservation of `Secure`
  is covered by the route-handler integration suite, which uses a synthetic
  upstream. CI run
  [`48270423502`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48270423502)
  on `1849319` passed Backend, Frontend (including the unit matrix) and Browser
  E2E; independent QA review remains open.

### Nginx reverse-proxy execution record (2026-12-09)

- **Command:** `bash scripts/ci/run-nginx-e2e.sh` (the same script the
  `Nginx E2E checks` CI job runs).
- **Environment:** disposable PostgreSQL 16 container, FastAPI and the
  deterministic OIDC stub on loopback, a production `next start` server, the
  reviewed Nginx image with a generated local self-signed certificate, and
  Playwright `1.65.2`/Chromium. `SESSION_COOKIE_SECURE=true`, so the session
  cookie is `Secure` on the HTTPS wire.
- **Preconditions and configuration checks:** the rendered template passes
  `nginx -t`; the same check fails visibly when a required certificate is
  missing; HTTP `/nginx-health` returns `200` and `/` returns `308` to HTTPS;
  HTTPS health and `/api/v1/health/ready` return `200`; the baseline security
  headers are present and `Server` advertises no version.
- **Result:** `E2E-PROXY-002` `1 passed (4.6s)`. The test creates a site through
  Nginx with the public `Origin` (`201`), confirms the proxy-backed UI shows it,
  confirms the session cookie survives (`HttpOnly`, `Secure`, `SameSite=Lax`,
  `Path=/`), and confirms foreign, missing, internal-bind and
  forwarded-header-spoofed origins and a cross-site `Sec-Fetch-Site` all return
  `403`. No `access-control-allow-origin`, `authorization` or
  `www-authenticate` header leaks. The script inspects Playwright's JSON result
  and fails unless exactly one test is `expected` and none are `skipped`, so a
  skipped proxy test cannot pass the gate.
- **CI evidence:** run
  [`48281286191`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48281286191)
  on `2041b2a` passed `Backend checks`, `Frontend checks`, `Browser E2E checks`
  and `Nginx E2E checks` (1m35s), including the run step and artifact upload.
- **Fail-closed configuration:** separate Nginx-fronted Next servers started
  with a missing (empty) and a malformed (path-bearing) `OPSPILOT_PUBLIC_ORIGIN`
  both returned `503 {"code":"ORIGIN_NOT_CONFIGURED"}` for an unsafe request.
- **Limitation:** the certificate is local-only and the environment is
  synthetic. This is development evidence; production TLS, DNS, hosting and
  independent Security/Operations review remain open.

| ID | Local status | Notes |
|---|---|---|
| `E2E-AUTH-001` | `PASS` | Sign-in state, no protected data, no cookie. |
| `E2E-AUTH-002` | `PASS` | Active login; host-only `HttpOnly`/`SameSite=Lax`/`Path=/` cookie; no web storage. |
| `E2E-AUTH-003` | `PASS` | `deny`, `bad_state`, `bad_nonce`, `bad_issuer`, `bad_audience`, `expired`, `token_error`, invalid state and replayed state. |
| `E2E-SESSION-001` | `PASS` | Expiry returns the signed-out state; logout is idempotent at the API boundary. |
| `E2E-SESSION-002` | `PASS` | Rotation issues a new cookie and rejects the old one; concurrent rotation is covered by API/database tests. |
| `E2E-SESSION-003` | `PASS` | Logout clears the session; back/refresh does not restore it. |
| `E2E-SESSION-004` | `PASS` | Disabled account denied mid-session and at login; the login alert locator was corrected after a strict-mode collision with the Next.js announcer. |
| `E2E-TENANT-001` | `PASS` | No-membership user sees no organisation data; tenant route returns `403`. |
| `E2E-TENANT-002` | `PASS` | Forged organisation selector denied without foreign data. |
| `E2E-TENANT-003` | `PASS` | Member sees own tenant only; viewer receives read-only permissions. |
| `E2E-CSRF-001` | `PASS` | Missing/wrong CSRF and wrong Origin rejected; valid token accepted. |
| `E2E-ERROR-001` | `PASS` | Session-lookup failure simulated at the browser boundary shows a safe retry state. Not a full API-process outage test. |
| `E2E-ERROR-002` | `PASS` | Database stopped mid-session: readiness/session `503` without secrets or traces, safe UI, recovery after restart. |
| `E2E-PROXY-001` | `PASS` | Direct denial, allowlist rejection, spoofed identity headers ignored, single `Set-Cookie` preserved, no permissive CORS header. |
| `E2E-PROXY-002` | `PASS (LOCAL + CI)` | Authenticated `201` write through Nginx and the signed-in UI; session cookie attributes preserved; foreign, missing, internal-bind, forwarded-header-spoofed and cross-site-fetch origins `403`; security headers present; missing/malformed `OPSPILOT_PUBLIC_ORIGIN` returns `503 ORIGIN_NOT_CONFIGURED`; a skipped test fails the gate. CI run `48281286191` on `2041b2a` passed; Security/Operations review open. |
| `E2E-PROXY-003` | `PASS` | Two cookies on the real OIDC callback (session plus binding clear) stay separate; the comma-bearing `Expires` survives; one-cookie and no-cookie responses behave correctly; the response-header allowlist holds. Local 2026-12-09; CI run `48270423502` on `1849319` passed. QA review pending. |
| `E2E-A11Y-001` | `PASS` | axe serious/critical checks across sign-in, authenticated and empty states, plus keyboard operation. The run found a real colour-contrast defect, which was fixed. |
| `E2E-INV-001` | `PASS` | Inventory sign-in prompt; no protected data. |
| `E2E-INV-002` | `PASS` | No-membership and forged-selector denied without data. |
| `E2E-INV-003` | `PASS` | Viewer read-only; no mutation controls. |
| `E2E-INV-004` | `PASS` | Member writes assets; site management denied. |
| `E2E-INV-005` | `PASS` | Admin full site/asset lifecycle. |
| `E2E-INV-006` | `PASS` | Active-asset archive blocked with in-context error. |
| `E2E-INV-007` | `PASS` | Archived records read-only; explicit restore. |
| `E2E-INV-008` | `PASS` | Validation and duplicate errors in context. |
| `E2E-INV-009` | `PASS` | Site pagination advances without dev-overlay collision. |
| `E2E-INV-010` | `PASS` | Tabs keyboard operable; axe clean. |
| `E2E-INV-011` | `PASS` | Origin/CSRF enforced on unsafe inventory requests. |
| `E2E-INV-012` | `PASS` | Owner full inventory management. |
| `E2E-INV-013` | `PASS` | 390x844 mobile layout; no overflow; axe clean. |

The acceptance matrix in [QA-001](QA-001-test-strategy.md) remains authoritative
for exact status codes and headers. This plan supplies the browser execution
shape; it does not relax those assertions.

## Evidence requirements

Every executed scenario records:

- test ID and fixture IDs;
- test command and runner version;
- commit SHA and environment description;
- browser/version and viewport;
- sanitized evidence path (trace, screenshot or log);
- observed result: `PASS`, `FAIL`, `BLOCKED` or `NOT VERIFIED`;
- defect/issue reference for a failure.

Store sanitized artifacts under a dated path such as
`docs/quality/evidence/e2e/2026-12-03/` only after a run. Do not create empty
evidence directories and do not commit cookies, tokens, authorization codes,
session IDs, full claims, passwords or real personal data. Screenshots must be
reviewed and redacted before retention.

The 2026-12-06 run retained five reviewed screenshots under
`docs/quality/evidence/s3.4/` but did not commit raw traces. The sanitized
artifact gap for full release evidence remains open until QA accepts it.

## CI browser and Nginx jobs

The `.github/workflows/ci.yml` workflow runs two stack-level jobs:

- `Browser E2E checks` starts a disposable `postgres:16-alpine` container with a
  fixed name, provisions roles, applies migrations `0001`-`0006`, and seeds only
  synthetic fixtures. It starts the deterministic OIDC stub and FastAPI on
  loopback, runs the same Playwright suite through Next dev on `:3000`, and
  uploads `apps/web/test-results` for seven days. Run `47622254409` on
  `3860273` executed it.
- `Nginx E2E checks` runs `scripts/ci/run-nginx-e2e.sh`. The script builds the
  reviewed Nginx image, validates the rendered configuration (including a
  deliberate negative check), starts a production Next.js server, starts
  Nginx-fronted servers with missing and malformed public-origin configuration,
  and runs `E2E-PROXY-002` through Nginx. It parses Playwright's JSON result and
  fails if the test was skipped. CI run `48281286191` on `2041b2a` passed this
  job in 1m35s.

Both jobs are CI execution evidence only. They do not satisfy independent
Security/Operations or QA review and do not change Release 0.2A **NOT READY**.

## Execution sequence

1. `[x]` Approve the tooling/dependency change and test-only OIDC fixture design.
2. `[x]` Implement the fixture and database seed/cleanup with synthetic data.
3. `[x]` Add browser tests for the currently available flows.
4. `[x]` Add rotation tests after the `/auth/renew` route was implemented.
5. `[x]` Add operational-route tests after the tenant-scoped route was
   implemented.
6. `[x]` Add Inventory Core web scenarios (`E2E-INV-001` to `E2E-INV-013`,
   including owner and mobile a11y) after S3.4 was implemented.
7. `[~]` Run the suite for determinism and retain reviewed screenshots (done);
   full sanitized evidence retention and independent QA review remain
   outstanding.
8. `[x]` CI browser job: added to the workflow on 2026-12-06 and executed by run
   `47622254409` on `3860273`.
9. `[x]` Nginx CI job: added on 2026-12-09; run `48281286191` on `2041b2a`
   executed and passed it. Independent Security/Operations review remains open.

## Exit criteria

The browser gate can be marked `PASS` only when:

- all required Must scenarios have executed `PASS` evidence;
- every `BLOCKED`/`NOT VERIFIED` row is either cleared or explicitly accepted by
  the accountable authority;
- no test depends on a real or production identity provider;
- evidence is sanitized and linked;
- QA has independently reviewed the run and recorded its disposition;
- the gate reconciliation has been updated with the new evidence.

Until then, the browser gate remains **BLOCKED**.
