# Release 0.2A Architecture Closure

> **Historical architecture record (Release 0.2A).** This document records the earlier design and gate position. It is not the current implementation description or a release verdict. For the merged MVP 3 baseline, see [the current architecture overview](README.md) and [MVP 3 acceptance report](../quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md).

**Status: NOT READY for Release 0.2 implementation or acceptance. This verdict is explicitly retained (not cleared, softened, or superseded) by the 2026-11-26 reconciliation described below.** This closure record was originally written as design-only on 2026-11-24 and corrected on 2026-11-26 after repository inspection. At that 2026-11-26 snapshot the worktree contained a **partial, unapproved** Release 0.2 implementation: auth configuration fields, a tenant-context helper, a draft migration `0003_identity_control_plane.sql`, an init-script auth role, Compose/`.env.example` auth credential plumbing, a Next.js auth workspace, and a same-origin API proxy; at that time there was no OIDC flow, session HTTP implementation, permission enforcement, platform schema, or working authenticated API. See the 2026-12-07 reconciliation below for the current state. The Managing Director (MD) has approved the Platform Control Plane as a first-class Release 0.2 component; platform implementation has not started. MD retains final release authority.

**Current gate status:** see [RELEASE-0.2A-GATE-RECONCILIATION.md](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md) for the current gate register and the reconciliation of the non-production audit acceptance with the retained NOT READY verdict.

**Independent review attribution:** the Release 0.2 document set was independently reviewed on 2026-11-26 using **Nemotron 3.5 Super VL Free**. Its findings were treated as review evidence, not as unquestionable authority: each was accepted, modified, or rejected against direct repository inspection, and the reconciliation is recorded in section "Independent review record (Nemotron 3.5 Super VL Free)" below. No security, database, or QA review is claimed to have passed as a result of that review.

**Reconciliation 2026-11-30 (historical state; verdict unchanged):** the worktree now contains a fuller but still **unapproved** Release 0.2A identity/session implementation: provider-neutral OIDC Authorization Code + PKCE, PostgreSQL-backed opaque sessions with rotation/revocation, CSRF and Origin enforcement, `GET /api/v1/auth/session`, `POST /api/v1/auth/logout`, `GET /api/v1/me`, `GET /api/v1/me/organisations`, a Next.js proxy, migrations `0003_identity_session_foundation.sql` and `0004_oidc_transaction_store.sql`, and opt-in disposable-PostgreSQL tests. The draft `0003_identity_control_plane.sql` described in the body below is **archived unapproved** at `docs/architecture/archive/0003_identity_control_plane.unapproved.sql` and is not executed. No platform schema or platform API exists, no real identity provider is selected, and no independent review has approved this boundary. The body below is retained as the historical 2026-11-26 record; its statements about "no OIDC flow" and "0003" refer to that historical snapshot. **Release 0.2A remains NOT READY.**

