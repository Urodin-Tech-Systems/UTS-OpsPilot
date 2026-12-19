# QA-001 Independent Test Strategy

> **QA policy and historical baseline.** This document retains the original QA requirements and traceability. Its milestone status/counts are not current. Use the [quality index](README.md) for current evidence.

**Project:** UTS OpsPilot foundation
**Role:** QA-001, independent quality assurance
**Scope:** Review requirements and implementation; maintain project-level checks under `tests/` and QA evidence under `docs/quality/`. The API suite under `apps/api/tests/` is owned by its implementation team and is not changed here.
**Status:** Release 0.1 QA assessment remains OPEN / NOT APPROVED by QA. The Managing Director separately declared Release 0.1 complete and published at `02c5cb8` / `v0.1.0`; that release decision is recorded below and does not convert this independent QA assessment into a PASS.

**Release 0.2A status: NOT READY.** This verdict is explicitly retained and nothing in this document clears it. The current gate register is [RELEASE-0.2A-GATE-RECONCILIATION.md](RELEASE-0.2A-GATE-RECONCILIATION.md). QA-001 was reconciled on 2026-11-26 against an independent architecture/security review performed with **Nemotron 3.5 Super VL Free**. That review's findings are reviewer opinions recorded for traceability; they are not QA execution evidence and confer no approval. Repository-verified facts are labelled as such and come from direct inspection of the worktree and Git state.

## Quality approach

Use the MVP scope and project architecture/security requirements as the acceptance baseline. Trace Must requirements to observable evidence. Separate static configuration checks from tests requiring a running API, browser, or PostgreSQL database. Source checks can detect missing declared safeguards but do not prove runtime enforcement. Use synthetic identities and disposable data for integration/security testing.

Repository-level commands:

```powershell
uv run pytest apps/api/tests tests
uv run ruff check apps/api tests
docker compose --env-file .env.example config --quiet
```

Web checks, from `apps/web`:

```powershell
npm run lint
npm run typecheck
npm run build
npm audit
```

Evidence in this revision reflects the latest reported Linux Docker runner and live-stack observations. The full Python suite, Ruff, compileall, frontend checks, audit, and live endpoint checks are recorded as verified results from that runner/session; this document-only update did not rerun them. A successful build is not proof of browser behavior or API integration correctness.

## Requirements traceability

| Requirement / story | Acceptance evidence required | Current evidence | QA disposition |
|---|---|---|---|
| Runnable API and web app (US-01.1) | Start API and frontend; frontend reaches API; verify recoverable API failure in UI | Docker Linux engine healthy. Running `next build` while the dev server was active caused transient missing `.next` chunk errors and HTTP 500. Stopping/restarting the dev server after build restored the page and same-origin readiness proxy; both returned HTTP 200. Browser visual inspection could not be completed because of computer-use URL policy. | **PARTIAL**: live page and proxy recovery verified after restart; visual/browser interaction and UI recovery remain unverified. The transient build/dev-server collision is resolved by restart and is treated as a verification environment collision, not a remaining product defect. |
| Liveness and DB readiness (US-01.2) | Liveness succeeds without DB; readiness succeeds with DB and returns stable non-sensitive failure without DB | Live liveness/readiness returned 200 while DB was healthy. With DB down, liveness returned 200 and readiness 503; readiness recovered after DB restoration. The unauthenticated health routes disclose process/DB availability only. | **PASS** for observed API health behavior, recovery, and limited health disclosure. Does not establish browser presentation of failure. |
| Reproducible configuration and migration (US-01.3, US-02.2) | Clean setup; migrations apply to an empty DB and fail clearly on error | `.env` is ignored; Compose config with environment configured passed quietly. Migrations 0001 and 0002 succeeded on a fresh disposable PostgreSQL container using tmpfs; migration records were confirmed. | **PASS** for the clean migration path exercised. Failure-mode behavior is **NOT VERIFIED**. |
| Persistent initial domain model (US-02.1) | Organization, member and audit relationships persist and survive reconnect/restart | Using `opspilot_app`, inserted one synthetic organization, member, and audit row under tenant context. After primary PostgreSQL restart, read counts were 1, 1, 1 as `opspilot_app`. | **PASS** for populated-record persistence across the observed DB restart. Cleanup via `opspilot_app` was denied for audit DELETE as expected because the role has no DELETE grant; local admin removed the three synthetic rows, and final counts were 0, 0, 0. |
| Authentication/session (US-03.1–03.3; Release 0.2) | Valid/invalid identity, protected route rejection, logout revocation, synthetic demo data and secret review | MD has moved authentication/session workflows to Release 0.2. | **NOT VERIFIED** for Release 0.1; explicitly deferred and not an R0.1 gate. |
| Server-side authorization and tenant resolution (US-04.1–04.3; Release 0.2) | Membership-derived tenant; no-membership denial; negative cross-tenant API reads and writes | Database schema/RLS remains Release 0.1. Expanded automated suite covers policy behavior across all tenant tables when a transaction tenant context is set; runtime role observed as `NOSUPERUSER NOBYPASSRLS`. Security review found `set_tenant_context(session, tenant_id)` accepts a caller-selected UUID without authentication or membership validation, and RLS trusts `app.tenant_id`. Current API exposes only health routes. | **PASS** for tested database policy behavior under explicitly set context only. This is not evidence of authenticated tenant isolation: a runtime-role caller able to set `app.tenant_id` can select an arbitrary tenant. Trusted principal-to-membership validation and forged-selector API tests are Release 0.2 requirements, deferred under MD direction; not an R0.1 implementation defect. |
| Organization setup path (US-04.2; Release 0.2) | Atomic create with initial admin, or repeatable documented synthetic seed | MD moved organization workflows to Release 0.2. | **NOT VERIFIED** for Release 0.1; deferred and not an R0.1 gate. |
| Critical-path automated checks (US-05.1) | Health, database schema/RLS and application startup checks | Full Python suite: 18 passed; one Starlette deprecation warning. Ruff and compileall passed. Clean disposable migrations, migration and populated-record persistence across primary DB restart, RLS checks, and live health/recovery checks passed. Next page and same-origin readiness proxy returned 200 with DB healthy. | **PARTIAL**: browser UI evidence is the remaining confirmed R0.1 release-gate verification blocker. |
| Audit events (US-05.2, Should) | Relevant identity/membership actions recorded without secrets | Audit table and constraints exist in migration; RLS behavior is included in tenant-table checks. Event-writing organization/auth workflows are deferred. | **PARTIAL**: schema/RLS covered; business event production and content remain **NOT VERIFIED**. |
| Safe local configuration and synthetic data | No tracked credentials/data; services restricted; demo data synthetic | `.env` ignore rule verified; Compose config passed quietly. Runtime application role has `NOSUPERUSER NOBYPASSRLS`. | **PARTIAL**: local `.env` handling is appropriate for development; this is not production secret management. Synthetic seed-data safety has not been assessed. |

