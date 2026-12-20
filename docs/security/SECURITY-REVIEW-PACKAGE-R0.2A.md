# Release 0.2A security-review package

> **Historical security review package.** Prepared evidence is not a signed independent approval and does not certify the current product for production. See [current security position](README.md).

**Status:** Prepared for independent review. This package is **not** a security
approval, not a QA approval, and not a release acceptance. Release 0.2A remains
**NOT READY** until an independent reviewer records a verdict and the Managing
Director retains final release authority.

**Date:** 2026-12-11 (original package 2026-11-30; SEC-02 2026-12-08;
dependency-audit and malformed-input addenda 2026-12-09; release-control addendum
2026-12-10; access-log and CI-hardening addendum 2026-12-11)
**Scope:** the identity/session and Inventory Core slice committed on
`release/0.2a-verification`, plus the 2026-12-10 retention, rate-limit,
configuration, observability, migration/recovery and CI changes and the
2026-12-11 access-log correction and lockfile audits
**Base:** `02c5cb8` (Release 0.1)
**Current gate register:** [Release 0.2A gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md)

## 1. What to review

| Area | Files |
|---|---|
| OIDC discovery, JWKS, ID-token validation | `apps/api/opspilot_api/oidc.py` |
| Login/callback/session/logout routes | `apps/api/opspilot_api/auth.py` |
| Session, CSRF, cookie, PKCE helpers | `apps/api/opspilot_api/security.py` |
| DB-backed auth functions | `apps/api/opspilot_api/auth_store.py` |
| Principal/CSRF/Origin dependencies | `apps/api/opspilot_api/dependencies.py` |
| Permission and tenant-context boundary | `apps/api/opspilot_api/authz.py` |
| Profile and organisation discovery | `apps/api/opspilot_api/me.py`, `tenant_store.py` |
| Configuration validation | `apps/api/opspilot_api/config.py` |
| Session/auth engines | `apps/api/opspilot_api/db.py` |
| DB schema, roles, RLS | `infra/db/migrations/0003_identity_session_foundation.sql`, `0004_oidc_transaction_store.sql`, `0006_oidc_browser_binding.sql`, `infra/db/provision/10_provision_roles.sql` |
| Same-origin proxy | `apps/web/src/app/api/v1/[...path]/route.ts` |
| Tests | `apps/api/tests/test_oidc.py`, `test_auth_api.py`, `test_authz.py`, `tests/test_identity_database.py`, `tests/test_database_rls.py` |

The superseded draft `0003_identity_control_plane.sql` is archived at
`docs/architecture/archive/0003_identity_control_plane.unapproved.sql` and must
not be executed. Do not review it as the current migration.

## 2. Trust boundaries

- Browser is untrusted. The Next.js proxy is **not** a security boundary; it
  forwards only an explicit allowlist and never injects identity headers.
- FastAPI validates the OIDC ID token and owns all session/CSRF/authorization
  decisions. Direct calls to the API receive the same checks.
- The auth DB pool uses `opspilot_auth_login`, which can execute reviewed
  `auth.*` `SECURITY DEFINER` functions but cannot read auth tables directly.
- The tenant DB pool uses `opspilot_app`, a non-superuser, non-`BYPASSRLS` role.
- Tenant context (`app.tenant_id`, `app.user_id`) is set transaction-locally only
  after session validation, identity resolution, active membership, and a
  permission check. It is **not** authentication; SQL under the tenant role can
  still set custom GUCs. This residual is recorded in `SEC-001` and accepted by
  the MD for Release 0.2A non-production implementation.

## 3. Implemented controls

- OIDC Authorization Code + PKCE S256 with single-use, database-backed state.
  Discovery must advertise `S256` in `code_challenge_methods_supported`; missing,
  malformed, empty or non-S256 metadata fails closed before an authorization
  redirect and is never downgraded to `plain` (SEC-02).