**Reconciliation 2026-12-07 (committed; verdict unchanged):** the release
branches now commit `POST /api/v1/auth/renew`, a tenant-scoped
`GET /api/v1/organisations/{organisation_id}/inventory/access` route, the
Inventory Core `0005` migration with sites/assets routes, the S3.4 organisation
inventory web experience, a local Nginx reverse-proxy foundation, a
Playwright/Chromium browser harness and a deterministic OIDC stub
(`release/0.2a-verification` at `3860273`, PR #1 still draft). Local checks on
2026-12-06/07 passed (default suite `118 passed, 43 skipped`; inventory API and
constraint mapping `22 passed`; inventory store/DB `5 passed`, including both
directions of the site-lock race; identity database `32 passed`; tenant RLS
`6 passed`; browser E2E `43 passed`; Nginx health/readiness `200`). GitHub
Actions run [`47622254409`](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/47622254409)
passed all three jobs on `3860273`, including `43 passed (1.9m)` in the browser
job. These are implementation results; no independent review has accepted them,
and **Release 0.2A remains NOT READY.**

## Closure summary

The target is a modular monolith: Next.js provides the UI and same-origin pass-through; FastAPI is the only authentication and authorization authority; PostgreSQL stores local accounts, external identities, memberships, roles, opaque sessions, tenant data, and audit events. OIDC Authorization Code with PKCE is the proposed federation boundary. Local OpsPilot memberships and permissions remain authoritative, including for future MSP relationships. PostgreSQL RLS is defense in depth, not proof of identity.

Identity bootstrap is proposed through normalized `auth.accounts` and `auth.external_identities`, uniquely keyed by `(issuer, subject)`, resolved through a restricted `SECURITY DEFINER` function in a separate credential/pool. Email is never an identity key or automatic linking signal. Unknown identities are denied; no just-in-time account creation. Disabled accounts are denied. Conflicts/duplicates return no account and are quarantined for operator reconciliation. Account linking/recovery is out of end-user Release 0.2 scope and requires evidence for both identities or a dual-approved, audited operator procedure. After local account resolution, discovery exposes only that account's active memberships and minimal organization metadata; organization selection remains a selector and is revalidated each request.

## Database security contract

### Roles and schemas

- `opspilot_migrator`: controlled migration principal; owns schema/object creation and migrations; credentials are not used by application processes.
- `opspilot_app`: `LOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOBYPASSRLS`; tenant data access only through explicit grants and RLS. No `auth` schema access.
- `opspilot_auth`: `NOLOGIN` grant group; only approved auth-function execution.
- `opspilot_auth_login`: separate application credential/pool, member only of `opspilot_auth`; no direct auth-table or tenant-table grants and no membership in owner/migrator roles.
- Dedicated `NOLOGIN`, non-bypass, non-table-owner function owners for identity resolution, organization discovery, session operations, and global audit operations. They cannot be assumed by runtime roles.
- `opspilot_audit_reader`: separately granted, read-only audited operational access; not a runtime membership.

Revoke PUBLIC schema CREATE and object privileges in `auth`, `tenant_api`, `public`, and any security schema. Runtime/function-owner roles receive only required schema USAGE. Revoke PUBLIC function EXECUTE and PUBLIC table/sequence grants as migrator defaults for every object-creating role; add narrow explicit grants. No broad `BYPASSRLS` role exists. At implementation, verify schema ACLs, default ACLs, role memberships, function ACLs, owners and policies from PostgreSQL catalogs.

### RLS and trust model

Enable and FORCE RLS on every tenant-owned table. The complete installed policy set must be inventoried; PostgreSQL permissive policies OR together. The proposed effective policy set is:

| Relation / command | Effective policy |
|---|---|
| `organisation_members SELECT` | Exactly one permissive predicate: validated transaction tenant OR self account (`account_id = current app.user_id`); column grants restrict visible fields. |
| `organisation_members INSERT/UPDATE/DELETE` | Tenant predicate only, with matching `WITH CHECK`; no self-context write path. |
| `organisations SELECT` | Tenant predicate OR a membership-exists predicate for the current account; expose organization discovery through fixed-column function only when no tenant is active. |
| All other tenant-owned relations | Exactly the table's intended tenant predicate for each permitted command; no second permissive broad policy. |
| Global identity/session/audit | Not directly accessible to `opspilot_app`; accessed only through table grants/policies/functions assigned to dedicated owners and auth principal as documented. |

Current baseline inventory from migrations `0001_organisation_members.sql` and `0002_runtime_role_privileges.sql` is explicit: `organisations_tenant_isolation` (`ALL`), `organisation_members_tenant_isolation` (`ALL`), and `audit_events_tenant_isolation` (`ALL`); no other `CREATE POLICY` statements exist in the tracked migration files. Proposed replacement for the two relations requiring pre-tenant discovery is:

```sql
DROP POLICY organisations_tenant_isolation ON organisations;
DROP POLICY organisation_members_tenant_isolation ON organisation_members;

CREATE POLICY organisation_members_select ON public.organisation_members
  FOR SELECT USING (
    organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    OR account_id = nullif(current_setting('app.user_id', true), '')::uuid
  );
CREATE POLICY organisation_members_insert ON public.organisation_members
  FOR INSERT WITH CHECK (
    organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
  );
CREATE POLICY organisation_members_update ON public.organisation_members
  FOR UPDATE
  USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY organisation_members_delete ON public.organisation_members
  FOR DELETE USING (
    organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
  );

CREATE POLICY organisations_select ON public.organisations
  FOR SELECT USING (
    id = nullif(current_setting('app.tenant_id', true), '')::uuid
    OR EXISTS (
      SELECT 1 FROM public.organisation_members AS m
      WHERE m.organisation_id = organisations.id
        AND m.account_id = nullif(current_setting('app.user_id', true), '')::uuid
        AND m.status = 'active'
        AND organisations.status = 'active'
    )
  );
CREATE POLICY organisations_insert ON public.organisations
  FOR INSERT WITH CHECK (
    id = nullif(current_setting('app.tenant_id', true), '')::uuid
  );
CREATE POLICY organisations_update ON public.organisations
  FOR UPDATE
  USING (id = nullif(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY organisations_delete ON public.organisations
  FOR DELETE USING (
    id = nullif(current_setting('app.tenant_id', true), '')::uuid
  );
```

This is proposed PostgreSQL syntax, not executed or approved. Existing grants are broad table CRUD on organizations/memberships and SELECT/INSERT on audit; migration must revoke/regrant least-privilege column and command rights. The membership self predicate is intentionally read-only; the current schema's synthetic `identity_subject` migration must be expanded to `account_id` before these predicates apply. Baseline `audit_events_tenant_isolation` remains the only tenant audit policy; global auth events belong in a separate global table/function. Integration acceptance queries `pg_policies` and asserts the complete exact policy-name/command set above plus the sole audit policy, after migration. Additional policy is a failing catalog assertion until explicitly reviewed.

Missing tenant context gives zero rows/denied writes. Invalid UUID context raises a conversion error and rolls back. Begin a fresh explicit transaction per request; set user context transaction-locally only after verified session/identity resolution; verify active membership and permission; then set tenant context from the database membership row. Commit/rollback clears both settings; never return an open transaction to the pool. Pool-reuse tests verify this. **Custom GUCs are caller-settable by arbitrary SQL under the runtime credential.** Parameterized SQL, server authorization, safe query construction and least privilege are primary controls. RLS does not contain arbitrary SQL injection and is not end-to-end authentication evidence.

### Identity resolver oracle and residual

The exact `(issuer, subject)` resolver is an existence oracle: matching pairs return an account UUID and non-matches return no row. It is not accurate to call the result non-enumerating. Separate credentials prevent ordinary `opspilot_app` SQL from invoking auth functions, but an auth credential compromise enables guessed-pair probing and session operations; full FastAPI process compromise reaches both pools. The proposal limits access with an allowlisted OIDC validation path, short-lived function call, narrow output, source-based rate limits, monitoring and no direct auth-table grants. This residual remains subject to **UTS management decision**. If UTS does not accept it, use a separately credentialed resolver process/service and revisit the modular-monolith operational boundary before coding.

### Function and policy review conditions

Every `SECURITY DEFINER` function has a dedicated `NOLOGIN` owner, fixed `search_path` beginning with `pg_catalog`, schema-qualified relations, no dynamic SQL, bounded inputs, fixed output columns, PUBLIC EXECUTE revoked, and execute granted only to its intended principal. Resolver accepts only bounded issuer/subject and returns at most one active local account; duplicate result fails closed. Discovery takes no caller-supplied account ID and derives the account from transaction-local context, with the GUC limitation above. Session functions must bind operations to the verified account/session and cannot accept arbitrary actor attribution. Global audit functions cannot accept arbitrary actor or tenant attribution. These remain SQL proposals: implementation is gated on independent DB approval of exact grants, function signatures, effective forced-RLS policies and negative tests.

Proposed callable surface and limits (not migration SQL):

| Function | Caller / owner | Input and output constraints |
|---|---|---|
| `auth.resolve_verified_identity(text issuer, text subject)` | `opspilot_auth_login` / `opspilot_identity_resolver_owner` | Exact bounded pair only; returns `account_id` for exactly one active mapping, otherwise zero rows; no write. |
| `auth.create_session_and_login_event(text issuer, text subject, bytea session_digest, timestamptz idle_expiry, timestamptz absolute_expiry, request_id uuid, jsonb safe_details)` | Auth login / `opspilot_session_owner` | Resolves the exact active `(issuer, subject)` internally and inserts session plus success event atomically for exactly one active account; no account ID input. Digest fixed-length, unique, never returned; DB generates timestamps; returns only opaque session UUID and expiry. Must not accept actor or organization. Still callable by a compromised auth credential for guessed pairs (MD residual). |
| `auth.validate_session(bytea session_digest, timestamptz now)` | Auth login / session owner | Exact digest lookup, not digest enumeration; returns account UUID, session UUID, expiry and account-active boolean only; rejects revoked/expired/disabled. No tenant or role data. |
| `auth.rotate_session(bytea old_digest, bytea new_digest, request_id uuid)` | Auth login / session owner | Locks old live session, revokes it and inserts replacement for the same account atomically; no account ID input; returns expiry only. |
| `auth.revoke_session_and_event(bytea current_digest, request_id uuid, reason text)` | Auth login / session owner + global audit owner operation | Revokes only the exact current digest and inserts logout/revocation event atomically; idempotent; actor derived from matching session row before revocation; no arbitrary account/session selector. |
| `auth.append_global_event(bytea nullable_session_digest, event_type, request_id, target_type, target_id, outcome, reason, details)` | Auth login / `opspilot_global_audit_owner` | Actor derived from exact live session digest or NULL only for anonymous event types; organization always NULL; event enum allowlist and bounded JSON keys/size; DB timestamp; INSERT only. |
| `tenant_api.append_tenant_event(event_type, request_id, target_type, target_id, outcome, reason, details)` | App / `opspilot_tenant_audit_owner` | Actor and organization derived from transaction-local principal and tenant after FastAPI membership/permission checks; caller cannot supply actor/org; event allowlist and bounded payload; INSERT only under forced tenant RLS. |

For each function, table access is granted only to its NOLOGIN owner, ownership cannot be assumed, owner has no LOGIN/BYPASSRLS and is not table owner, and all target tables use ENABLE+FORCE RLS. Exact effective grants: resolver owner has SELECT on only `external_identities(issuer, subject, account_id)` and `accounts(id, status)`; session owner has SELECT/INSERT/UPDATE on `sessions` and SELECT on `accounts`; global audit owner has INSERT on `global_audit_events` and SELECT on `sessions` only for deriving actor; organization-discovery owner has SELECT on specified organization/membership columns only; tenant-audit owner has INSERT on tenant audit only. Each owner has an explicit RLS policy on only its table operations (global read policy `USING (true)` is limited to those non-login function owners, with FORCE RLS retained); no runtime login receives direct table grants. Function EXECUTE ACLs: resolver/session/global-audit functions to `opspilot_auth` only; discovery and tenant-audit functions to `opspilot_app` only. PUBLIC EXECUTE revoked on every function. `opspilot_app` cannot execute auth/global-audit functions, and `opspilot_auth_login` cannot execute tenant discovery/audit functions.

Global audit actor binding is explicit: `append_global_event` accepts a nullable session digest, never an actor UUID. For anonymous failure it accepts NULL and forces actor NULL. For any event requiring an authenticated actor it hashes/looks up the exact live session digest and derives the account UUID from that row; unknown/revoked/expired sessions fail the event. Successful login uses a combined `create_session_and_login_event(issuer, subject, digest, expiry, request_id, event details)` function, which resolves the mapping, inserts session and login event in one transaction, and returns only session ID/expiry. Logout uses `revoke_session_and_event(current_digest, request_id, reason)` atomically. Role/membership mutation plus tenant audit insertion is one application transaction under tenant RLS; actor/tenant are derived from validated transaction context and no actor/tenant parameters are accepted by the tenant audit function. These are design requirements, not a claim that a function can establish OIDC trust; the auth process remains trusted. A dedicated owner with `USING (true)` on a global table is an explicit narrow exception to row filtering for that owner, constrained by the function's table/column grants and callable surface, and must be reviewed with catalog-backed tests.

## API, transaction, and browser contract

Proposed endpoints: `GET /api/v1/auth/oidc/start`; `GET /api/v1/auth/oidc/callback`; `GET /api/v1/auth/session`; `POST /api/v1/auth/logout`; `POST /api/v1/auth/renew`; `GET /api/v1/me/organisations`; `POST /api/v1/me/active-organisation`. Callback uses configured issuer/callback only, state, nonce, PKCE S256 (discovery must advertise S256) and verified signature/issuer/audience/time claims. No browser token storage. Callback generic invalid response is 400 `AUTH_CALLBACK_INVALID`; unknown/duplicate/disabled account is 403 `AUTH_NOT_PROVISIONED`; missing/expired/revoked/disabled session is 401 `AUTH_REQUIRED`; membership/permission and forged organization selector is 403 `ACCESS_DENIED`; CSRF is 403 `CSRF_REJECTED`; auth DB or required audit outage is 503 `AUTH_UNAVAILABLE` / `AUDIT_UNAVAILABLE`; success is 303 safe local redirect or 204 for logout/selection.

FastAPI owns OIDC, cookies, session checks, current membership, role/permission checks, tenant context, audit and response authorization. Next.js forwards same-origin API traffic using an allowlist, preserves multiple `Set-Cookie` headers, strips spoofed identity/hop-by-hop headers and makes no security decisions. FastAPI remains authoritative for direct API calls. Restrict CORS to exact trusted origins; browser API use is same-origin. State-changing cookie requests require a session-bound random CSRF token with constant-time comparison and exact Origin validation (same-origin Referer fallback only when Origin absent); reject null, malformed, duplicate, or absent origin proof.

Use opaque 256-bit session IDs, storing only keyed digest/hash server-side. Proposed cookie: `__Host-opspilot_session; Secure; HttpOnly; SameSite=Lax; Path=/; no Domain`. Proposed idle expiry 30 minutes, absolute expiry 12 hours, rotation on authentication/renewal/privilege changes, logout revocation, and per-request account/membership/permission revalidation. These durations and reauthentication details require UTS management approval. Do not log cookies, session IDs, tokens, codes, state, passwords, secrets or full claims. Password creation, recovery and MFA are the selected OIDC provider's responsibility; OpsPilot operator account recovery is dual-approved and audited.

OIDC rate limiting uses source address only as resolved through configured trusted ingress hops; ignore arbitrary forwarded headers. Proposed initial limits: 20 flow starts/source/10 minutes, 10 failed callbacks/source/10 minutes, and monitored global ceiling 1,000 callback attempts/minute. These are engineering defaults requiring load validation before launch. Use coordinated ingress limiting; no issuer-wide throttling per user failure. Limiter outage fails closed with 503 and alert. No Redis is introduced by this design.

## Provider and operations recommendation

**Nonbinding diligence candidate: ZITADEL Cloud**, with managed OIDC preferred for the initial small-team operating model. It has a local-organization-oriented B2B model and published Free/Pro tiers; this is not a selection or procurement approval. Evaluate against regional data handling, DPA/subprocessors, contractual support, MFA/enterprise SSO features, export/exit plan and actual DAU/MAU/organization forecast. Current public prices are volatile: [ZITADEL](https://zitadel.com/pricing/detail), [Auth0](https://auth0.com/pricing), [Clerk](https://clerk.com/pricing), [Cognito](https://aws.amazon.com/cognito/pricing/), and [WorkOS](https://workos.com/pricing). Self-hosted [Keycloak](https://www.keycloak.org/server/configuration-production) removes per-user vendor pricing but transfers HA, upgrades, backup, monitoring, abuse response and on-call to UTS. Auth0 offers mature B2B with plan/connection costs; Clerk provides integrated B2B UX with feature-based tiers; Cognito can be cost-effective inside AWS but has plan/region and user-experience trade-offs; WorkOS is strongest as enterprise SSO/Directory Sync infrastructure, with per-connection economics. All retain local OpsPilot authorization and organization membership.

No accounts were registered and prices were not used as quotes. **UTS management approval required:** provider, hosting model/region, DPA/data residency, budget, forecast users/organizations, enterprise SSO roadmap, and operational support owner.

## Audit contract

Separate global auth/security events (login outcomes, logout/revocation, account lifecycle, identity recovery/link, global administrative actions) from tenant audit events (membership/role changes, organization selection, tenant resource actions, denied access). Common event shape: generated UTC timestamp, request/correlation UUID, event enum, actor account UUID or null, validated organization UUID or null, target type/UUID or null, outcome enum, bounded reason code and allowlisted structured details. Database assigns timestamp; no caller may assert actor/tenant. No secrets, raw tokens, passwords, session identifiers, authorization codes, full claims or unnecessary PII. App may insert but not update/delete; separately controlled reader; retention/export remains D4A approval. Security-sensitive mutations, session issuance and audit insert are atomic. Required-audit failure rolls back and returns 503; failed login stays denied with bounded metric/alert. Append-only is not tamper-proof against DB owner; protect with separated credentials, restricted readers, backup/monitoring and future external immutable export if required.

## Migration and compatibility

1. Expand: add accounts/external identities/membership foreign keys/session/audit structures while retaining legacy `identity_subject` and existing columns.
2. Reconcile: classify every legacy identity as unverified absent provenance; no email linking; quarantine duplicate, orphan and conflicting values; map roles only from an explicit reviewed mapping; unknown values inactive/denied.
3. Validate unique `(issuer, subject)`, foreign keys, account/membership constraints and all source-row disposition counts before granting resolver execution.
4. Install forced RLS, replace the complete inventoried policy set and explicit grants; catalog-verify truth tables and owners.
5. Create/own functions and revoke default PUBLIC ACLs; grant narrow EXECUTE only after policy, grant and constraint verification.
6. Enable protected routes only after end-to-end test gates pass. Keep feature disabled on interrupted phases. Correct forward; no automatic destructive downgrade. Restore means a separately tested backup restore, not schema rollback.

Legacy `identity_subject` is never assumed to be OIDC `sub`; migrate only with issuer provenance and evidence. Keep it during transition; reconcile every row to verified mapping, explicit quarantine, or documented exclusion before eventual removal in a later approved migration. Rollback disables routes and continues forward repair; preserve old columns and backup. Do not reverse identity links or erase audit history automatically.

## QA acceptance specification

The detailed test matrix is in [QA-001](../quality/QA-001-test-strategy.md). Unit, API integration, real-PostgreSQL integration using non-bypass runtime roles, security-negative, deterministic browser E2E and operational/fault tests are distinct layers. Each test records fixture IDs, command, sanitized evidence path and PASS/FAIL/BLOCKED/NOT VERIFIED. Required cases include unauthenticated and malformed sessions; state/nonce/PKCE, issuer/audience/signature failures; unknown/duplicate/disabled identity; expiry/revocation; CSRF; forged organization selectors; cross-tenant read/write; membership removal during session; privilege escalation; connection reuse; missing/malformed context; audit-store failure; redaction; browser login/logout/expiry/outage; and migration interruption/restore. Exact outcomes are asserted in QA-001. Release gate requires every protected route mapped to a named permission and test, zero unresolved Critical/High, no secrets in logs, complete migration/catalog evidence and passing browser E2E.

**Browser E2E gate rule (added 2026-11-26; historical note):** browser E2E is satisfied only by executed browser evidence recorded as PASS with fixture IDs, command, and sanitized evidence path. **BLOCKED and NOT VERIFIED evidence can never be represented as PASS, in any summary row, gate statement, or release note.** At the time of that 2026-11-26 note, the R0.1 browser criterion remained BLOCKED (computer-use URL policy), the R0.1 QA gate remained OPEN / NOT APPROVED, and no R0.2 browser E2E execution had occurred. A later browser E2E run on 2026-12-06 passed 43 tests (29 auth/tenant + 14 inventory, including owner and mobile a11y and `E2E-ERROR-002` database-outage recovery) locally and in CI run `47622254409` on `3860273`; it is not accepted and does not change this rule. Passing non-browser checks — HTTP 200 on the readiness proxy, `next build`, lint/typecheck/audit — do not cover this gate and must not be aggregated into it.

## Independent second reviews and disposition

These are fresh second-round reviews of revised documents, not review of implementation:

| Specialist | Finding | Disposition |
|---|---|---|
| Security | Not ready. High: resolver remains existence oracle and effective RLS boundary; Medium: complete ACL/membership and enforceable throttling | Corrected docs now explicitly identify oracle, specify separate auth pool/role/schema ACL baseline and proposed trusted-source limits/fail-closed outage. Residual oracle/process-compromise risk remains subject to UTS management decision; effective SQL still needs DB review and executable tests. |
| Backend/API | Not approved. First-admin ceremony, UTS management decisions, remaining stale architecture gates and generic protected route inventory | Architecture text reconciled at the design level; `IA-1..IA-6` trace keys added to QA. First-admin D5, provider, session durations, permission matrix and route-permission inventory remain approval/implementation prerequisites. |
| Database | Approve with changes, not ready. High: policy composition incomplete and session/audit function grants not proved; Medium: schema/default ACLs and migration enablement ordering | Final effective policy catalog and ACL baseline are specified as a gate; per-function ownership/grant contracts and exact ordered migration phases are stated. This resolves the design ambiguity, not execution evidence. Independent SQL-level DB review remains mandatory before coding. |
| QA | Approve with changes, not final executable spec. Incorrect story IDs/D7 mapping, vague assertions, E2E outage behavior and migration interruption phases | QA matrix now maps to architecture requirement IDs pending story register, corrects audit to D4A, gives concrete own/foreign row assertions and event fields, proxy/CORS outcomes, and names migration stops. Detailed row-to-route/permission/fixture/evidence register still must be produced before implementation acceptance. |

No reviewer authorized implementation. A further targeted review of the latest QA/security/backend corrections found no new Critical/High beyond the stated gates; Backend identified one callback-path wording issue, corrected in this revision. The database specialist's most recent review still identified a High around effective function grants/audit actor binding; those details have now been expanded in this revision, but that reviewer has not yet returned a verdict on the correction. Review closure is therefore **provisional**, not a claim that specialists approved all final text.

## Independent review record (Nemotron 3.5 Super VL Free)

On 2026-11-26 an independent architecture/security review of the Release 0.2 document set (`platform-control-plane-architecture.md`, `ADR-006-platform-control-plane.md`, `identity-access-architecture.md`, this closure record, `RELEASE-0.2-IMPLEMENTATION-PLAN.md`, `QA-001-test-strategy.md`) was performed using **Nemotron 3.5 Super VL Free**. The findings were reconciled against the repository rather than accepted wholesale. Disposition of each finding:

| # | Finding | Disposition | Basis |
|---|---|---|---|
| 1 | Platform permission catalogue mismatch: `platform.support.execute` used in role/QA text but undefined; `platform.break_glass.execute` used only in QA-001; §4.1 listed four roles while §14.1 listed three | **Accepted** | Verified by search: `platform.support.execute` appeared only in architecture §4.1 and QA-001 rows; `platform.break_glass.execute` only in QA-001 `PCP-REQ-15`. Closed with architecture §6.4 catalogue, §10 route note, §14.1 role fix |
| 2 | Identity resolver documentation does not match the current SQL | **Accepted** | Verified by reading `0003_identity_control_plane.sql`: `LIMIT 1`, bare `uuid` return, no input bounds, no RLS on `auth` tables, shared function owner, direct EXECUTE grant. Comparison table added to `identity-access-architecture.md` |
| 3 | QA-001 proxy requirements conflate current and future behaviour | **Accepted with modification** | Verified: only the readiness proxy has recorded evidence; the `[...path]` catch-all proxy exists in the worktree but is untracked, unapproved, and untested, and its target auth routes do not exist. QA-001 now states the distinction rather than treating either as satisfying `WEB-02`/`PCP-WEB-02` |
| 4 | Browser E2E gate could allow blocked evidence to read as passed | **Accepted** | R0.1 browser evidence is BLOCKED while several adjacent checks are PASS; explicit BLOCKED≠PASS rule added to QA-001 and this record |
| 5 | Repository untracked-path count | **Accepted after independent verification (count corrected)** | `git status --porcelain` shows 11 modified tracked files (as documented) and **9** untracked paths, not 7: 2 frontend, **6 docs**, 1 migration. The correction is recorded in the repository-state section above |
| 6 | Audit event requirements in architecture exceed what migration 0003 provisions | **Accepted** | Verified: two-value event enum, no tenant audit writer, `audit_events` privileges fully revoked from `opspilot_app`. Gap statement added to architecture §11, this record, and QA-001 |
| 7 | Break-glass governance controls and approval decisions are unspecified | **Accepted as to controls; modified as to approvals** | Required controls now tabulated in architecture §12.2; all approval decisions (enablement, approvers, notification, validity, review owner) explicitly recorded as **unresolved UTS management decisions** — none invented or closed |
| 8 | Implementation sequencing allows identity/session work to precede reviewed database work | **Accepted** | The seven-step dependency order is now stated in this record, the plan, ADR-006, the platform architecture §15.4, and the identity architecture; control-plane tables must ship in scoped migrations, not the identity migration |
| 9 | Release 0.2A readiness should be stated | **Accepted** | **NOT READY** is explicitly retained in this record's header, ADR-006, the plan, and QA-001 |
| 10 | Record the reviewing model and separate findings from facts | **Accepted** | This section; findings are attributed to Nemotron 3.5 Super VL Free and are labelled reviewer opinion, distinct from repository-verified facts |

Not adopted: no reviewer verdict, approval, or Managing Director decision was inferred or closed; no claim of passed security/database/QA review was introduced; no proposed functionality was recorded as implemented; and no architecture redesign beyond reconciling the verified mismatches was made. The review itself does not clear any gate.

## R0.1 record reconciliation and repository hygiene

MD's supplied declaration records R0.1 completed and published at `02c5cb8` / `v0.1.0`. QA-001 preserves the historical QA status OPEN / NOT APPROVED because browser rendering/accessibility/failure-recovery evidence was blocked. The declaration did not expressly accept that gap; these are distinct authorities and neither statement overwrites the other.

### Actual repository state (2026-11-26 inspection)

- HEAD remains `02c5cb8` / `v0.1.0`; branch `main`; no commits, tags, staging, or history changes were made.
- 11 tracked files are modified and **9 paths are untracked (2 frontend, 6 docs, 1 migration)**. All are preserved. (The prior revision of this record stated 7 untracked paths / 4 docs; verified 2026-11-26 with `git status --porcelain`, which lists 11 modified tracked files and 9 untracked paths: the `[...path]` proxy directory and `authenticated-workspace.tsx`, six documentation files — ADR-005, ADR-006, this closure record, identity-access-architecture, platform-control-plane-architecture, and the Release 0.2 implementation plan — plus `0003_identity_control_plane.sql`. The count was corrected rather than carried forward.)
- The worktree contains partial Release 0.2 code and documentation: `apps/api/opspilot_api/config.py`, `db.py`, `pyproject.toml` (adds `authlib` but `uv.lock` is not updated), `compose.yaml`, `.env.example`, `infra/db/init/10_create_runtime_role.sql`, the frontend proxy and auth workspace, and the draft migration.
- `apps/web/tsconfig.tsbuildinfo` is tracked and modified; `.gitignore` now ignores `*.tsbuildinfo`. It was **not** deleted.
- No R0.2 test has been executed. `.pytest_cache` is stale (2026-11-24) and records a prior `apps/api/tests/test_health.py` failure/collection issue.
- No CI workflow files exist.

### Confirmed migration 0003 risks (historical; archived draft)

The following risks apply to the superseded draft `0003_identity_control_plane.sql`, now archived at `docs/architecture/archive/0003_identity_control_plane.unapproved.sql`. It is **not approved for execution**. The current `0003_identity_session_foundation.sql` and `0004_oidc_transaction_store.sql` replace it and are covered by `tests/test_identity_database.py`; they remain unapproved pending independent review.

Confirmed by inspection of the archived draft:

1. Tenant/user custom GUCs remain forgeable by `opspilot_app`; RLS is not an authentication boundary.
2. Existing `ALL` policies are combined with additional permissive self-select policies (PostgreSQL ORs permissive policies), contradicting the approved command-specific policy design.
3. Tenant audit write/read is revoked without a replacement writer; global audit is limited to `login_succeeded`/`session_revoked`.
4. Existing RLS integration tests rely on `opspilot_app` INSERT/UPDATE/DELETE and `audit_events` SELECT, which 0003 removes.
5. `opspilot_auth_login` is created only by the init script, so 0003 fails on existing volumes where init is skipped.
6. A cluster-level role (`opspilot_auth_fn_owner`) is created inside a database migration, requiring `CREATEROLE`/superuser and creating cross-database risk.
7. Session rotation, CSRF storage, keyed digest/key ID, and disabled/pending account states are absent.
8. `validate_web_session` accepts caller-supplied time and idle interval.
9. The frontend proxy rejects the external OIDC start redirect.
10. Required backend auth endpoints do not exist (FastAPI exposes health only).
11. The identity resolver diverges from its documented contract: `auth.resolve_verified_identity` returns a bare `uuid` instead of `(account_id, account_status)`, resolves duplicates with `LIMIT 1` (arbitrary winner) instead of failing closed on count ≠ 1, and performs no function-level input length/null validation.
12. `0003` never enables or forces RLS on any `auth` table; uses one shared `opspilot_auth_fn_owner` for resolver, session, and audit functions instead of dedicated owners; grants all-column `SELECT` on `auth.accounts` and `auth.external_identities` to that owner; and grants function `EXECUTE` directly to `opspilot_auth_login` instead of through the `opspilot_auth` group as documented. The documented contract-versus-implementation comparison is in `identity-access-architecture.md` § "Identity resolver: documented contract versus current SQL implementation".

### Platform Control Plane scope decision

UTS approved the Platform Control Plane as a first-class Release 0.2 architectural component. Release 0.2 must establish its minimum foundation (platform identity/roles, protected platform routes, basic tenant lifecycle, staff foundation, platform audit, operational overview, separation from customer administration, support-access architecture). Billing/payment, advanced subscriptions/usage analytics, advanced feature flags, MSP commercial management, advanced incident management, and enterprise federation remain later releases. The architecture is recorded in `platform-control-plane-architecture.md` and `ADR-006`; it is **not implemented**.

### Outstanding technical and UTS management decisions

- Identity/session implementation and migration rewrite (blocking).
- Platform schema, permission catalogue, route inventory, and support-grant model. The proposed catalogue (including `platform.support.execute` and `platform.break_glass.execute`) is now recorded in `platform-control-plane-architecture.md` §6.4 but is **not approved**.
- Platform operator access scope, support-approval policy, break-glass governance.
- Audit retention/export, legal hold, and reader role.
- Provider, region/residency, budget, and production threat disposition.
- Whether the control plane is enabled in R0.2 acceptance or behind a feature gate.

### Break-glass governance: required controls and unresolved approvals

Required controls (design requirements; **none implemented, none approved**): a distinct `platform.break_glass.execute` permission held by no default role; dual-operator sign-off by two distinct named operators with no self-approval; a mandatory recorded incident/ticket reference; a short maximum validity with automatic expiry; immediate notification of the affected customer and a UTS security contact; a separate append-only break-glass audit event; and a documented post-incident review.

Unresolved decisions that remain with the Managing Director — none may be assumed decided:

- Whether break-glass is enabled in Release 0.2 at all, or deferred so that approved support grants are the only customer-data path.
- Who may approve a break-glass invocation, and the appointment of the two required operators.
- Whether customer notification is mandatory or best-effort, and to whom.
- Maximum validity window, post-incident review owner and window.
- Technical: the invocation route/method is not yet designed.

### Required implementation sequence (dependency order)

Database design and reviewed migration provisioning precede dependent identity/session implementation. The mandated order is:

1. Finalise identity/session database design.
2. Redesign and independently review migration and role provisioning.
3. Review and correct RLS policy composition and database privileges.
4. Implement the FastAPI identity/session boundary.
5. Verify authentication, session lifecycle, CSRF, and tenant isolation.
6. Independently review the completed identity/session boundary.
7. Begin Platform Control Plane implementation.

Control-plane tables are introduced in appropriately scoped, separately reviewed migrations and are **not** bundled into the identity migration; the archived draft `0003_identity_control_plane.sql` must not be extended to carry platform tables.

### Audit contract versus migration 0003

The audit contract above is not implemented by the current draft: `0003` allows only `login_succeeded` and `session_revoked` in `global_audit_events.event_type`, creates no tenant audit writer, and revokes `SELECT` plus all DML on `audit_events` from `opspilot_app`, removing the application-level tenant audit path entirely. QA-001's `AUD-01..03` and `PCP-AUD-01..03` therefore cannot be executed against `0003`. Closing this gap requires a separately reviewed audit schema/function migration; it is not closed by this document.

### Independent review requirements

Security, Database, Backend/API, and QA must independently review the revised migration, platform schema, permission matrix, support workflow, and executable evidence. No gate passes without reproducible negative-test evidence. The 2026-11-26 review by Nemotron 3.5 Super VL Free was a documentation/architecture review; it does **not** satisfy any of these requirements and does not constitute Security, Database, or QA review of implementation.

## Technical dispositions and readiness

On 2026-11-26, UTS set the technical direction for this phase. Commercial, legal, provider, hosting-region, budget, retention/export and production-risk decisions remained subject to UTS management approval. The technical dispositions are recorded in the [Release 0.2 implementation plan](../product/RELEASE-0.2-IMPLEMENTATION-PLAN.md#11-decision-register--technical-disposition-for-this-phase): provider-neutral OIDC with login disabled pending credentials/terms; local-only Compose scope; operator CLI bootstrap; explicit session and role defaults; no MSP, invites, self-service organization creation, MFA or enterprise SSO in this phase; and acceptance of the shared-process/custom-GUC residual for non-production implementation only. Commercial, legal, provider, hosting-region, budget, retention/export, and production risk decisions remain outside this technical delegation.

**Status: NOT READY for protected-route activation or Release 0.2 acceptance.** Technical implementation is now authorized within the non-production limits above. The second reviewers identified High findings, latest proposed SQL has not received a fresh database review, and per-route QA traceability plus executable security evidence are prerequisites to activation. Documented decisions and code changes do not clear those gates. I retain final release authority; Security, Database and QA must independently review the implementation and evidence before any protected workflow is accepted.

## Identity control-plane boundary and evidence snapshot

The proposed identity control plane is the OpsPilot application authority for verified local accounts, external identity mappings, organization memberships, roles/permissions, sessions, and security audit. It is distinct from the **UTS Platform Control Plane** administrative domain described in `platform-control-plane-architecture.md`; this section covers the shared identity/session boundary that both platform and tenant authority depend on. The tenant data plane is the organization-scoped operational data accessed only after FastAPI resolves the authenticated account, validates current membership and permission, and establishes transaction-local tenant context. The browser, Next.js UI/proxy, OIDC claims, and caller-supplied organization selector are not authorization authorities. PostgreSQL RLS remains a second enforcement layer; the documented custom-GUC limitation means it is not a defense against arbitrary SQL under the runtime credential.

This boundary describes the target design. Repository inspection on 2026-11-26 confirmed it was not implemented at that snapshot: the FastAPI surface was health-only; `set_tenant_context(session, tenant_id)` accepted a UUID argument without identity or membership validation; migrations `0001` and `0002` installed tenant-only policies and broad CRUD grants for organizations/memberships; and no auth schema, account/session model, OIDC endpoints, or protected operational routes were present. Existing RLS tests that set context directly therefore could not establish control-plane authentication or end-to-end tenant isolation. The dispositions in the table below are the **historical 2026-11-26 snapshot**. Current local status is recorded in the 2026-12-06 reconciliation at the top of this document and in the [gate reconciliation](../quality/RELEASE-0.2A-GATE-RECONCILIATION.md); local implementation is not acceptance.

| Readiness evidence | Current disposition | Evidence required to clear |
|---|---|---|
| Trusted authentication and session control plane | **NOT IMPLEMENTED** | Approved provider/operating model and bootstrap decisions; OIDC validation, opaque session lifecycle, CSRF and fail-closed behavior implemented and independently tested. |
| Membership-derived authorization and tenant context | **NOT IMPLEMENTED; known trust gap remains** | Remove caller-selectable tenant authority; implement verified-principal → active membership → permission → transaction-local context chain; test direct API and proxy denial cases. |
| Database control-plane isolation and RLS contract | **PROPOSED; NOT EXECUTED** | Reviewed migrations/functions/grants; catalog evidence for exact policies, ownership, ACLs and role memberships; negative integration tests under the actual runtime roles. |
| Platform Control Plane minimum foundation | **NOT IMPLEMENTED** | Reviewed platform schema/roles, platform permission catalogue, protected routes, tenant lifecycle, staff foundation, platform audit, operational overview, support-grant workflow, and executable negative tests. |
| Route-to-permission and QA traceability | **INCOMPLETE** | Approved route inventory mapped row-by-row to permission, requirement, fixture, test ID and sanitized evidence artifact. |
| Independent architecture/security/database/QA closure | **PENDING** | Fresh reviewers assess the final proposed SQL and implementation evidence; all Critical/High findings resolved or explicitly dispositioned by the accountable authority. |
| Release acceptance | **NOT APPROVED** | Every Must acceptance criterion passes with reproducible evidence; QA disposition and accountable human go/no-go are recorded separately. |

No architecture-ready, implementation-ready, or release-ready status is inferred from document completion. Any later status change must cite the evidence artifacts above and identify the reviewers and accountable decision maker; missing, blocked, or unverified evidence keeps the relevant gate open.