## Test layers and cases

| Layer | Cases | Current state |
|---|---|---|
| Unit/API | Liveness independent of DB; readiness success, DB unavailable, recovery, unexpected probe errors | Full suite passed: **18 passed**, with one Starlette deprecation warning. Live DB up/down/recovery checks returned the expected 200/503 behavior. |
| Migration/config contract | RLS enabled and forced on tenant tables; policies scope reads/writes to transaction tenant; audit actor FK stays within organization; Compose constraints | Compose config quiet check passed; clean disposable migrations 0001/0002 succeeded and migration records were confirmed. All three tenant tables had RLS and FORCE enabled. Primary DB restart preserved migration records. |
| Database integration | As `opspilot_app` against migrated PostgreSQL, verify role flags, RLS across tenant tables, A/B scoped reads, cross-tenant write denial, missing context denial, transaction-local cleanup; roll back synthetic data | Expanded automated suite across all tenant tables passed as part of the full suite. Runtime role observed `NOSUPERUSER NOBYPASSRLS`. |
| Authentication/authorization API | Valid/invalid credentials; generic failure; protected route without/with expired session; logout invalidation; absent membership; forged organization selectors; cross-tenant read and mutation denial | **NOT VERIFIED**: auth/session/RBAC/organization workflows are Release 0.2 scope. |
| UI | Render app; verify readiness success/failure/recovery; keyboard/accessibility and responsive layout | Next page and same-origin ready proxy returned 200 with DB healthy. Browser UI inspection was blocked by computer-use URL policy. Visual, interaction, accessibility, and error-state UI checks are **NOT VERIFIED**. |
| Security | Secret/config review; authorization boundary; role privilege and RLS bypass; input validation; audit content excludes secrets | `.env` ignored for local development; runtime role flags and database RLS behavior verified. Read-only security review found tenant context is caller-selectable without auth/membership validation; no authenticated tenant API exists yet (health routes only). Health responses disclose process/DB availability. Central trusted-principal and membership boundary, forged-selector API tests, production secret management, and audit payload review remain **NOT VERIFIED** for Release 0.2/future production readiness. |
| Performance/regression | Establish response and DB pool baseline when routes/data shape exist; rerun checks on changes | **NOT VERIFIED**; no performance target or baseline evidence recorded. |

### Tenant-isolation test design notes

For Release 0.1, the database integration suite connects directly as `opspilot_app` to a migrated disposable database. Enable it with `RUN_DATABASE_INTEGRATION=1` and supply `DATABASE_URL`; otherwise pytest skips the integration module so the default unit suite does not need Docker. The URL must authenticate as `opspilot_app`, never an admin, table owner, superuser, or role with `BYPASSRLS`. The tests use unique synthetic UUIDs/slugs and transactions that roll back; expected policy denials are isolated with savepoints. Credentials must not be printed.

The verified Release 0.1 database scope includes runtime role flags, RLS enabled and forced on all tenant tables, policy behavior for reads/writes when a transaction tenant context is set, no-context denial, and transaction-local context cleanup. Audit UPDATE is not attempted where `opspilot_app` has no UPDATE grant. The latest expanded suite across all tenant tables passed in the full Linux Docker run. However, `set_tenant_context(session, tenant_id)` binds its UUID transaction-locally but does not validate an authenticated principal or membership; a caller able to invoke it as the runtime role can select an arbitrary tenant ID, which RLS trusts as `app.tenant_id`. Thus the passing suite proves database policy behavior under a supplied context, not authenticated tenant isolation. Current API routes expose health only. A central trusted-principal-to-membership boundary and forged-selector API tests (reads and writes, including absent membership) are Release 0.2 requirements. This is a deferred security implementation requirement, not an R0.1 defect under MD scope direction.

## Defect and verification-gap register

No reproducible Release 0.1 implementation defect is indicated by the latest full test suite or live health checks. The following includes one R0.1 release-gate verification gap and one deferred R0.2 security implementation requirement; they are distinguished below.

