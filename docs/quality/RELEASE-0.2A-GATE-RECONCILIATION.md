# Release 0.2A gate reconciliation

> **Historical Release 0.2A gate record.** Its status and test totals belong to the earlier release review. It is not the current MVP 3 acceptance or production verdict. See [current quality index](README.md) and [MVP 3 acceptance report](MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md).

- **Status:** Current reconciliation record. **Release 0.2A remains NOT READY.**
- **Date:** 2026-12-10 (original reconciliation 2026-12-01; WEB-01, SEC-01 and
  SEC-02 addenda 2026-12-08; dependency audit addendum 2026-12-09; release-control
  addendum 2026-12-10).
- **Baseline commit:** `38602735214178c83a20130b75cc9d012c7bdadc` (2026-12-06) on
  branch `release/0.2a-verification`, ahead of `origin/main`. The WEB-01 addendum
  is committed at `98bcee1`; the SEC-01 implementation is committed at `3a2af77`;
  the SEC-02 implementation is committed at `52cb553`, with CI run
  [`48066871011`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48066871011).
  The SEC-02 evidence documentation is committed at `b0b091a`, with CI run
  [`48067488238`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48067488238).
- **Baseline state:** The Inventory Core API/UI, migrations `0001`-`0006`, the
  local Nginx foundation, the browser harness and the documentation are committed
  on the release branch. PR [#1](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/pull/1)
  is open, **draft**, mergeable, and targets `main`; it has not been merged and
  must stay draft.
- **Scope of this reconciliation:** source and document inspection, the local
  execution records of 2026-12-03, 2026-12-06, 2026-12-07 and 2026-12-08, and
  GitHub Actions run [`48005416371`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48005416371)
  for `98bcee1` and run [`48013688271`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48013688271)
  for `3a2af77`. Those runs are CI evidence for their commits; they are not
  independent review or release approval.

## Bottom line

Two statements must be retained together:

1. An independent dynamic audit at `ba3f198` concluded **ACCEPT WITH CONDITIONS
   for non-production implementation**. That finding is implementation evidence
   and conditional risk acceptance. It is not a release approval.
2. The project release gate remains **NOT READY**. Protected-route activation,
   Release 0.2A acceptance and production use are not approved.

These are not contradictory. The first is a bounded, non-production
implementation disposition. The second is the release authority's current
readiness verdict. Neither statement overwrites the other.

## Preserved authorities

| Authority | Record | What it does and does not mean |
|---|---|---|
| Managing Director (MD) | R0.1 release declaration and R0.2A non-production risk acceptance in [SEC-001](../security/SEC-001-tenant-guc-residual-risk.md) | The MD retains final release authority. The accepted tenant-GUC residual is scoped to non-production and is not production acceptance. |
| Independent dynamic audit | `ACCEPT WITH CONDITIONS for non-production` at `ba3f198` | Conditions are mandatory. The audit does not approve release, production, browser E2E, or independent specialist review closure. |
| QA-001 | [QA-001](QA-001-test-strategy.md) | R0.1 QA remains OPEN / NOT APPROVED; R0.2A remains NOT READY. Historical executed checks are implementation evidence only. |
| Architecture closure | [Release 0.2A architecture closure](../architecture/RELEASE-0.2A-ARCHITECTURE-CLOSURE.md) | Design and required controls. Its dated body contains historical snapshots; the current status is not cleared by document completion. |
| Security package | [Security review package](../security/SECURITY-REVIEW-PACKAGE-R0.2A.md) | Prepared for independent review. It is not a security approval. |
| Repository inspection | This document and source inspection on 2026-12-08 | Establishes file/route/command presence and absence. It does not establish runtime correctness or security acceptance. |

## Current gate register

Status values are intentionally strict:

- `VERIFIED` - executed evidence exists for the stated scope and date.
- `HISTORICAL EVIDENCE` - previously reported executed evidence, not rerun by
  this task, and not independently revalidated here.
- `CI EVIDENCE` - executed by a recorded GitHub Actions run for the stated
  commit; independent review may still be outstanding.
- `LOCAL EVIDENCE / UNCOMMITTED` - executed locally against uncommitted work; not
  yet CI evidence for a reviewed commit.
- `LOCAL EVIDENCE / CI PENDING` - executed locally against the worktree that
  carries this addendum; the CI run for that commit is not yet recorded.
- `IMPLEMENTED / UNVERIFIED` - source exists, but the required end-to-end or
  independent evidence does not.
- `NOT IMPLEMENTED` - the required capability is absent from the inspected
  source.
- `BLOCKED` - execution cannot proceed until a prerequisite is supplied.
- `OPEN` - evidence or a decision is still outstanding.

| ID | Gate | Current status | Evidence / gap | Required to clear |
|---|---|---|---|---|
| G-01 | Base commit and worktree integrity | **VERIFIED at `48ddd29` (RUN 48858535393); earlier evidence at `25063da` retained** | At the start of the 2026-12-11 continuation, HEAD is `ae334b2` (`ci: fetch full history for the whitespace gate`), in parity with `origin/release/0.2a-verification`; the earlier addendum commits `256b625` and `9d08910` are also pushed. `main` is `bfedb22` and untouched; tag `v0.1.0` present. PR #1 is open, draft and must stay unmerged. CI run [`48340768503`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48340768503) on the earlier `06967af` passed four jobs; run `48534242970` on `ae334b2` failed the backup/restore and Playwright-install steps, which the worktree now fixes. Run [`48832809456`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48832809456) on `25063da` then passed all four jobs (Backend, Frontend, Nginx, Browser). The FCC multi-agent review follow-up commits after `25063da` (`0650abd`, `9508596`, `90bd2bf`, `28b3456`) initially failed run `48845344839` at `28b3456` (restore-drill shell quoting; Nginx Chromium apt install); the repair commits `17c6e35` and `48ddd29` then passed run [`48858535393`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48858535393) on `48ddd29` with all four jobs green. This documentation commit itself requires its own run on its exact HEAD. | Record each new commit's own CI run. Any later status must cite the exact commit under review. |
| G-02 | Non-production implementation disposition | **ACCEPT WITH CONDITIONS, NON-PRODUCTION** | Independent dynamic audit at `ba3f198`. Conditions remain outstanding. | Explicit disposition of every audit condition by the accountable authority. |
| G-03 | Backend unit/API/contract suite | **CI EVIDENCE + LOCAL EVIDENCE / REVIEW OPEN** | CI run `47622254409` on `3860273`: default suite `118 passed, 43 skipped, 1 warning in 4.19s` (the skips are the opt-in database suites, which run later in the same job). Fresh local Windows run on 2026-12-06: `118 passed, 43 skipped` in 15.51s. | Independent QA review of the CI log. A new commit requires a new run. |
| G-04 | Identity/session PostgreSQL suite | **CI EVIDENCE + LOCAL EVIDENCE / REVIEW OPEN** | CI run `47622254409` on `3860273` ran `tests/test_identity_database.py` without skips inside the combined database step (`43 passed in 25.23s` for RLS + identity + inventory). Fresh local run on 2026-12-07 against a disposable PostgreSQL 16: same three suites `43 passed in 75.48s` (6 RLS + 32 identity + 5 inventory). | Independent review of fixtures and assertions. A new commit requires a new run. |
| G-05 | Tenant RLS PostgreSQL suite | **CI EVIDENCE + LOCAL EVIDENCE / REVIEW OPEN** | CI run `47622254409` on `3860273` ran the tenant RLS suite without skips (combined step `43 passed in 25.23s`). Fresh local run on 2026-12-07 as `opspilot_app` after migration `0005`: 6 RLS tests passed in the combined `43 passed` run. | Catalog/ACL verification by the Database reviewer (G-14). |
| G-06 | CI workflow | **CI VERIFIED AT `48ddd29` (RUN 48858535393); EARLIER EVIDENCE AT `25063da` RETAINED; BRANCH PROTECTION OPEN** | Run [`47622254409`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/47622254409) on `3860273` and run [`48340768503`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48340768503) on `06967af` passed all jobs. The workflow now also runs on `release/**` pushes and `workflow_dispatch`, checks committed whitespace, applies migrations through `scripts/db/apply-migrations.sh` with `--check`, runs the backup/restore drill, runs both `npm audit` modes and asserts the Nginx request-ID and OIDC-start rate-limit paths. Run [`48832809456`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48832809456) on `25063da` passed all four jobs including those release controls (G-26 to G-31); the hardening commits after `25063da` subsequently passed run [`48858535393`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48858535393) on `48ddd29` (all four jobs, including the repaired restore drill, the no-skips database suites, the Nginx Chromium install after disabling the runner's unrelated Microsoft apt source, and the browser not-flaky assertion). | Configure required checks, branch protection and review policy in GitHub; record each new commit's run. |
| G-07 | Session rotation exposed through API | **COMMITTED + CI EVIDENCE / REVIEW OPEN** | `POST /api/v1/auth/renew` is committed with session, Origin and session-bound CSRF checks; API tests cover rotation, old-session replay, old-CSRF invalidation and CSRF rejection. Browser `E2E-SESSION-002` passed in CI run `47622254409`; the disposable PostgreSQL rotation test passed locally on 2026-12-07. | Route-register review and independent Backend/API review. |
| G-08 | `authorize_organisation()` wired to an operational route | **COMMITTED + CI EVIDENCE / REVIEW OPEN** | `GET /api/v1/organisations/{organisation_id}/inventory/access` calls `authorize_organisation()` with `inventory.read`, sets transaction-local tenant context from the membership row and queries the organisation under RLS. API tests cover allowed roles, missing/inactive membership, unknown role, foreign selector and database failure; browser `E2E-TENANT-002`/`003` passed in CI run `47622254409`. | Independent Backend/API and Database review. |
| G-09 | Complete route-to-permission and QA trace register | **COMMITTED + CI EVIDENCE / PENDING REVIEW** | [ROUTE-PERMISSION-REGISTER.md](ROUTE-PERMISSION-REGISTER.md) maps the committed surface, including anonymous, session, tenant, proxy and inventory web routes, and cites the 2026-12-06 local and CI browser evidence. | Independent QA review. |
| G-10 | Browser E2E | **COMMITTED + CI EVIDENCE; QA REVIEW OPEN** | Playwright `1.65.2`/Chromium harness, deterministic OIDC stub and synthetic fixtures are committed. CI run `47622254409` on `3860273` executed `43 passed (1.9m)` in a 2m50s job (29 auth/tenant + 14 inventory, including owner and mobile a11y). `E2E-ERROR-002` (database outage) passed in 4.9s in CI and 20.7s locally. Five reviewed screenshots are retained under `docs/quality/evidence/s3.4/`; raw traces are not release evidence. Local rerun on 2026-12-08 after the WEB-01 origin-policy change: `43 passed, 1 skipped` (the Nginx-only `E2E-PROXY-002`). | A sanitized evidence-retention decision and independent QA acceptance. |
| G-11 | Browser/proxy cookie and header preservation | **COMMITTED + CI EVIDENCE; QA REVIEW OPEN** | `E2E-PROXY-003` drives the real Next.js proxy against FastAPI with redirects disabled through OIDC start -> stub authorize -> callback. The callback response carries two independent `Set-Cookie` headers: the new session cookie (`Path=/`, `HttpOnly`, `SameSite=Lax`) and the binding-clearing cookie (`Path=/api/v1/auth/oidc`, `Max-Age=0`, comma-bearing `Expires`, `HttpOnly`, `SameSite=Lax`). The test proves neither header is comma-joined, dropped or attribute-bled, and that no `access-control-allow-origin`, `authorization` or `www-authenticate` header or body content leaks. The same group covers a single cookie on `auth/oidc/start` and no cookie on an anonymous `auth/session` response. A route-handler integration suite adds three simultaneous cookies with different paths, expiry and security attributes (including `Secure`), exact byte preservation, single-cookie, no-cookie and response-header allowlist cases. The frontend CI job now runs the unit suite. CI run [`48270423502`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48270423502) on `1849319` passed Backend, Frontend (including the unit matrix) and Browser E2E. | Independent QA review of the multiple-cookie evidence. |
| G-12 | Live/production identity provider | **NOT IMPLEMENTED** | No real identity provider is selected or configured. Unit evidence uses an in-process controlled issuer. | Approved provider, region, DPA/data handling, budget and production configuration; independent verification. |
| G-13 | Independent Security review of current implementation | **OPEN** | Security review package is prepared; no approval recorded. | Fresh independent review verdict with findings dispositioned. |
| G-14 | Independent Database review of SQL, ACLs and RLS | **OPEN** | Tests exist; no fresh approval of effective grants, function ownership and policy composition recorded. Migration `0005` adds inventory tables, composite FK, forced RLS and grants without `DELETE`; `0007` adds bounded OIDC-transaction retention with an expiry index and an owner-only expired-row delete policy; `0008` revokes the tenant-runtime `DELETE` grant left by `0002` on `organisations`/`organisation_members`. | Catalog-backed review and verdict for migrations `0001`-`0008` and role provisioning. |
| G-15 | Independent Backend/API review | **OPEN** | Authorization/session boundary not approved. | Review of FastAPI boundary, error contracts, route protection and tenant context. |
| G-16 | QA acceptance of executable evidence | **OPEN** | QA-001 remains OPEN/NOT APPROVED. Browser evidence exists locally (2026-12-06, `43 passed`, `E2E-ERROR-002` included) and in CI (run `47622254409`, `43 passed (1.9m)`) but has not been accepted. | QA disposition against reproducible evidence; no `BLOCKED`/`NOT VERIFIED` row converted to pass. |
| G-17 | Inventory Core DB/API and web UI | **COMMITTED + CI EVIDENCE; REVIEW OPEN** | Migration `0005`, `inventory_store.py`, `inventory.py`, the S3.4 inventory page/components and tests are committed on `release/0.2a-verification`. CI run `47622254409`: 5 inventory database tests inside the combined `43 passed`, and 14 browser inventory tests inside `43 passed (1.9m)`. Local 2026-12-07: database/concurrency suite `43 passed`, backend lint `All checks passed`, frontend lint/typecheck/build passed. The 2026-12-06 remediation closed an asset-restore lifecycle hole (`409 SITE_ARCHIVED`), added deterministic site-row locking against the archive/asset-write race, and narrowed constraint-error mapping to SQLSTATE `23505` for duplicate names. | Independent Database/Backend/Security/QA review, remaining field/lifecycle/audit approvals. G-07/G-08/G-09 remain open. |
| G-18 | Platform Control Plane minimum foundation | **NOT IMPLEMENTED** | No platform schema, route, permission, audit or test. | The mandatory identity/session prerequisite sequence, then scoped PCP packages. |
| G-19 | Release-owner go/no-go | **OPEN** | MD retains final release authority. | Complete gate evidence and an explicit MD disposition. |
| G-20 | Nginx reverse proxy / deployment foundation | **COMMITTED + CI EVIDENCE; QA/SECURITY REVIEW OPEN; PRODUCTION NOT IMPLEMENTED** | Committed in `aa74d2f` and extended in `81a6be9` on `release/0.2a-verification`. `scripts/ci/run-nginx-e2e.sh` provisions a disposable PostgreSQL container, FastAPI, a production Next.js server and Nginx, validates the intended rendered configuration with `nginx -t`, and proves that an invalid required configuration (missing certificate) fails visibly. It checks HTTP health, the `308` HTTPS redirect, HTTPS health and API readiness, the baseline security headers and that the `Server` header carries no version. It then runs `E2E-PROXY-002` through Nginx and fails unless exactly that test passes, so a skipped test cannot satisfy the gate: an authenticated site write with the public `Origin` returns `201` and appears in the UI; the session cookie is preserved (`HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`); foreign, missing, internal-bind and forwarded-header-spoofed origins and a cross-site `Sec-Fetch-Site` all return `403`; no CORS or authentication response headers leak. Separate Nginx-fronted Next servers prove that missing and malformed `OPSPILOT_PUBLIC_ORIGIN` values fail closed with `503 ORIGIN_NOT_CONFIGURED`. CI run `48282933591` on `81a6be9` passed all four jobs, including `Nginx E2E checks` in 1m22s; local 2026-12-09 runs passed with `E2E-PROXY-002` `1 passed`. Hosting, production TLS/DNS, geographic recovery and customer-hosted support are design-only. | Independent Security/Operations review and production hosting/TLS decisions. |
| G-21 | Next.js proxy public-origin validation (WEB-01) | **COMMITTED (LOCAL EVIDENCE); CI AND REVIEW OPEN** | `apps/web/src/lib/proxy-origin.ts` compares unsafe-request `Origin` with the explicit `OPSPILOT_PUBLIC_ORIGIN`; missing or malformed configuration fails closed with `503 ORIGIN_NOT_CONFIGURED`; `Host`/`X-Forwarded-*` are not used for the decision. Unit suite `13 passed`; manual `next start` checks rejected foreign/missing/internal origins; `E2E-PROXY-002` through Nginx passed. | A CI run on the new commit and independent Security/Backend review of the origin policy and deployment configuration. |
| G-22 | OIDC transaction browser binding (SEC-01) | **COMMITTED + CI EVIDENCE; REVIEW OPEN** | Migration `0006_oidc_browser_binding` adds a 32-byte `binding_digest`; `auth.consume_oidc_transaction(state, binding)` consumes only on an exact state and binding match, so a mismatched binding consumes nothing. `/auth/oidc/start` returns a 256-bit binding in a short-lived, host-only, `HttpOnly`, `SameSite=Lax` cookie scoped to the callback directory (`Secure`/`__Secure-` outside local HTTP); `/auth/oidc/callback` fails closed on missing, mismatched, expired or replayed bindings. API and disposable-PostgreSQL regression tests were added. CI run `48013688271` on `3a2af77` passed Backend, Frontend and Browser E2E. | Independent Security/Backend review of the cookie scope, transaction consumption and failure paths. |
| G-23 | OIDC discovery S256 PKCE enforcement (SEC-02) | **COMMITTED + CI EVIDENCE; REVIEW OPEN** | `OidcProvider.discover()` now requires `code_challenge_methods_supported` to be a non-empty string list containing the exact value `S256`; missing, malformed, empty, lowercase or non-S256 metadata fails closed before `/auth/oidc/start` persists a transaction or redirects, and `build_authorization_url()` re-checks the advertised method. Discovery transport, status and JSON failures stay generic and expose no provider URL or body. Regression tests cover supported S256, missing field, malformed values, unsupported methods and discovery failures. Local 2026-12-08: targeted `89 passed`; full default suite `143 passed, 45 skipped`; disposable-PostgreSQL identity suite `34 passed`; ruff clean. CI run [`48066871011`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48066871011) on `52cb553` passed Backend, Frontend and Browser E2E. | Independent Security/Backend review of the validation and failure paths. |
| G-24 | Frontend dependency audit | **COMMITTED + CI EVIDENCE; REVIEW OPEN** | Fresh `npm audit` on 2026-12-09 found two development-only advisories: critical `cross-spawn@7.0.6` through `eslint@9.39.5` (CVE-2026-137199 / GHSA-ghv9-86vm-4v8m; CVE-2026-137198 / GHSA-m6qr-m48x-3xhh; CVE-2026-137197 / GHSA-w3gc-668g-rf8f) and low `minimatch@11.0.9` through `eslint-config-next@15.5.29` -> `@typescript-eslint/typescript-estree@8.74.0` (CVE-2026-141514 / GHSA-3924-r96c-gp9w). A lockfile-only `npm update cross-spawn minimatch` resolved them to 7.1.2 and 11.0.12 within existing parent ranges; no manifest, override or major-version change. After: full audit and `npm audit --omit=dev` both report zero; `npm ci` is lockfile-consistent; lint, typecheck, unit `17 passed`, build, browser E2E `45 passed, 1 skipped` and Nginx `E2E-PROXY-002` `1 passed` all pass. CI run `48329141416` on `b70f98d` passed all four jobs. | Independent Security review of the disposition and an approved audit/SCA cadence. |
| G-25 | Malformed OIDC callback and CSRF input hardening | **COMMITTED + CI EVIDENCE; REVIEW OPEN** | Two confirmed defects turned malformed client input into unhandled HTTP 500 responses. `/auth/oidc/callback` hashed the request `state` and binding cookie with `.encode("ascii")`, so non-ASCII input raised `UnicodeEncodeError` before any database call; `verify_csrf_token()` passed non-ASCII header text to `hmac.compare_digest`, which raises `TypeError`. Neither issued a session, consumed a legitimate transaction, or bypassed a control. The callback now rejects empty, non-printable/non-ASCII or over-256-character transaction values before hashing and returns the existing generic redirect; CSRF verification rejects empty, non-ASCII or over-128-character tokens as `403 CSRF_REJECTED`. No schema, cookie, route or dependency change. New deterministic tests cover non-ASCII, newline and 4096-character state (no session, transaction not consumed, later legitimate callback succeeds), the value predicate boundary matrix, malformed CSRF headers, and a future-dated `nbf` token (library already enforced `nbf`; coverage only). Local 2026-12-09: targeted `78 passed`; full `148 passed, 45 skipped`; ruff clean; frontend lint/typecheck/unit `17 passed`/build passed; browser E2E `45 passed, 1 skipped`; Nginx E2E passed. CI run [`48340768503`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48340768503) on `06967af` passed `Backend checks`, `Frontend checks`, `Browser E2E checks` and `Nginx E2E checks`. | Independent Security/Backend review of the malformed-input paths. Retention and OIDC-start rate limiting were implemented on 2026-12-10; see G-26 and G-27. FCC-review follow-ups (2026-12-11): a non-ASCII ID-token nonce now fails closed before `compare_digest` (SEC-OC-01), the tenant-authorization 403 handler carries `Cache-Control: no-store` (SEC-OC-02), the unhandled-exception log records only `error_type` rather than a traceback (SEC-OC-06), and the web proxy fails closed when `OPSPILOT_OIDC_ISSUER` is unset (SEC-OC-04). These commits initially failed run `48845344839` at `28b3456` for unrelated drill/apt reasons (since repaired in `17c6e35`/`48ddd29`); the repaired HEAD `48ddd29` passed run [`48858535393`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48858535393), all four jobs. This is CI execution evidence only and does not close the Security/Backend reviews. |

| G-26 | OIDC transaction retention (Area A) | **IMPLEMENTED; CI EVIDENCE AT `25063da` (RUN 48832809456); REVIEW OPEN** | Migration `0007_oidc_transaction_retention` replaces `auth.create_oidc_transaction` with a bounded cleanup: at most 100 already-expired rows are deleted per new transaction, ordered by `expires_at`; a new `auth.oidc_transactions_expires_at` index supports the scan; `DELETE` is granted only to `opspilot_session_fn_owner` and its policy admits only `expires_at < now()`. The runtime login role still cannot delete directly (SQLSTATE `42501`). The policy is verified by inserting one live and one expired row under `SET LOCAL ROLE opspilot_session_fn_owner` and proving only the expired row is removed; another test creates 105 expired rows and proves the batch prunes exactly 100 while live/new rows survive. Local 2026-12-10: identity suite `38 passed`; full database suites `49 passed`; runner applied all 7 migrations from empty. | Independent Database review of the function, index, policy and privilege; production retention period and housekeeping schedule decision. No scheduled cleanup exists, so an idle deployment retains expired rows until the next login. |
| G-27 | OIDC-start abuse limiting (Area A) | **IMPLEMENTED; CI EVIDENCE AT `25063da` (RUN 48832809456); REVIEW OPEN** | Nginx now has a dedicated `opspilot_oidc_start` zone applied by an exact-match `location = /api/v1/auth/oidc/start`; `OIDC_START_RATE` and `OIDC_START_BURST` are envsubst variables with image defaults `2r/m` and `20`, and throttling returns `429` instead of the default `503`. The Nginx E2E script starts an isolated container with `1r/m`/burst `2`, proves three immediate starts pass and the next two return `429`, and proves readiness and `/` are not throttled. The normal E2E login still succeeds through the default limit. | Independent Security/Operations review; measured load tuning; a distributed limiter remains future work because the bucket is in-memory and per instance. |
| G-28 | Production configuration and secret hygiene (Area B) | **IMPLEMENTED; CI EVIDENCE AT `25063da` (RUN 48832809456); REVIEW OPEN** | `Settings` now restricts `APP_ENV` to `development`, `test`, `staging` or `production`, rejects `APP_DEBUG=true` outside development, rejects placeholder secret markers, requires state/CSRF secrets of at least 32 bytes and distinct from each other, and rejects loopback public/OIDC URLs outside development. Existing cookie, HTTPS-origin and secret-length checks remain. `apps/api/tests/test_config.py` covers each rejection and confirms placeholder values remain usable in development. The loopback rejection now also covers equivalent spellings (`localhost.`, `127.1`, decimal `2130706433`, expanded IPv6 loopback) (SEC-OC-05). `OIDC_CLIENT_SECRET` length/equality remain issuer-controlled and out of scope (SEC-OC-07, Info). | Independent Security review; production secret-store selection and rotation procedure remain owner decisions. |
| G-29 | Request correlation and structured access logging (Area C) | **IMPLEMENTED; DEFECT FIXED 2026-12-11; CI EVIDENCE AT `25063da` (RUN 48832809456); REVIEW OPEN** | FastAPI binds a validated `X-Request-ID` (at most 128 printable `[A-Za-z0-9._:-]` characters; generated when absent or malformed) to structlog context and emits one `http_request_completed` record with method, path, status and duration. The header is echoed on success, error and 404 responses. The Next.js proxy forwards a valid ID or generates one and prefers the upstream echo. Nginx overwrites client input with `$request_id`; the Nginx E2E gate proves a spoofed client value is replaced by a 32-hex ID that FastAPI logs. **Confirmed defect:** the default Uvicorn access log and the Nginx `log_format` both recorded the full request target, so the OIDC callback's short-lived `code` and `state` and any other query material were written to stdout. The Uvicorn access logger is now disabled (the structured `http_request_completed` record already carries the path-only access data) and Nginx logs `"$request_method $uri $server_protocol"` with `request_id=$request_id` instead of `"$request"` and `$http_referer`. The Nginx gate sends a sentinel query string, asserts it is absent from both logs, and asserts the probe request ID and path-only API record are present. Residual (SEC-OC-03, suspected, not confirmed): the global Nginx `error_log` at `warn` may embed the request line, including a query string, on upstream errors, and the sentinel gate probes successful requests only. The absolute access-log wording in the identity architecture is qualified accordingly; independent security review must disposition this residual. | Independent operations review; no log collector, dashboards or alerting exist yet, and logs are stdout-only. |
| G-30 | Migration runner and backup/restore drill (Area D) | **IMPLEMENTED; CI EVIDENCE AT `25063da` (RUN 48832809456); REVIEW OPEN** | `scripts/db/apply-migrations.sh` discovers checked-in migrations, applies only missing versions, verifies each file recorded itself, fails on a recorded-but-missing file and supports read-only `--check`. CI and both E2E runners no longer hardcode migration lists. `scripts/db/verify-backup-restore.sh` dumps a database, restores with `pg_restore --exit-on-error` into a scratch `opspilot_restore_drill*` database, compares the sorted migration-version list, row counts for ten tables, the RLS summary (relation count and forced-RLS flag) on both databases, and the OIDC creation function's catalog identity (owner, `prosecdef`, pinned `search_path`), then drops the scratch database. Local 2026-12-10: runner applied 7 migrations from empty; `--check` reported all 7 present; the drill restored 7 migrations and every sampled table. Migration `0008` (DB-CL-04) brings the set to eight migrations; the runner now shape-validates migration versions before interpolating them into SQL (DB-CL-12), and provisioning revokes the default `PUBLIC` CONNECT grant (DB-CL-09). The strengthened drill initially failed at `28b3456` (run `48845344839`) because its catalog queries were corrupted by shell quoting; repaired in `17c6e35`, the drill passed locally on PostgreSQL 16 and in run [`48858535393`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48858535393) on `48ddd29`, where the following database-suites step also passed without skips. CI evidence only; the independent Database review (G-14) remains OPEN. `RUNBOOK-003` documents the procedure and owner decisions. | Independent Database/Operations review; off-site backup, PITR, RPO/RTO, encryption, migration locking and the production change window remain unimplemented/owner decisions. |
| G-31 | CI release controls (Area E) | **IMPLEMENTED; CI EVIDENCE AT `25063da` (RUN 48832809456); REVIEW OPEN** | The workflow now triggers on `release/**` pushes and `workflow_dispatch`, shares a concurrency group between push/PR for one branch, runs `git diff --check` against the PR base or pushed commit, lints its own workflow with `rhysd/actionlint:1.7.12`, audits Python dependencies with pinned `pip-audit==2.10.1` from the locked export, runs both `npm audit` modes in the frontend job, uses the migration runner plus `--check`, and runs the restore drill from a `postgres:16-alpine` client on the host network. Local full verification on 2026-12-11 passed: backend `205 passed, 49 skipped`, database suites `49 passed`, ruff and actionlint clean, Python audit "No known vulnerabilities found", frontend lint/typecheck/unit `21 passed`/build, browser E2E `45 passed, 1 skipped`, Nginx gate passed with the new log-exclusion checks. | Run 48832809456 on `25063da` passed all four jobs, superseding the earlier pending local-evidence note; run [`48858535393`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48858535393) on `48ddd29` then passed all four jobs after the drill-quoting and Nginx apt-source repairs; branch protection/required checks still need an administrator; the audits are lockfile gates, not an approved SCA/vulnerability-management or container-scanning policy. |

## Current implemented route surface

This table is a source inspection, not a full permission register. It exists to
prevent the current surface from being overstated.

| Method | Route | Protection | Permission | Notes |
|---|---|---|---|---|
| GET | `/api/v1/health/live` | Anonymous | n/a | Process liveness; no database probe. |
| GET | `/api/v1/health/ready` | Anonymous | n/a | Database readiness; 503 when unavailable. |
| GET | `/api/v1/auth/oidc/start` | Anonymous | n/a | 503 `AUTH_NOT_CONFIGURED` when OIDC is not configured; sets the short-lived browser-binding cookie (SEC-01). |
| GET | `/api/v1/auth/oidc/callback` | Anonymous transaction; browser-bound cookie | n/a | Single-use state/nonce/PKCE validation with browser binding (SEC-01). |
| GET | `/api/v1/auth/session` | Optional session | n/a | Reports safe session state; returns CSRF token when authenticated. |
| POST | `/api/v1/auth/logout` | Optional session; Origin always; CSRF when authenticated | n/a | Idempotent sign-out. |
| POST | `/api/v1/auth/renew` | Required session; Origin and session-bound CSRF | n/a | Rotates the opaque session; old digest is revoked. |
| GET | `/api/v1/me` | Required session | n/a | Account metadata only. |
| GET | `/api/v1/me/organisations` | Required session | n/a | Active memberships only. |
| GET | `/api/v1/organisations/{organisation_id}/inventory/access` | Required session | `inventory.read` | Validated tenant only; safe organisation/role/permission metadata. |
| GET | `/api/v1/organisations/{id}/sites` and `/assets` | Required session | `inventory.read` | Validated tenant only; status/site filters and bounded pagination. |
| POST | `/api/v1/organisations/{id}/sites` | Required session; Origin and CSRF | `inventory.manage` | Create site; validated tenant only. |
| GET | `/api/v1/organisations/{id}/sites/{site_id}` and assets equivalent | Required session | `inventory.read` | Validated tenant only; 404 without foreign detail. |
| PATCH | `/api/v1/organisations/{id}/sites/{site_id}` | Required session; Origin and CSRF | `inventory.manage` | Edit name/address; archived records rejected. |
| PATCH | `/api/v1/organisations/{id}/assets/{asset_id}` | Required session; Origin and CSRF | `inventory.write` | Edit fields/reassign site within tenant. |
| POST | `/api/v1/organisations/{id}/assets` | Required session; Origin and CSRF | `inventory.write` | Create asset; site must be same tenant and active. |
| POST | `/api/v1/organisations/{id}/{sites,assets}/{id}/archive` | Required session; Origin and CSRF | `inventory.manage` | Archive only; sites fail with `SITE_HAS_ACTIVE_ASSETS`. |
| POST | `/api/v1/organisations/{id}/{sites,assets}/{id}/restore` | Required session; Origin and CSRF | `inventory.manage` | Restore only; no hard delete. An asset cannot be restored while its site is archived (`SITE_ARCHIVED`). |
| GET | `/api/v1/health/ready` | Next.js same-origin proxy | n/a | Forwards readiness; not a business route. |
| Any | `/api/v1/{allowlisted path}` | Next.js same-origin proxy | n/a | Transport only; no identity injection. |
| GET | `/organisations/{id}/inventory` | Next.js page; upstream API enforces permissions | `inventory.read` upstream | S3.4 inventory web experience; denied state without data. |

The tenant-scoped route and inventory page are committed on
`release/0.2a-verification` at `3860273`. They are CI-verified but not accepted
until the remaining reviews close. The 2026-12-03 and 2026-12-06 local browser
runs and CI run `47622254409` exercised them.

## 2026-12-03 local execution record

These are local results against the uncommitted S3.1-S3.4 worktree. They are not
CI evidence for a reviewed commit and do not close any gate.

| Check | Command / environment | Result |
|---|---|---|
| Backend default suite | `opspilot-api-verify` container, `pytest -q` at `/workspace` | `111 passed, 39 skipped` |
| Identity/session database suite | Windows host with Docker, `RUN_IDENTITY_DATABASE_INTEGRATION=1 uv run pytest tests/test_identity_database.py -q` | `31 passed` |
| Tenant RLS suite | `opspilot-e2e-api` container, `RUN_DATABASE_INTEGRATION=1 DATABASE_URL=... pytest tests/test_database_rls.py -q -p no:cacheprovider` | `6 passed` after migration `0005` |
| Inventory API tests | `pytest apps/api/tests/test_inventory.py -q` | `15 passed` |
| Inventory store/DB suite | `RUN_INVENTORY_DATABASE_INTEGRATION=1 pytest tests/test_inventory_database.py -q` | `2 passed` |
| Backend lint | `uv run --frozen --extra dev ruff check .` | `All checks passed` |
| Frontend lint/typecheck/build | `npm run lint`, `npm run typecheck`, `npm run build` in `apps/web` | Passed |
| Browser E2E | `scripts/e2e/run-e2e.ps1`, Playwright `1.65.2`/Chromium against the disposable stack | `42 passed` (28 auth/tenant + 14 inventory); runner cleaned up |
| Inventory visual evidence | Reviewed screenshots under `docs/quality/evidence/s3.4/` | 5 screenshots inspected; form spacing and `dt` contrast fixed |
| Nginx local proxy | `scripts/proxy/run-nginx.ps1`; HTTP/HTTPS health, redirect, readiness, headers | `nginx -t` passed; health/readiness `200`; HTTP root `308`; security headers present |

The browser run generated raw artifacts under gitignored paths only. Reviewed
screenshots were retained, but a full sanitized evidence package was not
committed, and independent QA review remains outstanding.

## 2026-12-06 remediation and verification record

These are local results against the uncommitted worktree after the remediation
described below. They are not CI evidence for a reviewed commit and do not close
any gate.

| Check | Command / environment | Result |
|---|---|---|
| Backend default suite | Linux `opspilot-s34-verify-api` container, `pytest -q -p no:cacheprovider` | `118 passed, 43 skipped` |
| Identity/session database suite | Windows host with Docker, `RUN_IDENTITY_DATABASE_INTEGRATION=1 uv run pytest tests/test_identity_database.py -q` | `32 passed` |
| RLS + Inventory Core database suite | Linux container, `RUN_DATABASE_INTEGRATION=1 RUN_INVENTORY_DATABASE_INTEGRATION=1 pytest tests/test_database_rls.py tests/test_inventory_database.py -q` | `11 passed` (6 RLS + 5 inventory) |
| Inventory site-lock serialisation | Two deterministic tests in `tests/test_inventory_database.py` against disposable PostgreSQL | `2 passed`; the asset-write test also failed as expected against a temporarily unlocked store and passed again after restoring the lock |
| Inventory API and constraint mapping | Linux container, `pytest apps/api/tests/test_inventory.py apps/api/tests/test_inventory_integrity.py -q` | `22 passed` |
| Backend lint | Linux container, `ruff check apps/api tests` | `All checks passed` |
| Frontend lint/typecheck/build | `npm run lint`, `npm run typecheck`, `npm run build` in `apps/web` | Passed |
| Browser E2E | `scripts/e2e/run-e2e.ps1`, Playwright `1.65.2`/Chromium against the disposable stack | `43 passed` (29 auth/tenant + 14 inventory); `E2E-ERROR-002` passed in `20.7s`; runner cleaned up |

### Disposition of the 2026-12-06 findings

| ID | Finding | Disposition |
|---|---|---|
| R-01 | `restore_asset` could reactivate an asset whose site was archived, bypassing the rule that a site may only be archived when all of its assets are archived. | **FIXED AND VERIFIED.** Restore now returns `409 SITE_ARCHIVED`; the store/DB regression test asserts the asset stays archived and no audit row is written, then succeeds after the site is restored. |
| R-02 | `create_asset`/`update_asset` validated an active site without locking it, so a concurrent `archive_site` could interleave and leave an active asset under an archived site. | **FIXED AND VERIFIED.** Site validation now takes a `FOR SHARE` row lock and `archive_site` takes `FOR UPDATE`. Two deterministic tests in `tests/test_inventory_database.py` pause the real store after its locking statement and use a second connection to prove the block: an in-flight asset write prevents the site archive from proceeding (site stays active, asset present, no archive audit row), and an in-flight archive makes the asset write fail with SQLSTATE `55P03` and the retried write is then rejected as `422 INVALID_SITE`. The first test was also executed against a deliberately unlocked copy of `inventory_store.py` and failed as expected, then passed again after restoring the file. |
| R-03 | Every `IntegrityError` was reported as `duplicate_name`, including foreign-key and check violations. | **FIXED AND VERIFIED.** Only SQLSTATE `23505` maps to `409 DUPLICATE_NAME`; the composite site foreign key maps to `422 INVALID_SITE`; other constraints map to `422 CONSTRAINT_VIOLATION`. Unit tests cover each branch. |
| R-04 | The disabled-identity browser test failed under strict-mode because Next.js also renders a `role="alert"` route announcer. The product message was already safe and specific ("account may be disabled or not yet provisioned"). | **FIXED AND VERIFIED** in the browser test; the locator is now scoped to the sign-in alert. Product behaviour unchanged. |
| R-05 | A finer disabled-vs-unprovisioned login message would require changing the applied `auth.resolve_verified_identity` security-definer function. | **REQUIRES PRODUCT/OWNER DECISION.** The current generic message is safe and does not leak provisioning state. No applied migration was rewritten. |
| R-06 | The Inventory Core database suite was not part of the CI no-skips gate, and the workflow had no browser job. | **FIXED AND CI-VERIFIED.** The backend job now provisions PostgreSQL, applies migrations `0001`-`0005` and runs the database suites with a no-skips grep gate; a `Browser E2E checks` job provisions a disposable stack and runs Playwright. Run `47622254409` on `3860273` executed both: `43 passed in 25.23s` for the database suites and `43 passed (1.9m)` for Playwright. |

## 2026-12-07 independent database re-verification

A fresh local run repeated the database suites against a disposable PostgreSQL
16 Alpine container after provisioning the cluster roles and applying migrations
`0001`-`0005`. The temporary review container was removed afterwards; the
protected verification containers (`opspilot-api-verify`,
`opspilot-release-verify`, `uts-opspilot-db-1`) were not started or modified.

| Check | Command / environment | Result |
|---|---|---|
| RLS + identity + inventory database suites | `RUN_DATABASE_INTEGRATION=1 RUN_IDENTITY_DATABASE_INTEGRATION=1 RUN_INVENTORY_DATABASE_INTEGRATION=1 pytest tests/test_database_rls.py tests/test_identity_database.py tests/test_inventory_database.py -q -p no:cacheprovider` | `43 passed in 75.48s` |
| Inventory site-lock serialisation | The two concurrency tests, repeated four times | `2 passed` on every run (2.6-3.2s) |
| Backend lint | `uv run ruff check apps/api tests` | `All checks passed` |
| Frontend lint/typecheck/build | `npm run lint`, `npm run typecheck`, `npm run build` in `apps/web` | Passed (Next.js 15.5.29) |

GitHub Actions evidence for commit `3860273`:

| Job | Result | Duration |
|---|---|---|
| `Backend checks` | success | 65s |
| `Frontend checks` | success | 42s |
| `Browser E2E checks` | success, `43 passed (1.9m)`, artifact `browser-e2e-results.zip` | 2m50s |

This re-verification is implementation evidence. It does not grant independent
Database, Security, Backend/API or QA approval and it does not change the NOT
READY verdict.

The documentation-only commit `d8c89ba` that first recorded this reconciliation
was itself verified by CI run `47868559488` on 2026-12-07: backend, frontend and
browser jobs all `success`, with `43 passed (2.4m)` for Playwright.

## 2026-12-08 WEB-01 public-origin remediation

WEB-01 was confirmed by running the production Next.js server behind
proxy-style headers. `POST /api/v1/auth/logout` sent with
`Host: opspilot.example.com`, `X-Forwarded-Proto: https` and
`Origin: https://opspilot.example.com` returned `403 CSRF_REJECTED`; only the
internal bind origin (`http://localhost:3100`) passed. The proxy compared
`Origin` with `request.nextUrl.origin`, which Next.js derives from the address it
is bound to, rather than with the browser-visible origin. That made legitimate
writes through a TLS-terminating proxy impossible.

The fix adds `apps/web/src/lib/proxy-origin.ts` and uses it in
`apps/web/src/app/api/v1/[...path]/route.ts`. Unsafe requests are accepted only
when `Origin` exactly equals the explicitly configured
`OPSPILOT_PUBLIC_ORIGIN`; `Sec-Fetch-Site`, when present, must still be
`same-origin`. `Host`, `X-Forwarded-Host`, `X-Forwarded-Proto` and other
client-influenced forwarding headers are not consulted. A missing or malformed
configuration fails closed with `503 ORIGIN_NOT_CONFIGURED`. Redirect resolution
uses the configured public origin. FastAPI still enforces its own Origin check,
session-bound CSRF and tenant authorisation.

| Check | Command / environment | Result |
|---|---|---|
| Origin-policy unit tests | `npm run test:unit` in `apps/web`, Windows host | `13 passed (0.5s)` |
| Frontend lint/typecheck/build | `npm run lint`, `npm run typecheck`, `npm run build` in `apps/web` | Passed (Next.js 15.5.29) |
| `next start` boundary checks | Production server on `3100`/`3101` with and without `OPSPILOT_PUBLIC_ORIGIN` | Public origin reached the upstream boundary (`503 UPSTREAM_UNAVAILABLE` with no API); foreign, missing and internal origins `403`; unset configuration `503 ORIGIN_NOT_CONFIGURED` |
| Browser E2E (direct origin) | Playwright/Chromium against a disposable PostgreSQL container with host-run OIDC stub and FastAPI | `43 passed, 1 skipped` (Nginx-only test skipped); `E2E-ERROR-002` passed in 26.6s |
| Nginx write path | Local Nginx, production `next start`, host FastAPI; `E2E-PROXY-002` | `1 passed (5.9s)`; site row confirmed in PostgreSQL; readiness `200`; public-origin logout `200`; foreign/missing origins `403` |

Limitations:

- The committed `scripts/e2e/run-e2e.ps1` container stack could not start on
  2026-12-08 because `uv sync` timed out downloading Python packages over the
  local network. The same disposable database, synthetic fixtures and OIDC stub
  were used, with the OIDC stub and FastAPI run from the committed `.venv` on
  the Windows host. The local API URLs used `connect_timeout=5` so a stopped
  Docker-published port fails within the outage test's 30-second window; the
  containerised CI harness fails fast without that setting. This is local
  evidence, not CI evidence.
- The Nginx run used a host-run web/API stack and the local self-signed proxy
  container. At the time of that run no CI job exercised Nginx; since
  2026-12-09 the dedicated `Nginx E2E checks` job does.
- No independent Security, Backend/API or QA review has assessed this change.
  Release 0.2A remains **NOT READY**.

## 2026-12-08 SEC-01 OIDC browser binding

SEC-01 was confirmed by reading the start/callback path: `/api/v1/auth/oidc/start`
persisted a one-time transaction keyed only by a SHA-256 digest of `state`, and
`/api/v1/auth/oidc/callback` consumed it from any browser that presented the
callback URL. A callback URL replayed into a second browser could therefore
complete a login in that browser (login CSRF / session fixation class).

The fix binds each transaction to the initiating browser:

- `/api/v1/auth/oidc/start` generates a 256-bit `secrets.token_urlsafe(32)`
  binding, stores only its SHA-256 digest in
  `auth.oidc_transactions.binding_digest`, and returns the raw value in a
  short-lived cookie. The cookie is host-only, `HttpOnly`, `SameSite=Lax`
  (required for the cross-site top-level IdP redirect), scoped to the callback
  directory derived from `OIDC_CALLBACK_URL` (e.g. `/api/v1/auth/oidc`), and
  `Secure` whenever the session cookie is secure. It uses the
  `__Secure-opspilot_oidc_binding` name outside development and
  `opspilot_oidc_binding` in development. Its max-age is bounded by the
  database-derived transaction expiry.
- Migration `0006_oidc_browser_binding` adds a non-null, 32-byte
  `binding_digest`, recreates `auth.create_oidc_transaction` (now takes the
  binding digest) and `auth.consume_oidc_transaction(state_digest,
  binding_digest)`, and preserves the `opspilot_session_fn_owner` ownership,
  `opspilot_auth` execute grants and `PUBLIC` revokes. In-flight pre-`0006`
  transactions cannot be bound retroactively and are discarded.
- Consumption is still a single atomic conditional `UPDATE`, now requiring both
  digests plus `consumed_at IS NULL` and `expires_at > now()`. A missing,
  mismatched, expired or replayed binding returns no row and establishes no
  session. A mismatched binding consumes nothing, so an injected callback cannot
  burn the legitimate transaction. The binding cookie is cleared once a
  transaction has been consumed and on post-consumption failure.

| Check | Command / environment | Result |
|---|---|---|
| Lint | `uv run ruff check apps/api tests` | All checks passed |
| Targeted auth/contract tests | `uv run pytest apps/api/tests/test_auth_api.py apps/api/tests/test_oidc.py tests/test_project_contracts.py -q` | `70 passed` |
| Full default backend suite | `uv run pytest -q` | `124 passed, 45 skipped` (integration suites opt-in) |
| Disposable-PostgreSQL identity suite | `RUN_IDENTITY_DATABASE_INTEGRATION=1 uv run pytest tests/test_identity_database.py -q` | `34 passed in 44.63s`, including binding mismatch/replay and expired-binding rejection |
| Upgrade path (`0004` in-flight row -> `0006`) | Disposable `postgres:16-alpine`, roles provisioned, `0001`-`0005` applied, one `0004` transaction created, then `0006` applied | In-flight rows `1 -> 0`; `binding_digest` `is_nullable=NO`; check constraint present; function owner preserved; ledger recorded; mismatched binding returned `0` rows and left the legitimate transaction open; runtime `opspilot_app` denied on `auth` |
| Browser E2E (direct origin) | `powershell -File scripts/e2e/run-e2e.ps1` (migrations `0001`-`0006`, synthetic fixtures, deterministic OIDC stub) | `43 passed, 1 skipped` (`E2E-PROXY-002` is Nginx-only); all auth cases `E2E-AUTH-001`-`003` passed |
| CI | GitHub Actions run [`48013688271`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48013688271) on `3a2af77` | Backend, Frontend and Browser E2E jobs all `success` |

Limitations:

- Independent Security/Backend review has not assessed this change. Release
  0.2A remains **NOT READY**.
- The binding cookie holds one value per browser. Starting a second login in the
  same browser before finishing the first replaces the cookie, so the earlier
  transaction can no longer complete. This fails closed; it is not a
  cross-browser denial of service and the abandoned row expires within ten
  minutes.
- `Secure` and the `__Secure-` name depend on `APP_ENV` and
  `SESSION_COOKIE_SECURE`. Local HTTP E2E/CI runs use `SESSION_COOKIE_SECURE=false`;
  production must set it to `true`.
- Migration `0006` deletes short-lived unconsumed transactions. They expire in ten
  minutes and cannot be bound retroactively.
- At the time of this SEC-01 addendum no CI run exercised the reverse-proxy
  Nginx path for this flow. Since 2026-12-09 the dedicated `Nginx E2E checks` job
  runs `E2E-PROXY-002` through Nginx.

## 2026-12-08 SEC-02 OIDC discovery S256 enforcement

SEC-02 was confirmed by reading `OidcProvider.discover()`: it validated issuer,
endpoints and signing algorithms but did not inspect
`code_challenge_methods_supported`. The login flow always sends
`code_challenge_method=S256`, so a provider that does not support S256 could
reject the login, ignore PKCE, or invite a downgrade assumption.

The fix makes S256 advertisement a required discovery property:

- `OidcProvider.discover()` requires `code_challenge_methods_supported` to be a
  non-empty list containing only strings and the exact value `S256`. A missing
  field, non-list value, empty list, non-string entry, lowercase `s256`, `plain`,
  `S512` or any other method fails closed with `OidcDiscoveryError`. There is no
  configuration switch and no downgrade path.
- `/api/v1/auth/oidc/start` calls discovery before creating a transaction.
  Failure returns `503 AUTH_UNAVAILABLE`; no state is persisted, no binding cookie
  is set and no authorization redirect is emitted.
- `build_authorization_url()` re-checks the advertised method as defence in
  depth, and `/auth/oidc/start` converts that failure to the same generic `503`.
- Discovery transport errors, non-200 responses, invalid JSON, non-object
  documents and failed trust checks retain the existing generic messages. The
  provider URL, response body and upstream detail are not returned to the client.
- Issuer, endpoint, signature, state, nonce, browser-binding, CSRF and session
  validation are unchanged.

| Check | Command / environment | Result |
|---|---|---|
| Lint | `uv run ruff check apps/api tests` | `All checks passed!` |
| Targeted auth/contract tests | `uv run pytest apps/api/tests/test_oidc.py apps/api/tests/test_auth_api.py tests/test_project_contracts.py -q` | `89 passed, 1 warning in 3.79s` |
| Full default backend suite | `uv run pytest -q` | `143 passed, 45 skipped, 1 warning in 3.68s` (integration suites opt-in) |
| Disposable-PostgreSQL identity suite | `$env:RUN_IDENTITY_DATABASE_INTEGRATION="1"; uv run pytest tests/test_identity_database.py -q` | `34 passed in 43.05s` |
| CI | GitHub Actions run [`48066871011`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48066871011) on `52cb553` | `Backend checks`, `Frontend checks` and `Browser E2E checks` all `success` |
| Browser/frontend | Not rerun locally for SEC-02; no web, proxy, cookie, schema or stub behaviour changed. The CI browser job exercises the S256-advertising OIDC stub. | n/a |

Limitations:

- Discovery metadata is cached for five minutes. A provider that advertised
  S256 and later removes it can remain usable from cache until the cache expires
  or a forced refresh occurs. This preserves the existing bounded-cache design;
  it does not introduce a downgrade path.
- No real identity provider is configured. All discovery evidence uses the
  in-process controlled issuer.
- Independent Security/Backend review has not assessed this change. Release 0.2A
  remains **NOT READY**.

## 2026-12-09 dependency audit remediation

A fresh `npm audit` from `apps/web` found two advisories, both in
development-only tooling. The production runtime bundle was unaffected.

| Package | Before | Path | Advisories | Severity | After |
|---|---|---|---|---|---|
| `cross-spawn` | 7.0.6 | `eslint@9.39.5` -> `cross-spawn` | CVE-2026-137199 / GHSA-ghv9-86vm-4v8m; CVE-2026-137198 / GHSA-m6qr-m48x-3xhh; CVE-2026-137197 / GHSA-w3gc-668g-rf8f | critical (one critical, two high) | 7.1.2 |
| `minimatch` | 11.0.9 | `eslint-config-next@15.5.29` -> `@typescript-eslint/parser@8.74.0` -> `@typescript-eslint/typescript-estree@8.74.0` -> `minimatch` | CVE-2026-141514 / GHSA-3924-r96c-gp9w | low (CVSS 3.7) | 11.0.12 |

The `cross-spawn` advisories cover Windows command/argument injection when
spawning batch files or non-plain commands. ESLint can spawn processes during
lint/build, so this affected developer and CI hosts, not the deployed server.
The `minimatch` advisory is a low-impact matcher cache-key issue in the
TypeScript ESLint parser.

Remediation was limited to the lockfile: `npm update cross-spawn minimatch`
resolved `cross-spawn` to 7.1.2 inside ESLint's `^7.0.6` range and the nested
`minimatch` to 11.0.12 inside `@typescript-eslint/typescript-estree`'s
`^11.0.1` range. No manifest, override or major-version change was made. The
top-level `minimatch@3.1.5` is outside the advisory range and is unchanged.

| Check | Result |
|---|---|
| `npm audit` before | 2 findings: 1 critical, 1 low |
| `npm audit` after | **0 findings** |
| `npm audit --omit=dev` after | **0 findings** |
| `npm ci` | Lockfile-consistent; 308 packages; zero vulnerabilities |
| `npm run lint`, `typecheck`, `test:unit`, `build` | Passed; unit `17 passed`; build succeeded |
| Browser E2E | `45 passed, 1 skipped` (Nginx-only test) |
| Nginx E2E | `E2E-PROXY-002` `1 passed`; fail-closed origin checks passed |
| Backend guards | Ruff clean; `143 passed, 45 skipped` |

CI run `48329141416` on `b70f98d` passed `Backend checks`, `Frontend checks`,
`Browser E2E checks` and `Nginx E2E checks` with the updated lockfile.

Residual risk: CI has no automated audit/SCA gate, no production dependency or
container scan is approved, and this result is point-in-time. Independent
Security review remains outstanding. Release 0.2A remains **NOT READY**.

## 2026-12-10 release-control addendum

This addendum records concrete fixes for the residual risks carried since
2026-12-09. None of it is a release approval, independent review or production
authorisation. No protected container, production system or production database
was touched; all databases, certificates, identities and fixtures were
disposable or synthetic.

### A. OIDC transaction retention and `/auth/oidc/start` limiting

Migration `0007_oidc_transaction_retention`:

- adds `auth.oidc_transactions_expires_at` on `expires_at`;
- grants `DELETE` on the table only to `opspilot_session_fn_owner` and adds a
  `FOR DELETE` policy whose `USING (expires_at < now())` clause cannot remove a
  live transaction even if the function regresses;
- recreates `auth.create_oidc_transaction(...)` so each new login deletes at most
  100 already-expired rows, ordered by `expires_at`;
- keeps `opspilot_auth_login` unable to delete directly and preserves the
  `opspilot_auth` execute grant and `PUBLIC` revoke.

The cleanup is deliberately foreground and bounded: no scheduler, no unbounded
`DELETE`, no runtime role table access. The trade-off is that an idle deployment
keeps expired rows until the next login or an operator-run cleanup; the
production retention period and housekeeping schedule remain owner decisions.

Nginx now has a dedicated `opspilot_oidc_start` zone, an exact-match
`location = /api/v1/auth/oidc/start`, `OIDC_START_RATE`/`OIDC_START_BURST`
envsubst variables (image defaults `2r/m`, `20`) and `limit_req_status 429`.
The bucket is per source address and per Nginx instance; it is not a distributed
limiter and its defaults have not been load-tested.

### B-E. Configuration, observability, migration/recovery and CI

- **Configuration/secrets:** `APP_ENV` is restricted to four values; outside
  development the API rejects debug mode, placeholder secret markers, short
  secrets, a state secret equal to the CSRF secret, and loopback public/OIDC
  URLs. Tests cover each rejection and the development exception.
- **Observability:** FastAPI validates or generates `X-Request-ID`, binds it to
  structured logs, emits one access record per request and echoes it; the
  Next.js proxy validates/forwards it; Nginx replaces client input with
  `$request_id`. Logs remain stdout-only with no collector or alerting.
- **Migration/recovery:** `scripts/db/apply-migrations.sh` replaces hardcoded
  lists in CI and both E2E runners, applies only missing files, verifies each
  ledger row and supports `--check`. `scripts/db/verify-backup-restore.sh` runs a
  disposable dump/restore drill and verifies the ledger, six tables, forced RLS
  and the OIDC function. `RUNBOOK-003` documents the procedure. Off-site backup,
  PITR, RPO/RTO and migration locking are not implemented.
- **CI/release control:** `release/**` pushes and `workflow_dispatch` now trigger
  the workflow; one concurrency group covers push and PR for a branch; committed
  whitespace is checked with `git diff --check`; both `npm audit` modes run in the
  frontend job; the migration runner, ledger check and restore drill run in the
  backend job. The audit step is a lockfile gate, not an approved SCA or
  container-scanning policy.

### Executed evidence (local, 2026-12-10)

| Check | Command / environment | Result |
|---|---|---|
| Backend lint | `uv run ruff check apps/api tests` | `All checks passed!` |
| Default backend suite | `uv run pytest -q` | `175 passed, 49 skipped, 1 warning` (skips are the opt-in database suites) |
| Database suites | `RUN_DATABASE_INTEGRATION=1 RUN_IDENTITY_DATABASE_INTEGRATION=1 RUN_INVENTORY_DATABASE_INTEGRATION=1` against disposable PostgreSQL 16 Alpine | `49 passed in 42.14s` (6 RLS + 38 identity + 5 inventory) |
| Migration runner (fresh) | `scripts/db/apply-migrations.sh` in a disposable container | applied `0001`-`0007`, `ok: 0 already recorded, 7 applied, ledger verified` |
| Ledger verification | `scripts/db/apply-migrations.sh --check` | `ok: all 7 recorded migration(s) are applied and present` |
| Restore drill | `scripts/db/verify-backup-restore.sh` with `RESTORE_DRILL_DB=opspilot_restore_drill_local` | ledger and six sampled tables matched; forced RLS and OIDC function present; scratch database removed |
| Frontend lint/typecheck/build | `npm run lint`, `npm run typecheck`, `npm run build` in `apps/web` | passed (Next.js 15.5.29) |
| Frontend unit suite | `npm run test:unit` in `apps/web` | `21 passed` (includes request-ID forwarding/replacement) |
| Browser E2E | `powershell -ExecutionPolicy Bypass -File scripts/e2e/run-e2e.ps1` | `45 passed, 1 skipped` in 2.5m (skip is the Nginx-only `E2E-PROXY-002`) |
| Nginx gate | `bash scripts/ci/run-nginx-e2e.sh` | passed: `E2E-PROXY-002` `1 passed`; client `X-Request-ID` replaced with a 32-hex value; OIDC starts `302 302 302 429 429`; readiness and `/` `200`; fail-closed origin checks `503` |

These are local results for the worktree carrying this addendum. They are not CI
evidence for a reviewed commit, not independent review, and not release
acceptance. The commit's GitHub Actions run must be recorded before G-01, G-06
and G-26 to G-31 can move beyond `CI PENDING`.

### Decisions still required

| Decision | Owner |
|---|---|
| Production OIDC-transaction retention period and housekeeping schedule | Security/operations |
| Production `OIDC_START_RATE`/`OIDC_START_BURST` values from measured load | Operations |
| Production secret store, rotation and bootstrap procedure | Security/engineering |
| Log collection, retention, alerting and SLOs | Operations |
| Off-site backup, encryption, PITR, RPO/RTO and restore-window target | MD/operations |
| Migration locking, production change window and rollback authority | Release owner |
| Branch protection, required checks and review policy | Repository administrator/MD |

## 2026-12-11 verification and access-log correction

This addendum records the continuation from baseline `ae334b2`. It is
implementation evidence only. It does not approve the release, close an
independent review, or authorise production. The protected containers
(`opspilot-api-verify`, `opspilot-release-verify`, `uts-opspilot-db-1`),
production systems, PR #1, tags and deployment were not touched.

### Confirmed defects fixed

1. **OIDC query material leaked into access logs (security-relevant).** The
   default Uvicorn access log and the Nginx `log_format` both wrote the full
   request target. A local callback proved the log contained
   `code=<authorization-code>&state=<state>`. The short-lived code is still a
   credential during its lifetime, and the state/binding relationship should
   not be retained in logs. Fix: disable the `uvicorn.access` logger, because the
   application already emits one path-only structured record per request, and
   change the Nginx format to `"$request_method $uri $server_protocol"` with
   `request_id=$request_id` (dropping `$http_referer`). The Nginx gate now sends
   a sentinel query and fails if either log contains it.
2. **`RUNBOOK-003` could not be followed as written.** The restore-drill example
   used 9-character database passwords, but role provisioning rejects anything
   shorter than 16; it omitted the `pg_dump`/`pg_restore` client/server major
   match (a 17+ client emits `SET transaction_timeout = 0`, which a 16 server
   rejects) and lacked a database readiness wait before provisioning. The
   runbook now uses 16+ character synthetic passwords, documents the major-match
   rule, runs the migration/drill commands from `postgres:16-alpine`, and waits
   for `pg_isready`.
3. **The Nginx E2E script was not portable to this Git Bash host.** Global
   `MSYS_NO_PATHCONV=1` broke native `curl -o /dev/null`, while leaving it unset
   converted container paths. The global export is retained only for the MSYS
   case; the one command that needs bare container paths sets it inline. Process
   cleanup now tries `kill` before `taskkill`, because a Cygwin/MSYS PID is not
   always a Windows PID and `wait` on a survivor blocked the runner.
4. **CI drift on `ae334b2`.** Run `48534242970` failed Backend step 13 (restore
   drill: the runner's PostgreSQL 18 client against the pinned 16 server) and
   Browser step 8 (`playwright install --with-deps`, an apt package-list miss).
   Both jobs now run the database steps from `postgres:16-alpine` on the host
   network, and Chromium installation retries up to three times after
   `apt-get update`. The restore drill itself refuses a mismatched client major.

### Additional controls added

- `pip-audit==2.10.1` now audits the locked Python export in the Backend job.
  The export uses `--no-emit-project` so the local editable package is not
  audited as a dependency.
- `rhysd/actionlint:1.7.12` lints the workflow itself in the Backend job.
- Retention coverage now includes a row consumed but not yet expired, proving
  the cleanup predicate is `expires_at < now()` rather than "consumed".
- Production-configuration tests now cover the full fail-closed matrix
  (`APP_ENV`, debug, placeholder/short/shared secrets, loopback and malformed
  origins, cookie names/flags, scope and post-login path injection).
- Regression tests assert the Uvicorn access logger is disabled and that the
  Nginx format/script keep the sentinel check.

### Executed evidence (local, 2026-12-11)

| Check | Command / environment | Result |
|---|---|---|
| Backend lint | Linux `uv` container, `uv run ruff check apps/api tests` | `All checks passed!` |
| Default backend suite | Same container, `uv run pytest -q` | `205 passed, 49 skipped, 1 warning in 9.33s` |
| Identity/session PostgreSQL suite | Windows host, `RUN_IDENTITY_DATABASE_INTEGRATION=1 uv run pytest tests/test_identity_database.py -q` against disposable PostgreSQL 16 | `38 passed in 103.74s` |
| RLS + Inventory database suites | Linux container against disposable PostgreSQL 16 | `11 passed in 4.50s` |
| Migration runner (fresh) | `scripts/db/apply-migrations.sh` on empty disposable PostgreSQL 16 | `ok: 0 already recorded, 7 applied, ledger verified` |
| Ledger verification | `scripts/db/apply-migrations.sh --check` | all 7 recorded, applied and present |
| Restore drill | `scripts/db/verify-backup-restore.sh`, `RESTORE_DRILL_DB=opspilot_restore_drill_local` | client/server major 16; restored 7 migrations and all six sampled tables; scratch database removed |
| Migration failure/recovery drills | Recorded-but-missing file; deliberately failing migration | missing file fails; failing migration rolled back and left the ledger at 7; recovery `--check` passed |
| Retention catalog check | `psql` catalog queries after `0007` | functions owned by `opspilot_session_fn_owner`, `prosecdef`, `search_path=pg_catalog, auth`; `oidc_transactions_expires_at` index; `DELETE` only to session owner/migrator; forced RLS; delete policy `expires_at < now()` |
| Python dependency audit | `uv export --locked --no-hashes --no-emit-project` then pinned `pip-audit` | `No known vulnerabilities found` |
| Workflow lint | `rhysd/actionlint:1.7.12 .github/workflows/ci.yml` | exit 0, no findings |
| Frontend | `npm ci`, both `npm audit` modes, lint, typecheck, unit, build | 0 vulnerabilities; lint/typecheck passed; unit `21 passed`; build succeeded |
| Browser E2E | `powershell -ExecutionPolicy Bypass -File scripts/e2e/run-e2e.ps1` | `45 passed, 1 skipped`, `unexpected=0`, `flaky=0` in 3.5m; skip is the Nginx-only `E2E-PROXY-002` |
| Nginx gate | `bash scripts/ci/run-nginx-e2e.sh` (API in a container because this host cannot load the pinned SQLAlchemy native module) against real Nginx | `E2E-PROXY-002` `1 passed`; spoofed `X-Request-ID` replaced with 32 hex; sentinel query absent from Nginx and FastAPI logs; OIDC starts `302 302 302 429 429`; readiness and `/` `200`; missing/malformed origin `503 ORIGIN_NOT_CONFIGURED` |
| Local callback log probe | Uvicorn with `?probe_secret=SENTINEL` before/after the fix | before: 1 occurrence in the access log; after: 0, with only the path-only structured record |

### CI closure (2026-12-11)

The four implementation commits (`a06eb55` logging, `e7c866c` CI hardening,
`f201abf` tests, `9451a81` docs) were pushed to `release/0.2a-verification`.
Run [`48827861035`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48827861035)
failed the Backend step 13 and Browser step 10 provisioning steps with psql
exit code 3: the containerized steps forwarded only `PG*` variables, while
provisioning reads `APP_DB_PASSWORD`, `AUTH_DB_PASSWORD` and `POSTGRES_DB`
via `\getenv` inside the client container. Fix commit `b75dbdc` forwards the
three variables in both steps and asserts the forwarding in the project
contracts. Run
[`48830189684`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48830189684)
on `b75dbdc` then passed all four jobs (Backend 62s including pip-audit,
actionlint, the restore drill and the database suites without skips; Frontend
45s; Nginx 1m47s including the log-exclusion gate; Browser 3m14s). Duplicate
push/PR runs for the same SHA were cancelled by the branch concurrency group.
G-26 to G-31 are now **CI EVIDENCE** for the code commits; the run for the
commit carrying this record is the pending confirmation. This is CI evidence
only, not independent review.

### Current status

G-13 to G-16 (independent Security, Database, Backend/API and QA review) and
G-19 (release-owner go/no-go) remain **OPEN**. Release 0.2A remains
**NOT READY**.

### Decisions still required

| Decision | Owner |
|---|---|
| Independent Security/Database/Backend/QA review of the 2026-12-11 changes | Reviewers |
| Production OIDC-transaction retention period and housekeeping schedule | Security/operations |
| Production `OIDC_START_RATE`/`OIDC_START_BURST` values from measured load | Operations |
| Production secret store, rotation and bootstrap procedure | Security/engineering |
| Log collection, retention, alerting and SLOs (including confirmation that no access-log pipeline re-adds query strings) | Operations |
| Off-site backup, encryption, PITR, RPO/RTO and restore-window target | MD/operations |
| Migration locking, production change window and rollback authority | Release owner |
| Branch protection, required checks and review policy | Repository administrator/MD |

## What the 2026-11-30 evidence does and does not prove

The historical evidence supports:

- the listed unit/API checks passed in the recorded environment;
- the identity/session database functions and session lifecycle behaved as
  asserted in the disposable PostgreSQL suite;
- the tenant RLS suite observed scoped reads, cross-tenant denials, missing
  context denial and transaction-local GUC cleanup under `opspilot_app`;
- lint/typecheck/build passed for the recorded web revision;
- no browser E2E, live identity provider or production environment was used.

It does not prove:

- release readiness or production suitability;
- that every protected route is correctly protected;
- that browser login, expiry, logout, CSRF or denied-state UX work;
- that the Next.js proxy preserves all cookies/headers in a real browser;
- that independent Security, Database, Backend/API or QA review has passed;
- that the non-production acceptable residual risk is acceptable in production.

## Reconciliation rules

- The audit's non-production acceptance and the release gate's NOT READY verdict
  are retained in all future summaries.
- A later green CI run does not close a gate by itself; the relevant reviewer must
  assess the evidence. CI is necessary but not sufficient.
- No historical result is relabelled as a fresh result. A fresh run must record
  its own command, commit, environment, date and sanitized evidence.
- Any document that says Release 0.2A is ready without the above gates must be
  treated as incorrect until reconciled here and by the MD.

## 2026-12-11 FCC multi-agent review addendum

Role-mapped read-only reviewers (the literal `fcc-opencode`/`fcc-cline`
wrappers refuse to run in this environment: they require OpenCode 2 /
Cline 3.0.55+, which are not installed) reviewed HEAD `25063da`:
security/authentication (Linnaeus, `security-engineer`) and
database/QA (Banach, `qa-engineer`). Neither reviewer found a
Critical/High/Medium security defect; the database review found three
Medium documentation/privilege items. Codex independently validated
every finding against source before changing code. Disposition:

| Finding | Sev | Disposition |
|---|---|---|
| SEC-OC-01 non-ASCII nonce → unhandled 500 | Low, confirmed | Fixed: reject non-ASCII nonce before `compare_digest` (`oidc.py`); regression case added to `test_invalid_claims_are_rejected`. |
| SEC-OC-02 tenant 403 missing `no-store` | Low, confirmed | Fixed (`main.py`); header asserted in `test_authz.py`. |
| SEC-OC-03 Nginx `error_log warn` may embed query on upstream errors | Low, suspected | Not code-changed. Access-log claim qualified in the identity architecture; recorded as a residual for independent security review (G-29). |
| SEC-OC-04 proxy accepts any HTTPS redirect if issuer unset | Low, confirmed | Fixed: fail closed (null → 502) in `route.ts`; contract assertions added. |
| SEC-OC-05 loopback exact-match bypass (`localhost.`, `127.1`, decimal) | Low, confirmed | Fixed: trailing-dot normalisation plus IP-literal loopback detection (`config.py`); parametrised tests added. |
| SEC-OC-06 unhandled-exception traceback in logs | Low, suspected→validated | Fixed: log `error_type` only (`request_context.py`), matching `health.py`. |
| SEC-OC-07 client-secret length/equality out of scope | Info | No code change; documented in G-28. |
| DB-CL-01 stale CI-pending gate rows | Medium, confirmed | Fixed here: rows now cite run 48832809456 at `25063da`; hardening commits subsequently evidenced by run `48858535393` at `48ddd29`. |
| DB-CL-02 route register presented as current CI evidence | Medium, confirmed | Fixed: register demoted to a dated snapshot (see banner there); current evidence is this register. |
| DB-CL-03 SEC-001 scope silent on migration 0005 | Medium, confirmed | Fixed by clarification, not re-acceptance: SEC-001 now states 0005 is in the same residual scope pending independent review; no MD acceptance is fabricated. |
| DB-CL-04 `opspilot_app` retains DELETE (0002) | Medium, confirmed (no route uses DELETE) | Fixed by forward migration `0008_revoke_tenant_runtime_delete`; identity tests updated from RLS-row-hiding to privilege-denied (42501), plus a dedicated no-delete test. |
| DB-CL-05 identity fixture omits 0005 | Low, confirmed | Fixed: fixture applies 0001–0008 in order. |
| DB-CL-06 no one-shot tests for 0005/0007 | Low, confirmed gap | Fixed: one-shot tests added for 0005, 0007 and 0008. |
| DB-CL-07 restore drill compared count/six tables only | Low, confirmed | Strengthened: sorted version lists, ten tables, RLS summary both sides, function catalog identity (see G-30). |
| DB-CL-08 retention prune without `SKIP LOCKED` | Low, suspected | No SQL change (suspected only; modifying applied 0007 is not permitted). For independent Database review to disposition with a concurrency test. |
| DB-CL-09 default `PUBLIC` CONNECT not revoked | Low, suspected→validated | Fixed in provisioning script (revoke before explicit grants); contract test added. Existing databases need one provisioning re-run. |
| DB-CL-10 Playwright retry can mask flaky as green | Low, suspected | Fixed in CI: browser job asserts JSON `stats.flaky = 0` and `unexpected = 0`. |
| DB-CL-11 migrations 0001/0002 lack one-shot prechecks | Info | No action: applied migrations are never edited; BEGIN…COMMIT rollback is safe. |
| DB-CL-12 unvalidated `$version` interpolated into SQL | Info, confirmed | Fixed: runner accepts only `NNNN_[a-z0-9_]*` versions. |

CI evidence for the reviewed baseline: run
[`48832809456`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48832809456)
on `25063da` passed all four jobs (Backend `150151506636`, Frontend
`150151507182`, Nginx `150151507108`, Browser `150151507073`). The
hardening commits (`0650abd`, `9508596`, `90bd2bf`, `28b3456`) initially
failed run `48845344839` at `28b3456` (Backend restore-drill shell-quoting
defect; Nginx Chromium install blocked by the runner's unrelated Microsoft
apt source returning HTTP 403). After repairs `17c6e35` (drill quoting) and
`48ddd29` (Nginx apt source), run [`48858535393`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48858535393)
on `48ddd29` passed all four jobs (Backend `150242855609`, Frontend
`150242856120`, Browser `150242856060`, Nginx `150242856137`), including
the repaired drill, the no-skips database suites, the Nginx gate, and the
browser not-flaky assertion. This records CI execution evidence only: it
does not close any finding (SEC-OC-03 and DB-CL-08 remain open residuals)
and does not close any gate. No gate is closed by
this addendum: G-13 (Security), G-14 (Database), G-15 (Backend/API),
G-16 (QA) and G-19 (MD go/no-go) remain **OPEN** with human reviewers.
Release 0.2A remains **NOT READY**.

## 2026-12-12 remediation closure and release execution addendum

Managing Director decision (2026-12-12): SEC-001 acceptance is explicitly
extended from migrations `0001`–`0003` to `0001`–`0005`, limited to
non-production Release 0.2A with synthetic/test data only (see
`docs/security/SEC-001-tenant-guc-residual-risk.md`, MD extension section).
The extension resolves DB-CL-03 and the G-13/G-14 condition concerning
migration `0005`. All other risk boundaries and production blockers are
preserved; production remains **NOT READY**.

Remediation landed in commit
[`13527aa`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/commit/13527aa6fcee5314a033d376a715c273274bdb10)
on `release/0.2a-verification`:

| Finding | Disposition | Evidence |
|---|---|---|
| SEC-OC-03 | Closed (remediation) | Callback `error_log crit` + sentinel probe in the Nginx E2E gate; before/after probe logs (16 → 0 sentinel hits on a real 502). |
| G13-03 | Closed | Issuer fail-closed documentation verified against `route.ts`. |
| DB-CL-08 / G14-01 | Closed (remediation) | Forward migration `0009` (`FOR UPDATE SKIP LOCKED`), concurrency + one-shot + contract tests; migrations `0001`–`0008` unchanged. |
| G14-06 | Closed | `infra/db/README` corrected to migrations `0001`–`0009`. |
| BE15-01 | Closed | Docs/OpenAPI registered only in `development`; condition: set `APP_ENV` explicitly outside development. |
| BE15-02 | Closed | Empty PATCH rejected (422 `EMPTY_UPDATE`) before any store write/audit. |
| BE15-03 | Closed | Audit `request_id` bound from the request correlation context (unit-tested; e2e DB assertion tracked as follow-up). |
| DB-CL-03 | Closed by UTS management decision | SEC-001 extension recorded above (2026-12-12). |

Independent final reviews of the remediation diff (role-mapped read-only
reviewers; Codex validated findings in source) each returned
CONDITIONAL PASS for the non-production scope — G-13 (Security), G-14
(Database), G-15 (Backend/API) — with conditions discharged by the MD
SEC-001 extension and the CI evidence below. Local evidence recorded with
the commit: default suite 217 passed / 55 skipped (opt-in DB suites),
project contracts 24 passed, Ruff clean after a formatting-only fix.

CI evidence for the remediation commit: run
[`48887540647`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48887540647)
(push event) on `13527aa` completed **success** — Backend `150345269181`,
Frontend `150345268772`, Nginx E2E `150345269253`, Browser E2E
`150345269196`. The parallel PR-triggered run `48887514021` was cancelled
by workflow concurrency and superseded by the push run on the same SHA;
no job failed. This is CI execution evidence on the exact commit; the
Nginx gate includes the SEC-OC-03 sentinel probe and the Backend job
includes the database integration suites.

Gate status after this addendum: the remediation findings above are
closed for the restricted non-production scope. Production readiness
remains **NOT READY** (SEC-001 GUC design assessed for production,
shared-process credential separation G13-01, audit-actor derivation,
runner locking/checksums, production backup/PITR, fail-closed
environment defaults). Formal Release 0.2A release within the restricted
scope requires the MD G-19 go/no-go record; no production deployment,
merge, or tag is authorised by this addendum.

## Formal Release 0.2A record — MD G-19 GO (2026-12-12)

- **Decision:** The Managing Director recorded a **G-19 GO** decision on
  **2026-12-12** for Release 0.2A within its restricted non-production
  scope. This satisfies the G-19 go/no-go record required by the addendum
  above.
- **Released scope:** the identity/session boundary and Inventory Core as
  implemented and CI-verified at `13527aa` (run `48887540647`, all four
  jobs) and recorded at `e58295e` (run `48888503368`, all four jobs) on
  `release/0.2a-verification`. Non-production only; synthetic/test data
  only; no production deployment and no sensitive tenant data.
- **Production restrictions retained (unchanged):** production readiness
  remains **NOT READY**. SEC-001 tenant-GUC design, shared-process
  credential separation (G13-01), audit-actor derivation, migration
  runner locking/checksums, production backup/PITR/RPO, fail-closed
  environment defaults, and production identity provider/hosting all
  remain open pre-production gates. Release 0.2 (full) is not approved
  by this decision.
- **Version/tag conventions inspected:** the only existing tag is
  `v0.1.0`; `pyproject.toml` and `apps/web/package.json` still carry
  version `0.1.0` and were not bumped for 0.2A. This section is the
  prepared formal Release 0.2A record. No new tag is created by this
  assessment; PR #1 is not merged and nothing is deployed.
- **Next phase:** post-0.2A MVP completion (capability assessment and
  prioritised backlog), without reopening Release 0.2A.