- Each transaction is bound to the initiating browser by a 256-bit CSPRNG value
  returned as a short-lived, host-only, `HttpOnly`, `SameSite=Lax` cookie scoped
  to the callback directory (`Secure` and a `__Secure-` name outside local HTTP).
  Only its SHA-256 digest is stored. Consumption is atomic and requires both the
  state digest and the binding digest; a missing, mismatched, expired or replayed
  binding fails closed and a mismatch consumes nothing.
- State stored as a SHA-256 digest; PKCE verifier stored AES-GCM encrypted;
  nonce, safe return path, and request ID persisted; 10-minute DB-derived expiry.
- ID-token validation: configured issuer, audience/authorized party, signature
  against discovered JWKS, expiry/not-before, nonce, and asymmetric algorithms
  only. JWKS refresh on unknown `kid`; no arbitrary discovery/JWKS fetch.
- Opaque 256-bit session token in an `HttpOnly`, `Secure` (outside local HTTP),
  `SameSite=Lax`, `Path=/`, host-only cookie. Only a SHA-256 digest is stored.
- 30-minute idle and 12-hour absolute expiry, both derived by the database.
- Rotation and revocation functions use row locks; rotation is single-use.
- CSRF token derived from the session secret and bound to the session; unsafe
  methods require a matching token and an exact trusted `Origin`.
- Login failures are generic; no email linking, no just-in-time accounts, no
  public provisioning.
- Authenticated JSON responses set `Cache-Control: no-store`; redirects already
  set no-store.
- Auth tables enable and force RLS; dedicated `NOLOGIN` function owners hold the
  policies and column grants; audit writes fail closed.
- Expired OIDC transactions are pruned in bounded batches (100 per new login) by
  migration `0007`, with an expiry index and an owner-only delete policy limited
  to `expires_at < now()`. The runtime login role still cannot delete directly.
- `GET /api/v1/auth/oidc/start` has a dedicated configurable Nginx bucket
  (default `2r/m`, burst `20`, `429` on excess); general API/web buckets are
  unchanged.
- Outside development the API rejects unknown `APP_ENV` values, debug mode,
  placeholder secret markers, short or shared state/CSRF secrets, and loopback
  public/OIDC URLs.
- Nginx replaces client `X-Request-ID` with `$request_id`; FastAPI validates or
  generates an ID, binds it to structured logs, emits method/path/status/duration
  only (no query string or credentials) and echoes it.

## 4. Executed evidence

Commands were run from the repository root on 2026-11-30:

| Command | Result |
|---|---|
| `uv run pytest apps/api/tests tests -q` | **78 passed, 34 skipped** (opt-in DB suites) |
| `uv run ruff check apps/api tests` | passed |
| `$env:RUN_IDENTITY_DATABASE_INTEGRATION="1"; uv run pytest tests/test_identity_database.py -q` | **29 passed** against disposable PostgreSQL 16 Alpine |
| `$env:RUN_DATABASE_INTEGRATION="1"; uv run pytest tests/test_database_rls.py -q` | **5 passed** against a disposable provisioned PostgreSQL 16 Alpine container |
| `npm run lint`, `npm run typecheck`, `npm run build` in `apps/web` | passed |

The identity DB suite covers migrations `0001`-`0004` and `0006`, one-time OIDC
transaction consumption/expiry, browser-binding mismatch/replay rejection,
session validation/expiry/rotation/concurrent rotation/revocation,
duplicate-identity fail-closed behavior, and runtime-role denial.
The RLS suite covers missing/empty/malformed context, self-membership discovery,
cross-tenant denial, and transaction-local GUC cleanup. Disposable containers
were removed; no persistent database was modified.

### SEC-02 addendum (2026-12-08)

SEC-02 changes OIDC discovery only: `OidcProvider.discover()` requires
`code_challenge_methods_supported` to be a non-empty list of strings containing
the exact value `S256`. Missing, malformed, empty, lowercase or otherwise
non-S256 metadata raises `OidcDiscoveryError` before `/auth/oidc/start` persists
a transaction or redirects, and `build_authorization_url()` re-checks the
advertised method as defence in depth. Discovery transport, HTTP-status and JSON
failures remain generic; neither the provider URL nor response body is returned
to the client. No schema or browser-facing behaviour changed.