1. **Medium — Browser UI inspection is BLOCKED (R0.1 gate).** The page and same-origin ready proxy returned 200 with DB healthy, but computer-use inspection could not proceed because of URL policy. Browser rendering, interaction, accessibility, and failure/recovery presentation remain unverified. This is a verification blocker, not evidence of a UI defect.
2. **High — Trusted tenant-context boundary required (Release 0.2; deferred, not an R0.1 defect).** `set_tenant_context(session, tenant_id)` accepts a caller-selected tenant UUID and RLS trusts `app.tenant_id`; the helper does not authenticate the principal or verify membership. A runtime-role caller able to invoke it can select an arbitrary tenant. Current API exposes only health routes, so there is no authenticated tenant-isolation behavior to claim or test in R0.1. Release 0.2 must derive tenant context from a verified principal and validated membership at a central trusted boundary, reject absent membership, and test forged tenant selectors against reads and writes.
3. **Low — Startup locale warning observed.** Startup logs included a locale warning. No functional failure is tied to this warning in the current evidence; disposition and whether it is benign remain **NOT VERIFIED**.
4. **Informational — Starlette deprecation warning.** The full suite reported one Starlette deprecation warning while all 18 tests passed. No failure was observed; the warning should be reviewed during routine dependency/API maintenance.

Authentication/session/RBAC and organization workflow absence is an explicit Release 0.2 deferral under MD scope direction. The caller-selectable tenant-context boundary is recorded as an R0.2 security requirement/risk, not an R0.1 defect or gate. Database schema and RLS remain R0.1 requirements and have passing policy-behavior evidence recorded here; this must not be represented as authenticated tenant isolation.

## Evidence log

Statuses use **PASS**, **FAIL**, **BLOCKED**, and **NOT VERIFIED**. PASS is limited to the stated check and does not imply unrelated acceptance. Evidence below is the latest verified session evidence supplied for this QA update; commands or raw logs not provided are not invented.

| Check | Target / evidence | Result |
|---|---|---|
| Docker Linux engine | Linux Docker runner status | **PASS** — engine healthy. |
| `.env` ignore | Repository ignore behavior | **PASS** — `.env` ignored. |
| Compose configuration | Compose config validation with environment configured | **PASS** — quiet success. |
| Fresh-database migrations | Fresh disposable PostgreSQL container with tmpfs; migrations 0001 and 0002 | **PASS** — both applied successfully and migration records confirmed. The temporary container was removed after verification. |
| Runtime DB role and tenant-table RLS | Fresh disposable PostgreSQL database | **PASS** — `opspilot_app` superuser and bypass-RLS flags were false; all three tenant tables had RLS and FORCE enabled. |
| Primary DB persistence | As `opspilot_app`, inserted one synthetic organization, member, and audit row under tenant context; stopped/restarted DB; read counts as `opspilot_app` | **PASS** — post-restart counts were 1, 1, 1, demonstrating persistence of the populated rows in this exercise. |
| Synthetic record cleanup and runtime least privilege | Cleanup attempted as `opspilot_app`, then local admin | **PASS** — `opspilot_app` audit DELETE was denied as expected because no DELETE grant exists. Local admin removed all three synthetic rows; final counts were 0, 0, 0. This elevated cleanup is recorded separately from the application-role persistence/read check. |
| Database RLS integration | Expanded automated suite across all tenant tables | **PASS** as part of the full test suite. |
| Full Python suite | Approved Linux Docker runner | **PASS** — 18 passed; one Starlette deprecation warning. |
| Python Ruff | `ruff check apps/api tests` | **PASS**. |
| Python compile | `compileall` for API and tests | **PASS**. |
| API health, DB healthy | Unauthenticated live API liveness/readiness routes | **PASS** — both HTTP 200; response information is limited to process/DB availability. |
| API health, DB down and recovery | Live API while database stopped and after recovery | **PASS** — liveness 200, readiness 503 while DB down; recovery observed. |
| Next page and same-origin ready proxy | Web app with DB healthy | **PASS** — both returned HTTP 200. |
| Web build with active dev server | `next build` during active dev server, followed by stopping/restarting dev server | **PASS after recovery** — build overlap caused transient missing `.next` chunk errors and HTTP 500; after dev-server restart, page and readiness proxy both returned HTTP 200. Classified as a resolved verification environment collision, not an outstanding product defect. |
| Browser UI inspection | Computer-use browser path | **BLOCKED** — computer-use URL policy prevented inspection. |
| Web lint | `npm run lint` from `apps/web` | **PASS**. |
| Web typecheck | `npm run typecheck` from `apps/web` | **PASS**. |
| Web build | `npm run build` from `apps/web` | **PASS** — build succeeded with webpack cache warnings. |
| npm audit | `npm audit` from `apps/web` | **PASS** — historical Release 0.1 result: zero findings at that time. The current Release 0.2A audit and the `cross-spawn`/`minimatch` remediation are recorded in the [security review package](../security/SECURITY-REVIEW-PACKAGE-R0.2A.md). |
| Malformed OIDC/CSRF input hardening (local, 2026-12-09) | Backend targeted and full suites, Ruff, frontend lint/typecheck/unit/build, browser E2E and Nginx E2E | **PASS for the executed checks** — targeted `78 passed`; full `148 passed, 45 skipped`; Ruff clean; unit `17 passed`; build succeeded; browser `45 passed, 1 skipped`; Nginx gate passed. Implementation evidence only, recorded in the [security review package](../security/SECURITY-REVIEW-PACKAGE-R0.2A.md); independent QA/Security acceptance remains **NOT VERIFIED**. |
| Startup locale warning | Startup logs | Warning observed; impact/disposition **NOT VERIFIED**. |
| Auth/session/RBAC/organization workflows | Release scope | **NOT VERIFIED** — moved by MD to Release 0.2; outside R0.1 gate. |

