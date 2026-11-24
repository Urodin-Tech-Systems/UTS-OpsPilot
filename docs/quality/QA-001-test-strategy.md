# QA-001 Independent Test Strategy

**Project:** UTS OpsPilot foundation  
**Role:** QA-001, independent quality assurance  
**Scope:** Review requirements and implementation; maintain project-level checks under `tests/` and QA evidence under `docs/quality/`. The API suite under `apps/api/tests/` is owned by its implementation team and is not changed here.  
**Status:** Release 0.1 evidence reviewed; release gate remains open pending the items listed below. This is not release approval.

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
| npm audit | `npm audit` from `apps/web` | **PASS** — zero findings reported. |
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