| Command | Result |
|---|---|
| `uv run pytest apps/api/tests/test_oidc.py apps/api/tests/test_auth_api.py tests/test_project_contracts.py -q` | **89 passed, 1 warning in 3.79s** |
| `uv run pytest -q` | **143 passed, 45 skipped, 1 warning in 3.68s** (skips are the opt-in database suites) |
| `$env:RUN_IDENTITY_DATABASE_INTEGRATION="1"; uv run pytest tests/test_identity_database.py -q` | **34 passed in 43.05s** against disposable PostgreSQL 16 |
| `uv run ruff check apps/api tests` | `All checks passed!` |
| GitHub Actions run [`48066871011`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48066871011) on `52cb553` | `Backend checks`, `Frontend checks` and `Browser E2E checks` all `success` |

These are implementation results, not Security, Backend/API or QA approval.
Release 0.2A remains **NOT READY**.

### Dependency audit remediation (2026-12-09)

A fresh `npm audit` from `apps/web` reported two findings at the start of this
task. Both were development-only tooling; neither is part of the Next.js
production runtime bundle. They were resolved by a lockfile-only update.
`package.json`, its dependency ranges and the existing `postcss` override were
not changed.

| Package | Before | Dependency path | Advisories | Severity | Fixed in | After |
|---|---|---|---|---|---|---|
| `cross-spawn` | 7.0.6 | `eslint@9.39.5` (direct dev dependency) -> `cross-spawn@7.0.6` | CVE-2026-137199 / GHSA-ghv9-86vm-4v8m; CVE-2026-137198 / GHSA-m6qr-m48x-3xhh; CVE-2026-137197 / GHSA-w3gc-668g-rf8f | npm audit reports **critical** (one critical and two high advisories) | 7.1.0 for the first two; 7.1.1 for the third | 7.1.2 |
| `minimatch` | 11.0.9 | `eslint-config-next@15.5.29` -> `@typescript-eslint/parser@8.74.0` -> `@typescript-eslint/typescript-estree@8.74.0` -> `minimatch@11.0.9` | CVE-2026-141514 / GHSA-3924-r96c-gp9w | **low** (CVSS 3.7) | 11.0.10 | 11.0.12 |

The `cross-spawn` advisories concern command/argument injection on Windows when
spawning batch files, backslash-before-quote handling, and commands that are not
plain program names or paths. ESLint can spawn processes during lint/build, so
the finding is relevant to developer and CI machines even though it is not a
deployed server dependency. The `minimatch` advisory concerns shared matcher
cache-key weighting in the TypeScript ESLint parser's file matching; it is a
low-impact development-tooling issue.

Remediation:

- Ran `npm update cross-spawn minimatch` in `apps/web`; npm resolved
  `cross-spawn` to 7.1.2 within ESLint's `^7.0.6` range and the nested
  `minimatch` to 11.0.12 within `@typescript-eslint/typescript-estree`'s
  `^11.0.1` range.
- The lockfile changes only those two resolved versions and their integrity
  hashes. No `npm audit fix --force`, no new override/resolution and no
  major-version change was used.
- The top-level `minimatch@3.1.5` used by ESLint and `@eslint/eslintrc` is
  outside the advisory range and was left unchanged.
- Both affected packages are marked `dev: true` in the lockfile. The production
  dependency audit (`npm audit --omit=dev`) reports zero findings.

| Check | Command | Result |
|---|---|---|
| Audit before | `npm audit` in `apps/web` | 2 findings: 1 critical (`cross-spawn`), 1 low (`minimatch`) |
| Audit after | `npm audit` in `apps/web` | **0 findings** |
| Production audit after | `npm audit --omit=dev` in `apps/web` | **0 findings** |
| Lockfile-consistent install | `npm ci` in `apps/web` | 308 packages installed; `found 0 vulnerabilities` |
| Frontend checks | `npm run lint`, `npm run typecheck`, `npm run test:unit`, `npm run build` | passed; unit suite `17 passed`; production build succeeded |
| Browser E2E | `scripts/e2e/run-e2e.ps1` | `45 passed, 1 skipped` (the Nginx-only `E2E-PROXY-002`) |
| Nginx E2E | `bash scripts/ci/run-nginx-e2e.sh` | `E2E-PROXY-002` `1 passed`; fail-closed origin checks passed |
| Backend guards | `uv run ruff check apps/api tests`; `uv run pytest -q` | Ruff clean; `143 passed, 45 skipped` |
| CI | GitHub Actions run [`48329141416`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48329141416) on `b70f98d` | `Backend checks`, `Frontend checks`, `Browser E2E checks` and `Nginx E2E checks` all `success` |