## Release 0.1 gate status

**R0.1 QA gate: OPEN — NOT APPROVED.** The latest evidence passes the automated Python suite, runtime database RLS checks, role privilege check, configuration and fresh-database migration checks, migration-record persistence across primary DB restart, live health/recovery checks, and reported web lint/typecheck/build/audit checks. R0.1 includes database schema and RLS, so those checks remain in scope and have passing evidence. Authentication, session, application RBAC, and organization workflows were moved by MD to Release 0.2 and are not R0.1 gate conditions.

The fresh-database migration, migration-record persistence, and populated organization/member/audit record persistence checks are **PASS** within the tested scope. Browser UI inspection is **BLOCKED**: visual rendering, interaction, accessibility, and readiness failure/recovery presentation have not been observed. This is the only confirmed R0.1 release-gate verification blocker in the current evidence. Obtain browser evidence (or record an explicit accepted limitation through the accountable reviewer) before QA can recommend closure. The locale warning's impact remains **NOT VERIFIED**, but current evidence does not establish it as a release blocker.

## Exit criteria for foundation QA acceptance

- Must requirements in the R0.1 traceability matrix have reproducible evidence, with MD scope deferrals recorded explicitly.
- API, database, and web-to-API critical paths pass in the intended local setup.
- Database RLS behavior is tested against PostgreSQL using the runtime role; this R0.1 criterion currently has passing evidence.
- Migration setup is exercised against an empty database; migration-record and populated organization/member/audit persistence across restart are verified.
- Frontend readiness behavior is observed in a browser, including appropriate failure/recovery behavior.
- Security and configuration findings are resolved or explicitly accepted by the accountable reviewer.
- Defects and verification gaps record severity, reproduction steps, expected/actual behavior, and disposition; compilation alone is insufficient.

### Release decision reconciliation (2026-11-24)

The Managing Director's release declaration is authoritative for the project release record: R0.1 was completed and published at commit `02c5cb8` with tag `v0.1.0`. QA-001 preserves the independent QA finding: the QA gate remained **OPEN — NOT APPROVED** because browser rendering, interaction, accessibility, and failure/recovery presentation were not verified. These statements describe different authorities and are both retained. The release declaration does not state acceptance of this specific browser gap and is not QA approval. No historical test evidence has been altered.

Clarification: the supplied MD declaration confirms release completion/publication, but does not expressly accept the specific blocked browser criterion. QA continues to record that criterion BLOCKED and the QA gate OPEN / NOT APPROVED; no separate acceptance of the browser gap is recorded here.

### Browser E2E evidence rule

Browser E2E criteria (`WEB-01`, `WEB-02`, `PCP-WEB-01`, `PCP-WEB-02`) are satisfied only by executed browser evidence recorded as **PASS** with fixture IDs, command, and sanitized evidence path. **BLOCKED and NOT VERIFIED evidence can never be represented as PASS**, in any summary row, gate statement, or release note. The R0.1 browser criterion remains **BLOCKED** (computer-use URL policy). A R0.2 browser E2E run occurred locally on 2026-12-06 (`43 passed`: 29 auth/tenant + 14 inventory, including desktop and mobile accessibility and `E2E-ERROR-002` database-outage recovery), and the same suite passed in CI run `47622254409` on commit `3860273` (`43 passed (1.9m)`). It retains only reviewed screenshots rather than a sanitized full evidence package, and QA has not accepted it. It is therefore not a `PASS` for `WEB-01`, `WEB-02`, `PCP-WEB-01` or `PCP-WEB-02`. Passing non-browser checks — HTTP 200 on the readiness proxy, `next build`, lint/typecheck/audit — do not cover the browser gate and must not be aggregated into it.

## Release 0.2 security acceptance matrix (planning baseline)

These are proposed measurable acceptance requirements; no R0.2 execution evidence exists yet. D = pre-implementation design approval; E = executable test after referenced decision. All tests use disposable PostgreSQL and synthetic identities/organizations; tenant tests use the `opspilot_app` non-superuser/non-`BYPASSRLS` role. Stable evidence IDs and artifacts are mandatory. The independent 2026-11-26 review by Nemotron 3.5 Super VL Free informed these criteria; its findings are attributed reviewer opinions, not verified implementation facts.

