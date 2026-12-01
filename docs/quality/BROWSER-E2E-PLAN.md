# Browser E2E plan

- **Status:** `PROPOSED`. No browser E2E runner, deterministic identity fixture or
  executed browser evidence exists.
- **Date:** 2026-12-01
- **Release effect:** The browser gate remains **BLOCKED / NOT EXECUTED**.
  This plan does not satisfy `WEB-01`, `WEB-02`, `PCP-WEB-01` or `PCP-WEB-02`,
  and it does not change **Release 0.2A NOT READY**.

## Why this is a gate

Source checks, `next build`, HTTP `200` on a proxy endpoint, curl and API tests
do not prove browser behaviour. A browser gate requires an executed browser test
that records the fixture, command, environment and sanitized evidence. A
blocked or unverified test can never be summarised as passing.

The current repository has a Next.js workspace that calls `/api/v1/auth/session`,
`/api/v1/me/organisations` and `/api/v1/auth/logout`, plus a same-origin proxy.
It does not yet have a protected operational route, a browser test harness or a
real identity provider. The plan below is therefore a target plan, with
prerequisites called out honestly.

## Recommended tooling

**Recommendation: Playwright with Chromium only for the first gate.** Reasons:

- It drives a real browser and real cookies through the same-origin Next.js
  route.
- It can assert redirects, request headers, response headers, storage and
  accessibility-oriented roles.
- It works headless on Linux CI after the harness is deliberately added.
- It can capture traces/screenshots, which must be sanitized before retention.

This is a recommendation, not an adopted dependency. Adding Playwright changes
`apps/web/package.json`, the lockfile and CI; it requires review and is outside
this documentation/CI task.

Alternative: a manual browser checklist may produce useful exploratory notes,
but it is not a substitute for repeatable release-gate evidence.

## Deterministic identity provider

Do not use a real provider for the gate. Build a test-only OIDC fixture with the
following properties:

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

The API must point at this issuer with local-only secrets. The web app must use
`OIDC_ISSUER`/`OPSPILOT_OIDC_ISSUER` consistent with the fixture. Local HTTP
login requires `SESSION_COOKIE_SECURE=false`; that setting must never be used
outside local/test environments.

## Test environment

| Component | Requirement |
|---|---|
| Database | Disposable PostgreSQL 16 with roles and migrations `0001`-`0004`; no persistent volume and no production data. |
| API | Local FastAPI process or test container with synthetic settings and the test issuer. |
| Web | Next.js production build or dev server on a fixed loopback port, with the same-origin proxy target set. |
| Identity | Deterministic OIDC fixture described above. |
| Fixtures | Seeded via SQL or a test-only setup script; no debug route in the production API. |
| Isolation | Unique database/schema per run, unique synthetic users/organisations, cleanup in a finalizer. |
| Network | No real provider or external identity dependency. |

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

The exact fixture IDs must be stable in the test implementation. Do not seed
rows with real names or customer data.

## Scenario catalogue

All rows are **NOT EXECUTED** unless a later evidence record says otherwise. The
"Current prerequisite" column identifies what is missing today.

| ID | Scenario | Assertions | Current prerequisite |
|---|---|---|---|
| `E2E-AUTH-001` | Unauthenticated visitor opens `/` | Sign-in state is shown; no account/organisation sentinel data; `/api/v1/auth/session` reports unauthenticated; no session cookie is set by the page. | Harness plus fixture environment. |
| `E2E-AUTH-002` | Successful OIDC login for `E2E-USER-ACTIVE` | Browser follows start -> stub authorize -> callback -> safe local `/`; authenticated workspace appears; organisation `E2E-ORG-A` is shown; no token or code is stored in `localStorage`/`sessionStorage`; cookie is `HttpOnly`, `SameSite=Lax`, `Path=/`, host-only, and `Secure` in secure environments. | OIDC fixture and seeded membership. |
| `E2E-AUTH-003` | Callback failure modes | Denied authorization, invalid state, replayed state, invalid nonce, wrong issuer/audience, expired token and token-endpoint failure all lead to the generic failure state; no session cookie and no protected data. | OIDC fixture failure modes and API. |
| `E2E-SESSION-001` | Session retrieval and expiry | The workspace reflects authenticated session; after the fixture expires/revokes the session, the next protected request returns the sign-in/expired state and no protected data. | Expiry fixture; no renewal route is currently implemented. |
| `E2E-SESSION-002` | Rotation and old-session replay | If `/api/v1/auth/renew` is approved, a rotation produces a new cookie; the old cookie is rejected; concurrent rotation has one winner. | **NOT IMPLEMENTED**: no renewal route. This row remains blocked. |
| `E2E-SESSION-003` | Logout and back-button replay | Logout clears the cookie, shows the signed-out state, and browser back/refresh does not restore protected data or a valid session. | Current logout route plus harness. |
| `E2E-SESSION-004` | Disabled account/inactive membership during a session | Next protected request is denied; no protected data is shown; signed-in state is cleared or replaced by a denied/expired state. | Fixture and protected route. |
| `E2E-TENANT-001` | No-membership user | Signed-in UI shows the no-organisation state; no `E2E-ORG-A`/`E2E-ORG-B` data appears. | Current `/` empty state plus fixture. |
| `E2E-TENANT-002` | Forged organisation selector | A browser request with a foreign organisation ID is denied; foreign sentinel data is unchanged; no tenant context is established from the selector. | A protected operational route, not present today. |
| `E2E-TENANT-003` | Own tenant versus foreign tenant | Authorized user sees only own sentinel data; a separate request for the other tenant is denied and does not change foreign data. | Inventory/protected route, not present today. |
| `E2E-CSRF-001` | Missing/wrong CSRF and Origin on logout | Request is rejected without state change; a valid token plus exact trusted Origin succeeds. | Harness plus current logout route. |
| `E2E-ERROR-001` | API unavailable | Workspace shows a non-sensitive service-unavailable state with retry; no protected data; recovery reload works. | Harness plus controllable API process. |
| `E2E-ERROR-002` | Database unavailable | Readiness/session-dependent UI fails safely; no secrets or stack traces; recovery is observable. | Controllable database and API. |
| `E2E-PROXY-001` | Proxy header/cookie behavior | Two `Set-Cookie` headers remain separate; spoofed identity headers do not reach upstream; only allowlisted paths are forwarded; direct API call without a cookie is denied. | Harness; browser-level header observation. |
| `E2E-A11Y-001` | Keyboard and semantic states | Sign-in, loading, empty, error, denied and signed-in states are reachable by keyboard and expose appropriate roles/labels. | Harness plus review criteria. |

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
`docs/quality/evidence/e2e/2026-12-01/` only after a run. Do not create empty
evidence directories and do not commit cookies, tokens, authorization codes,
session IDs, full claims, passwords or real personal data. Screenshots must be
reviewed and redacted before retention.

## Execution sequence

1. Approve the tooling/dependency change and test-only OIDC fixture design.
2. Implement the fixture and database seed/cleanup with synthetic data.
3. Add browser tests for the currently available flows (`E2E-AUTH-001`,
   `E2E-AUTH-002`, `E2E-AUTH-003`, `E2E-SESSION-003`, `E2E-TENANT-001`,
   `E2E-CSRF-001`, `E2E-ERROR-001`).
4. Add rotation only after an approved `/auth/renew` route exists; keep
   `E2E-SESSION-002` blocked until then.
5. Add operational-route tests only after a reviewed tenant-scoped route exists.
6. Run the suite twice to check determinism, record evidence, then have QA review
   the artifacts.
7. Only then consider a CI browser job. CI execution is not part of the initial
   CI foundation.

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