Remaining limitations: CI now runs both `npm audit` modes on every frontend
build, but no broader dependency/SCA or container-scanning policy is approved.
This result is point-in-time and must be repeated before release. Independent
Security review of the dependency disposition remains outstanding. Release 0.2A
remains
**NOT READY**.

### OIDC callback and CSRF input hardening (2026-12-09)

Two malformed-input defects were reproduced and corrected. Neither allowed a
session to be issued and neither bypassed a control; both turned hostile or
corrupt client input into an unhandled exception and HTTP 500 response.

1. **Non-ASCII or unbounded callback values raised before validation.**
   `/api/v1/auth/oidc/callback` passed the request `state` and the
   browser-binding cookie through `state_digest()` / `binding_digest()`, which
   called `.encode("ascii")`. Because digest arguments are evaluated before the
   database call, an unauthenticated request with `state=caf\u00e9` (or a
   non-ASCII binding cookie) raised `UnicodeEncodeError` and produced HTTP 500
   instead of the generic failure redirect. The values were also unbounded
   before hashing. The same request could not authenticate and did not consume a
   legitimate transaction, so the defect was availability/robustness only.
2. **Non-ASCII CSRF header raised inside the constant-time compare.**
   `verify_csrf_token()` passed the `X-CSRF-Token` header directly to
   `hmac.compare_digest()`, which raises `TypeError` for non-ASCII text. An
   authenticated client sending a malformed token therefore received HTTP 500
   from an unsafe request instead of HTTP 403 `CSRF_REJECTED`.

Correction:

- Added `is_well_formed_oidc_value()`, which accepts only non-empty, bounded
  (256 characters), printable ASCII. Generated state and binding values are
  43-character `secrets.token_urlsafe(32)` strings, so valid traffic is
  unaffected and the bound is far above the real value. The callback rejects
  malformed `state` or binding before hashing and returns the existing generic
  failure redirect; the legitimate transaction remains unconsumed.
- `verify_csrf_token()` now rejects empty, over-128-character or non-ASCII
  tokens before `compare_digest`, so malformed headers fail closed as 403.
  Valid tokens are 43 characters, unchanged comparison remains constant-time,
  and the digest comparison was not weakened.
- No dependency, schema, cookie or route change was made. Logging stays a fixed
  reason code and never includes the submitted value.

Deterministic regression coverage:

- Parameterised callback test with `caf\u00e9`, an embedded newline and a
  4096-character state: expects HTTP 303 with `auth_error=1`, no session cookie,
  the legitimate transaction still present, and a subsequent legitimate
  callback succeeding.
- Unit matrix for `is_well_formed_oidc_value()` (valid, boundary, oversized,
  non-ASCII, newline, empty, `None`) and non-ASCII/oversized CSRF tokens.
- A future-dated `nbf` ID token is now asserted rejected. `joserfc` already
  validated `nbf`; this is coverage only, not a code change.

| Command | Result |
|---|---|
| `uv run pytest apps/api/tests/test_auth_api.py apps/api/tests/test_oidc.py -q` | **78 passed, 1 warning in 3.41s** |
| `uv run pytest -q` | **148 passed, 45 skipped, 1 warning in 3.88s** (skips are the opt-in database suites) |
| `uv run ruff check apps/api tests` | `All checks passed!` |
| `npm run lint`, `npm run typecheck`, `npm run test:unit`, `npm run build` in `apps/web` | passed; unit suite `17 passed`; production build succeeded |
| Browser E2E | `scripts/e2e/run-e2e.ps1`: **45 passed, 1 skipped** (the Nginx-only `E2E-PROXY-002`) |
| Nginx E2E | `bash scripts/ci/run-nginx-e2e.sh`: `E2E-PROXY-002` **1 passed**; fail-closed origin checks passed |
| CI | GitHub Actions run [`48340768503`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48340768503) on `06967af`: `Backend checks`, `Frontend checks`, `Browser E2E checks` and `Nginx E2E checks` all `success` |