| ID | Layer | Test / stimulus | Exact expected result |
|---|---|---|---|
| AUTH-01 | API/security | Request every protected route with no cookie, malformed cookie, unknown session hash | HTTP 401 `AUTH_REQUIRED`, fixed JSON schema; no protected data, tenant GUC or session creation. |
| OIDC-01 | Unit/API | Wrong issuer, audience/authorized party, signature, disallowed algorithm, expired/not-yet-valid ID token | HTTP 400 `AUTH_CALLBACK_INVALID`, fixed generic body; no session/cookie; reason-coded event if store available; zero secrets in logs. |
| OIDC-02 | Unit/API | State/nonce mismatch, reused state, authorization-code replay, PKCE mismatch | HTTP 400 `AUTH_CALLBACK_INVALID`; state consumed; no session; retry also fails. |
| OIDC-03 | Unit/API | Untrusted discovery/JWKS URL, unknown key, valid rotated key from pinned issuer | Untrusted URL/unknown key HTTP 400 `AUTH_CALLBACK_INVALID`; configured issuer rotation accepted; no arbitrary URL fetch. |
| OIDC-04 | API/security | External return URL, `//host`, encoded traversal, unsafe callback URI | Invalid target becomes `/`; successful callback HTTP 303 only to configured local path. |
| ID-01 | Integration/security | Unknown `(iss,sub)`, matching email with different subject, changed email | HTTP 403 `AUTH_NOT_PROVISIONED`, same fixed body for all ineligible identities; no account/session/membership; no email link. |
| ID-02 | Integration/security | Duplicate mapping fixture, conflict across accounts, disabled account | Resolver returns zero rows; callback HTTP 403 `AUTH_NOT_PROVISIONED`; migration flags conflict; no arbitrary winner. |
| ID-03 | API/security | Attempt end-user identity linking/unlinking | No self-service link route in R0.2; HTTP 404; no mapping change. Operator recovery follows approved audited runbook. |
| SESS-01 | Integration | Controlled clock at idle/absolute expiry boundary; expired/revoked cookie | At `now >= expiry`, HTTP 401 `AUTH_REQUIRED`; no tenant context or protected response. |
| SESS-02 | Integration/security | Login/renew rotation; old ID replay; logout current session | New ID works; old ID HTTP 401; logout HTTP 204 and clears exact cookie attributes; repeat logout HTTP 204. |
| SESS-03 | Integration | Disable account/remove membership/change role during active session | Next check: disabled account HTTP 401; lost membership/permission HTTP 403 `ACCESS_DENIED`; no unauthorized mutation. In-flight request may complete. |
| SESS-04 | Integration/operational | IdP outage during logout; auth DB outage on protected request | Logout HTTP 204 despite IdP outage; auth DB outage HTTP 503 `AUTH_UNAVAILABLE`; no cached authorization. |
| CSRF-01 | API/security | POST/PUT/PATCH/DELETE with missing/invalid token; malformed/duplicate/wrong Origin; absent Origin and Referer | Invalid proof HTTP 403 `CSRF_REJECTED`; valid token and exact origin or same-origin Referer fallback accepted; GET changes no state. |
| TEN-01 | API/security | Fixture: users A/B, orgs A/B, unique sentinel rows; member A reads and updates an owned record through each protected route | Each authorized GET is 200 and contains A's sentinel only; authorized update is 200/204 and changes only A's row. Before/after snapshots prove B's row and all unrelated A rows unchanged. |
| TEN-02 | API/security | Forged organization UUID in body/query/header via proxy and direct API | HTTP 403 `ACCESS_DENIED` with fixed body; foreign data unchanged; no tenant GUC from selector. |
| TEN-03 | API/security | No/invited/suspended/removed membership; inactive organization/account | Disabled account HTTP 401 `AUTH_REQUIRED`; nonmember/inactive tenant HTTP 403 `ACCESS_DENIED`; no context/read/write. |
| RBAC-01 | API/security | Viewer/member invokes admin route or manipulates role/permission fields | HTTP 403 `ACCESS_DENIED`; no state change; role derived from DB; denial audited. |
| RBAC-02 | API/security | Org admin attempts platform action, out-of-scope role elevation, last-owner removal | HTTP 403 `ACCESS_DENIED`; no platform capability; last-owner invariant unchanged; event recorded. |
| RLS-01 | DB integration | Inspect `pg_policies`, grants and effective CRUD under runtime role | Only documented policies/operations; no permissive OR broadening; no direct identity SELECT; audit UPDATE/DELETE denied. |
| RLS-02 | DB integration | Missing/empty/malformed context; own membership/org discovery; tenant selected | Missing context returns zero rows; malformed UUID SQLSTATE 22P02 and rollback; own membership/minimal metadata only. |
| RLS-03 | DB integration | Set contexts; commit, rollback; check out same pooled connection | Both settings absent after either boundary and on reuse; no cross-request leakage. Does not claim arbitrary-SQL containment. |
| AUD-01 | Integration/security | Trigger successful/failed login, logout/revoke, disable account, membership/role mutation, org selection, denied request | One event per action with exact action enum, DB-generated UTC timestamp, request ID, actor UUID or null for unknown principal, validated tenant UUID or null, target type/UUID or null, outcome enum and reason code. Assertions compare each event to its trigger; no client-supplied tenant attribution. |
| AUD-02 | Integration/security | Inject token/password/cookie/session values; inspect DB and captured logs | No raw secrets, tokens, codes, state, full claims or unnecessary personal data; payload bound and allowlisted. |
| AUD-03 | Integration/fault injection | Fail audit insert during sensitive mutation or successful login | Mutation/session issuance rolls back and returns HTTP 503 `AUDIT_UNAVAILABLE`; failed login stays denied; bounded metric/alert without secrets. |
| WEB-01 | Browser E2E | Deterministic OIDC stub, active and no-membership users, expiry, logout/back navigation, API unavailable, session-store unavailable and recovery | Assert state/nonce/PKCE, safe `/` return, `__Host-opspilot_session` with `Secure; HttpOnly; SameSite=Lax; Path=/; no Domain`; active UI succeeds; no-membership UI shows access denied and no protected data; expiry/logout/back replay returns sign-in state; API/session-store 503 shows a non-sensitive service-unavailable state, no protected data, no redirect loop, and after restoration reload succeeds without stale authenticated UI (reauthenticate if session invalidated). |
| WEB-02 | Browser E2E/security | Stub returns GET and POST with query/body/cookie and two Set-Cookie headers; send spoofed identity headers; separately make credentialed cross-origin request and direct API call | Same-origin proxy response status/body match upstream byte-for-byte for tested JSON; both Set-Cookie values preserved separately; spoofed identity headers absent upstream. Cross-origin credentialed request is blocked by browser CORS and has no state change; direct API without cookie is 401 `AUTH_REQUIRED`. |
| MIG-01 | Migration/integration | Empty DB and synthetic legacy data with duplicates/unknowns/orphans | Clean migration; every source row mapped/quarantined/excluded with exact counts; ambiguous rows denied/unlinked; zero unexplained grants; resolver EXECUTE only after constraint validation. |
| MIG-02 | Recovery/operational | On disposable DB inject stop after (1) expand tables, (2) backfill/quarantine, (3) constraints validated, (4) RLS/policies/grants installed, (5) functions created but EXECUTE withheld, (6) EXECUTE granted; separately test forward correction and backup restore copy | At stops 1–5 protected routes remain disabled and resolver EXECUTE is absent until validated constraints, complete policies and grants. Migration ledger identifies completed phase; rerun or forward correction is idempotent; reconciliation counts/FKs match. Phase 6 may enable route only after catalog assertions pass. Recovery uses forward-only correction or restore of disposable backup; no automatic destructive downgrade. |

Layer definitions: unit tests isolate token/policy logic with a controlled clock; API integration exercises HTTP and FastAPI dependencies; DB integration runs real PostgreSQL as `opspilot_app`/`opspilot_auth`; security tests attempt hostile client inputs and escalation; browser E2E drives UI through proxy against deterministic OIDC stub/API; operational tests inject DB/audit/provider outage and migration interruption. Each test report records fixture IDs, command, sanitized evidence path and PASS/FAIL/BLOCKED/NOT VERIFIED.

Trace map: the plan's extant story IDs are `US-0.1`, `US-1.1`, and `US-6.2`; no `US-0.2.*` story IDs are defined. The architecture defines `IA-1..IA-6` in its Release 0.2 requirement register. AUTH/OIDC/ID/SESS/CSRF → `IA-1` and routes `/api/v1/auth/oidc/start`, `/api/v1/auth/oidc/callback`, `/api/v1/auth/session`, `/api/v1/auth/logout`, `/api/v1/auth/renew`; TEN/RLS → `IA-2` and every scoped route; RBAC → `IA-3` and route-permission inventory; AUD → `IA-4`; WEB → `IA-5`; MIG → `IA-6`. Before implementation acceptance, publish a row-level register mapping each test ID to an approved user story, exact route + named permission, fixture IDs, layer and evidence artifact. `TEN-01` asserts own-tenant operations; `TEN-02` asserts 403 and identical before/after foreign-row snapshots; `TEN-03` asserts no tenant setting and no data mutation. `AUD-01` asserts the required schema fields/event enums stated in that row. `WEB-01/02` assert exact browser/API outcomes and header behavior stated in their rows. No protected route is accepted without a linked test.

Pre-execution decision gates: provider/integration IDs OIDC-01..04 blocked until D1/D2; first-account/provisioning and ID tests blocked until D3/D5; SESS/CSRF blocked until D4; RBAC tests blocked until D6/permission matrix approval; audit retention/export blocked until D4A; D7 is reserved for MSP release boundary; MFA/SSO/org-creation scope blocked until D8. ID-03 self-service linking remains explicitly out of R0.2; only the negative no-route assertion executes without separate scope approval. Technical gates for resolver/RLS, auth credential isolation, unit-of-work, proxy and test contracts require independent acceptance before implementation.

## Platform Control Plane requirement-to-test traceability

**Status: planning baseline only.** The MD has approved the Platform Control Plane as a first-class Release 0.2 component ([ADR-006](../architecture/ADR-006-platform-control-plane.md), [platform architecture](../architecture/platform-control-plane-architecture.md)). **No platform control-plane code, schema, route, permission, or test exists.** Every row below is **NOT IMPLEMENTED / NOT VERIFIED**; no test in this section is PASS. The existing R0.2 matrix above covers identity/session/tenant scope; this section is additive.

### Existing routes versus proposed routes

**Existing routes (implemented in Release 0.1):**

| Method | Route | Auth | Notes |
|---|---|---|---|
| GET | `/api/v1/health/live` | Anonymous | Process liveness; no sensitive detail |
| GET | `/api/v1/health/ready` | Anonymous | DB readiness; returns 503 when unavailable |
| GET | `/api/v1/health/ready` (Next.js proxy) | Anonymous | Same-origin readiness proxy |
| GET | `/api/v1/auth/oidc/start` | Anonymous | Starts OIDC Authorization Code + PKCE; redirects to configured issuer. |
| GET | `/api/v1/auth/oidc/callback` | Anonymous transaction | Consumes state/nonce/PKCE, validates ID token, creates session. |
| GET | `/api/v1/auth/session` | Optional session | Reports safe session state and session-bound CSRF token. |
| POST | `/api/v1/auth/logout` | Session + CSRF | Revokes session and clears cookie; repeated calls safe. |
| GET | `/api/v1/me` | Session | Verified account profile metadata. |
| GET | `/api/v1/me/organisations` | Session | Active memberships for the verified account only. |