Residual risks and limitations not changed by this correction:

- The malformed-callback path returns the generic failure redirect without
  clearing the binding cookie (only the consumed path does). The cookie is a
  short-lived, host-only, non-credential binding value; no transaction is
  consumed on that path.

These are implementation results, not independent Security approval. Release
0.2A remains **NOT READY**.

### 2026-12-10 release-control addendum

The two residuals above were addressed after the 2026-12-09 record:

- Migration `0007` prunes at most 100 expired transactions per new login, adds an
  `expires_at` index and limits the function owner's delete policy to expired
  rows. The runtime login role remains unable to delete directly.
- Nginx gained a dedicated configurable bucket for exactly
  `GET /api/v1/auth/oidc/start`, returning `429` after its burst.
- Production configuration now rejects unknown environments, debug mode,
  placeholder/shared/short secrets and loopback origins outside development.
- Request correlation is validated end to end and the FastAPI structured access
  record carries method, path, status and duration without query strings or
  credentials. **Correction (2026-12-11):** the default Uvicorn access log and
  the Nginx access format still wrote the full request target, including the
  OIDC callback `code` and `state`. That leak is fixed in the 2026-12-11
  addendum below; the earlier claim applied only to the application record.

| Command | Result |
|---|---|
| `uv run ruff check apps/api tests` | `All checks passed!` |
| `uv run pytest -q` | **175 passed, 49 skipped, 1 warning** |
| Database suites against disposable PostgreSQL 16 Alpine | **49 passed in 42.14s** (6 RLS + 38 identity + 5 inventory) |
| Migration runner / `--check` | 8 migrations applied from empty (including `0008_revoke_tenant_runtime_delete`); all 8 recorded and present. The version interpolated into ledger SQL is shape-validated (DB-CL-12), and provisioning revokes the default `PUBLIC` CONNECT grant (DB-CL-09). |
| Restore drill | ledger, six tables, forced RLS and OIDC function verified; scratch database removed |
| `npm run lint`, `typecheck`, `test:unit`, `build` | passed; unit suite **21 passed** |
| Browser E2E | **45 passed, 1 skipped** (Nginx-only test) |
| Nginx gate | `E2E-PROXY-002` passed; request ID replaced; OIDC starts `302 302 302 429 429`; unrelated routes `200` |

Remaining limitations for the reviewer:

- Cleanup is foreground and unscheduled; an idle deployment retains expired rows
  until the next login. The production retention period and schedule are not
  decided.
- The rate limit is per Nginx instance and in-memory, its defaults are not
  load-tested, and a shared limiter is still required for multi-instance scale.
- Off-site backup, PITR, RPO/RTO, log collection/alerting and branch protection
  remain unimplemented or owner decisions.
- These results are local for the addendum worktree; the commit's CI run must be
  recorded before they are CI evidence.

### 2026-12-11 access-log correction and CI hardening

**Confirmed security-relevant defect: OIDC query material in access logs.** The
application's structured `http_request_completed` record never included a query
string, but two other sinks did:

- Uvicorn's default `uvicorn.access` logger wrote lines such as
  `GET /api/v1/auth/oidc/callback?code=...&state=...`.
- The Nginx `log_format` used `"$request"`, which includes the query string, and
  `$http_referer`.

A short-lived authorization code is a credential while valid, and retaining the
state/binding pair in logs widens replay and correlation exposure. The fix
disables the `uvicorn.access` logger, because the middleware already emits one
path-only structured record per request, and changes the Nginx format to
`"$request_method $uri $server_protocol"` with `request_id=$request_id`. The
Nginx E2E gate now sends a sentinel query, asserts it is absent from both logs,
and asserts the probe's request ID and the path-only API record are present.