There are **no platform routes** in the current API. The authenticated
`/api/v1/auth/*` and `/api/v1/me/*` routes are implemented and covered by the
non-database API tests (`78 passed, 34 opt-in PostgreSQL tests skipped` on
2026-11-30); those tests are implementation evidence, not release acceptance.
The same-origin catch-all `[...path]` proxy now forwards the documented auth and
profile paths and validates the OIDC start redirect against the configured
issuer. The opt-in identity/session suite (`29 passed`) and tenant RLS suite
(`5 passed`) were also executed against disposable PostgreSQL containers on
2026-11-30; they remain implementation evidence, not independent QA or release
approval. Fresh database runs on 2026-12-06 after migration `0005` also passed:
identity `32 passed`, tenant RLS `6 passed`, and inventory store `5 passed`
including deterministic asset-write/site-archive serialisation in both
directions. A local tenant browser run on 2026-12-06 exercised `WEB-01`/`WEB-02`
flows and the Inventory Core UI (`43 passed`: 29 auth/tenant + 14 inventory,
including `E2E-PROXY-001` for allowlist, spoofed headers, `Set-Cookie`
preservation and CORS absence, and `E2E-ERROR-002` for a database outage with
safe `503` responses and recovery). The same suite passed in CI run
`47622254409` on `3860273` (`43 passed (1.9m)`), but QA has not accepted it.
Reviewed screenshots are retained under `docs/quality/evidence/s3.4/`; full
sanitized evidence, a sanitized evidence-retention decision and QA acceptance
remain outstanding.
Multiple simultaneous `Set-Cookie` headers are now exercised by
`E2E-PROXY-003` (local 2026-12-09; CI run `48270423502` on `1849319`) and
by a route-handler integration matrix covering zero, one and three cookies plus
`Secure` and comma-bearing `Expires`. This closes the coverage gap but does not
convert `WEB-02` to `PASS`; independent QA acceptance remains outstanding.
`PCP-WEB-01`/`PCP-WEB-02` remain `NOT IMPLEMENTED / NOT VERIFIED`
because no platform routes exist.

**Proposed platform routes (design only; not implemented):** `GET /api/v1/platform/overview`; `GET|POST /api/v1/platform/organisations`; `GET /api/v1/platform/organisations/{organisation_id}`; `POST /api/v1/platform/organisations/{organisation_id}/status`; `GET|POST /api/v1/platform/staff`; `GET /api/v1/platform/roles`; `GET /api/v1/platform/entitlements`; `GET /api/v1/platform/audit`; `POST /api/v1/platform/support-grants`; `POST /api/v1/platform/support-grants/{grant_id}/approve`; `POST /api/v1/platform/support-grants/{grant_id}/revoke`; `GET /api/v1/platform/integrations`; `GET /api/v1/platform/feature-flags`; `GET /api/v1/platform/operations`.

### Requirement-to-test matrix

Columns: requirement ID, description, component, method/route, required permission, scope, test ID, scenario, expected result, evidence status.

| Req ID | Requirement | Component | Method / route | Permission | Scope | Test ID | Scenario | Expected result | Evidence status |
|---|---|---|---|---|---|---|---|---|---|
| PCP-REQ-01 | Platform administrator authenticates and resolves platform authority server-side | FastAPI platform auth | `GET /api/v1/platform/overview` | `platform.dashboard.read` | Platform | PCP-AUTH-01 | Valid active platform admin session | HTTP 200; only platform summary; no tenant operational data | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-02 | Unauthenticated access is denied | FastAPI | Any `/api/v1/platform/*` | none | Platform | PCP-AUTH-02 | No cookie / malformed cookie / unknown session | HTTP 401 `AUTH_REQUIRED`; no data; no tenant GUC | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-03 | Inactive platform administrator is denied | FastAPI platform auth | `GET /api/v1/platform/overview` | `platform.dashboard.read` | Platform | PCP-AUTH-03 | Disabled platform staff account with a live session | HTTP 401/403; no platform data; no state change | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-04 | Platform role cannot be forged from a client claim/header | FastAPI platform auth | `GET /api/v1/platform/staff` | `platform.staff.read` | Platform | PCP-RBAC-01 | Inject `X-Platform-Role: platform_admin` / forged claim | HTTP 403 `ACCESS_DENIED`; role derived from DB only | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-05 | Platform permissions do not imply organisation permissions | FastAPI authz | `GET /api/v1/organisations/{organisation_id}/*` | `organisation.read` | Tenant | PCP-RBAC-02 | Platform admin calls a tenant route with no support grant | HTTP 403 `ACCESS_DENIED`; no tenant data | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-06 | Organisation admin cannot invoke platform routes | FastAPI authz | `GET /api/v1/platform/staff` | `platform.staff.read` | Platform | PCP-RBAC-03 | Customer `owner`/`admin` session calls platform route | HTTP 403 `ACCESS_DENIED`; no platform data | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-07 | Basic tenant lifecycle is controlled and audited | FastAPI platform tenant service | `POST /api/v1/platform/organisations/{organisation_id}/status` | `platform.tenants.manage` | Platform | PCP-TEN-01 | Activate/suspend an organisation | Transition succeeds; audit event; suspended tenant API access denied immediately | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-08 | Inactive organisation membership is denied | FastAPI tenant authz | `GET /api/v1/organisations/{organisation_id}/*` | `organisation.read` | Tenant | PCP-TEN-02 | Invited/suspended/removed membership | HTTP 403 `ACCESS_DENIED`; no tenant context/read/write | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-09 | Cross-tenant access is denied | FastAPI + RLS | Tenant route with foreign organisation ID | `organisation.read` | Tenant | PCP-TEN-03 | Member A requests organisation B | HTTP 403; B rows unchanged (before/after snapshot) | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-10 | Forged tenant context is not accepted | FastAPI + RLS | Body/query/header organisation ID | `organisation.read` | Tenant | PCP-TEN-04 | Forge `organisation_id` via proxy and direct API | HTTP 403; no tenant GUC from selector; foreign data unchanged | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-11 | Platform admin cannot read customer operational data without support authorisation | FastAPI support-grant service | Tenant route | `platform.support.execute` + grant | Tenant via grant | PCP-SUP-01 | Platform admin calls tenant route with no active grant | HTTP 403 `ACCESS_DENIED`; no tenant data | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-12 | Support access requires explicit approval and scope | FastAPI support-grant service | `POST /api/v1/platform/support-grants` | `platform.support.request` | Platform | PCP-SUP-02 | Request a grant; requester self-approves | Self-approval denied; only authorised approver can approve; audit recorded | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-13 | Expired support access is denied | FastAPI support-grant service | Tenant route | `platform.support.execute` + grant | Tenant via grant | PCP-SUP-03 | Grant at/after expiry | HTTP 403 `ACCESS_DENIED`; no tenant context | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-14 | Revoked support access is denied | FastAPI support-grant service | Tenant route | `platform.support.execute` + grant | Tenant via grant | PCP-SUP-04 | Revoke then reuse | HTTP 403 `ACCESS_DENIED`; no data; revocation audited | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-15 | Break-glass is dual-control and audited | FastAPI support-grant service | Break-glass route | `platform.break_glass.execute` | Tenant via grant | PCP-SUP-05 | Single-operator break-glass attempt | Denied; dual sign-off required; notification/audit recorded | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-16 | Revoked session is denied on the next request | FastAPI session | Any protected route | any | Any | PCP-SESS-01 | Logout/revoke then replay cookie | HTTP 401 `AUTH_REQUIRED`; no data | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-17 | CSRF failure is rejected | FastAPI/proxy | Any unsafe platform route | any | Any | PCP-CSRF-01 | Missing/invalid token; wrong/duplicate/absent Origin | HTTP 403 `CSRF_REJECTED`; no state change | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-18 | Privilege escalation is denied | FastAPI platform authz | Staff/role routes | `platform.staff.manage` | Platform | PCP-RBAC-04 | Operator attempts to grant itself `platform_admin`; admin attempts last-admin removal | HTTP 403; no state change; last-admin invariant holds; denial audited | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-19 | Audit manipulation is denied | DB/API | Audit routes/tables | `platform.audit.read` | Platform | PCP-AUD-01 | Attempt UPDATE/DELETE on audit as runtime role; attempt to inject actor/tenant | UPDATE/DELETE denied; actor/tenant derived server-side; event immutable | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-20 | Secrets are never exposed by platform admin interfaces or logs | API/logging | All platform routes | any | Platform | PCP-AUD-02 | Inject token/password/session values; inspect responses/logs | No secrets/tokens/cookies/full claims; redaction verified | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-21 | Platform audit write failure rolls back a sensitive mutation | FastAPI + DB | Sensitive platform mutation | any | Platform | PCP-AUD-03 | Force audit insert failure | Mutation rolls back; HTTP 503 `AUDIT_UNAVAILABLE`; no success response | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-22 | Platform UI never exposes protected data in denied states | Next.js | `/platform/*` UI | UX only | Platform | PCP-WEB-01 | Unauthenticated/inactive/no-grant/expired states | Denied/expired state; no protected data; no redirect loop; direct API still denied | **NOT IMPLEMENTED / NOT VERIFIED** |
| PCP-REQ-23 | Proxy forwards platform routes without identity injection and preserves cookies | Next.js proxy | `/api/v1/platform/*` | n/a | n/a | PCP-WEB-02 | Spoof identity headers; two `Set-Cookie`; direct API call | Spoofed headers absent upstream; cookies preserved; direct API without cookie 401 | **NOT IMPLEMENTED / NOT VERIFIED** |

### Evidence rules for this section

- No row may be marked PASS without an executed command, fixture IDs, sanitized evidence path, and a reviewer-independent result.
- The existing health tests are Release 0.1 evidence only; they do not cover any platform control-plane requirement.
- The existing RLS integration tests do not cover platform roles, support grants, or platform audit. They pass against the current identity/session migrations on a disposable database, but they are tenant-RLS evidence only and are not platform-control-plane evidence.
- Until the platform schema, permission catalogue, routes, and support-grant model are implemented and independently tested, the platform control-plane gate is **NOT APPROVED**.

**Release gate:** Every Must criterion passes on the target matrix (identity and platform); zero unresolved Critical/High findings; no secret leakage; route-to-permission inventory complete for both tenant and platform routes; migration and recovery evidence reproducible; browser E2E passes. Any failure, blocker, or missing evidence keeps R0.2 acceptance **NOT APPROVED**. **Release 0.2A remains NOT READY** until the sequenced database/identity prerequisites, independent reviews, and executable evidence in this document are satisfied. QA recommendation remains independent of MD release authority. RPO/RTO are not release claims unless separately chosen and measured.