**Additional CI security controls:**

- `pip-audit==2.10.1` audits the locked Python export in the Backend job. The
  export omits the local project (`--no-emit-project`) so the workspace package
  is not mistaken for an installed dependency.
- `rhysd/actionlint:1.7.12` lints the workflow file itself.
- The database steps run from a `postgres:16-alpine` client on the host network,
  so the client major cannot drift from the pinned server major. The restore
  drill fails fast on a mismatch instead of mid-restore.
- `RUNBOOK-003` was corrected to use provisioning-compatible passwords, a
  database readiness wait and matching client/server majors.

| Check | Result |
|---|---|
| `uv run ruff check apps/api tests` | `All checks passed!` |
| `uv run pytest -q` | `205 passed, 49 skipped, 1 warning` |
| Identity/session PostgreSQL suite | `38 passed in 103.74s` |
| RLS + inventory database suites | `11 passed in 4.50s` |
| Python audit | `No known vulnerabilities found` |
| Frontend `npm audit` (both modes) | 0 findings |
| Frontend lint/typecheck/unit/build | passed; unit `21 passed` |
| Browser E2E | `45 passed, 1 skipped`, no unexpected or flaky tests |
| Nginx gate | `E2E-PROXY-002` passed; spoofed request ID replaced; sentinel query absent from both logs; OIDC starts `302 302 302 429 429` |
| Workflow lint | actionlint clean |

Remaining limitations:

- CI logs may still contain query strings added by future middleware or a
  hosting/load-balancer access log. The regression gate covers this repository's
  Nginx and FastAPI paths only; the production log pipeline needs its own
  sanitisation decision.
- The Python audit is a lockfile gate, not an approved vulnerability-management
  or container-scanning policy.
- Local results were subsequently confirmed in CI: run
  [`48827861035`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48827861035)
  exposed a defect in the new containerized provisioning steps (only `PG*`
  variables were forwarded, so provisioning's `\getenv` reads failed inside
  the client container); fix `b75dbdc` forwards `APP_DB_PASSWORD`,
  `AUTH_DB_PASSWORD` and `POSTGRES_DB` and adds contract assertions. Run
  [`48830189684`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/48830189684)
  on `b75dbdc` passed all four jobs, including the Nginx log-exclusion gate.
  Independent Security review remains outstanding. Release 0.2A remains
  **NOT READY**.

## 5. Known limitations and open questions for the reviewer

1. **Session rotation is committed and CI-verified, but unreviewed.** `POST
   /api/v1/auth/renew` exposes `AuthStore.rotate_session` with session,
   Origin and CSRF checks. API and browser tests pass locally and in CI run
   `47622254409`; independent review is still required; determine whether the
   contract is acceptable for 0.2A.
2. **OIDC state browser binding (SEC-01) is implemented, not review-approved.**
   The callback now requires a short-lived browser-binding cookie as well as the
   single-use state (migration `0006_oidc_browser_binding`). Missing, mismatched,
   expired and replayed bindings fail closed, and a mismatched binding does not
   consume the transaction. Independent Security review of the cookie scope,
   one-time consumption and failure paths is still required.
3. **OIDC discovery S256 enforcement (SEC-02) is implemented, not
   review-approved.** Discovery now fails closed unless
   `code_challenge_methods_supported` is a non-empty string list containing the
   exact value `S256`; missing, malformed, empty, or non-S256 metadata and
   discovery transport/JSON failures produce generic errors with no redirect and
   no provider detail in the response. Independent Security review of the
   validation and failure paths remains required.
4. **Custom GUC tenant context remains caller-settable by arbitrary SQL** under
   `opspilot_app`. Accepted as a documented residual for 0.2A; not a substitute
   for authentication. See `SEC-001`.
5. **Browser E2E evidence is local and unaccepted.** A Playwright/Chromium run
   against the deterministic OIDC stub passed `28` auth/tenant tests twice on
   2026-12-02. A later local run on 2026-12-06 passed `43` tests (29 auth/tenant
   + 14 inventory, including owner and mobile accessibility and the
   `E2E-ERROR-002` database-outage recovery). CI browser runs have since
   executed and passed, but raw artifacts were not retained/sanitized and
   independent QA review is outstanding. Multiple simultaneous `Set-Cookie`
   headers are now covered locally by `E2E-PROXY-003` and a route-handler
   integration matrix, with CI run `48270423502` on `1849319` passing Backend,
   Frontend and Browser E2E (2026-12-09).
6. **`SESSION_COOKIE_SECURE=true` is the fail-safe default**, so local HTTP
   browser login requires explicitly setting it to `false`. Production
   configuration rejects `false` and non-`__Host-` cookie names.
7. **No real identity provider is configured.** All OIDC evidence uses a
   controlled in-process issuer with generated keys and `httpx.MockTransport`.
8. **Lockfile audits run in CI but are still point-in-time.** The `Frontend
   checks` job runs `npm audit --audit-level=low` and
   `npm audit --omit=dev --audit-level=low`; the `Backend checks` job runs
   `pip-audit==2.10.1` against the locked Python export. A finding fails the job.
   No production dependency, container-image or SBOM scanning policy is approved,
   so the gate is limited to the lockfile at build time.
9. **Abuse limits and transaction retention are implemented but not
   review-approved.** `/auth/oidc/start` has a dedicated per-instance Nginx
   bucket (default `2r/m`, burst `20`, `429`) and migration `0007` prunes bounded
   expired transactions. Remaining risks are the absence of a distributed
   limiter, load-tested values, and a scheduled production cleanup; an idle
   deployment retains expired rows until the next login.
10. **Observability is local-only.** Request IDs are validated end to end and
    structured access logs are emitted, but there is no collector, dashboard,
    alerting, retention policy or tested on-call procedure.

## 6. Suggested review questions

- Can any unauthenticated request reach a protected route or set tenant context?
- Can a caller select an account, organisation, role, or permission?
- Are state, nonce, PKCE, issuer, audience, signature, algorithm, expiry, and key
  rotation validated with fail-closed behavior?
- Can a stolen or replayed session/hash, expired session, revoked session, or
  logged-out cookie be used on the next request?
- Are CSRF and Origin checks applied to every unsafe method, including logout?
- Can the runtime roles read auth tables, assume function owners, or provision
  accounts/identities?
- Are secrets, raw tokens, session digests, codes, or full claims absent from
  responses, logs, and audit detail?
- Does the Next.js proxy forward only the allowed paths and avoid identity
  injection?

## 7. Explicit non-claims

This package does not claim: security approval, QA approval, release readiness,
production suitability, provider selection, browser verification, or
independently verified database isolation. Those remain separate authorities and
gates. Record the review verdict, date, reviewer, and any findings in the
project review record rather than editing this package to imply approval.

## 8. 2026-12-11 FCC multi-agent review (pre-review hardening)

At HEAD `25063da`, role-mapped read-only reviewers returned seven
security findings (SEC-OC-01 to SEC-OC-07: six Low, one Info; none
Critical/High/Medium). Codex validated each against source. Fixed in
`0650abd` (SEC-OC-01 non-ASCII nonce, SEC-OC-02 403 `no-store`,
SEC-OC-04 proxy fail-closed on unconfigured issuer, SEC-OC-05 loopback
spellings, SEC-OC-06 exception-log `error_type` only), with regression
tests. SEC-OC-03 (Nginx `error_log` may embed the request line on
upstream errors) remains a suspected residual for the independent
reviewer; SEC-OC-07 (client-secret length/equality) is Info/no-action.
On the database side, migration `0008` revokes the tenant-runtime
`DELETE` grant (DB-CL-04) and SEC-001 now explicitly records migration
`0005` in the forgeable-GUC residual scope pending independent review,
without claiming any MD re-acceptance (DB-CL-03). Full dispositions are
in the FCC addendum of
`docs/quality/RELEASE-0.2A-GATE-RECONCILIATION.md`. This section records
engineering fixes only; gate G-13 remains OPEN and this package still
makes none of the approval claims in section 7.
