# Identity and access architecture

> **Architecture reference ? verify against current code.** This document contains detailed design history. The current identity/session and tenant boundaries are summarised in [current architecture](README.md) and [security overview](../security/README.md).

**Status:** Technical baseline selected for non-production implementation under AI Operations Director delegation (MD, 2026-11-26); provider selection remains pending. The Managing Director has approved the Platform Control Plane as a first-class Release 0.2 component (ADR-006); this document now reconciles platform, organisation, and future MSP authority. The identity/session boundary described below is committed on `release/0.2a-verification` (PR #1, draft); migrations `0003_identity_session_foundation.sql`, `0004_oidc_transaction_store.sql` and `0006_oidc_browser_binding.sql` remain **unapproved** until independent review. The superseded draft `0003_identity_control_plane.sql` is archived unapproved and is not executed. Reconciled 2026-11-26 against an independent architecture/security review performed with **Nemotron 3.5 Super VL Free**; its findings are reviewer opinions, not implementation facts, and confer no approval.
**Date:** 2026-11-26
**Scope:** OIDC, browser sessions, local accounts and memberships, platform versus organisation RBAC, PostgreSQL tenant context, and audit for the Next.js + FastAPI + PostgreSQL modular monolith.

## Recommendation

Use OIDC Authorization Code flow with FastAPI owning the callback and all authentication/session decisions. FastAPI validates the provider response, maps the verified issuer and subject to a local account, creates and validates an opaque server-side PostgreSQL session, and sets/clears the browser's `HttpOnly` cookie. Next.js and its same-origin proxy may forward `/api/v1/*` to FastAPI and gate UI routes for user experience only. They are not security boundaries; FastAPI authenticates and authorizes every protected API request, including requests made directly to the API.

Prefer a managed OIDC provider as an operating model, but select no vendor here. Compare Auth0, Clerk, Cognito, and ZITADEL with self-hosted Keycloak against forecast usage, B2B/SSO roadmap, hosting region, data terms, support, operations, and total cost. Custom authentication is not recommended. Provider and spend require MD approval.

### Phase technical disposition

The MD delegated technical architecture decisions for this phase to the AI Operations Director. The implementation baseline is provider-neutral OIDC Authorization Code + PKCE S256; configured issuer/client/callback only; no email linking or public provisioning; operator-controlled one-time bootstrap; opaque PostgreSQL sessions with 30-minute idle and 12-hour absolute expiry; Secure/HttpOnly/SameSite=Lax host-only session cookie; cookie-bound CSRF and exact Origin validation; and deny-by-default local roles (`owner`, `admin`, `member`, `viewer`). Provider/vendor, production hosting, and external login activation remain unselected. Login stays disabled until provider configuration is approved and supplied. The technical acceptance of separate app/auth database credentials is limited to local/non-production implementation: both credentials remain inside one FastAPI process, and custom GUC tenant context remains forgeable by arbitrary SQL under the tenant credential.

## Constraints and current state

- ADR-001 accepts a Next.js frontend, one FastAPI modular monolith, and PostgreSQL. Avoid a separate authentication service absent demonstrated need.
- ADR-002 says FastAPI validates credentials and constructs a trusted principal; it resolves active organization membership, applies server-side RBAC, and derives tenant scope. A client tenant identifier is only a selector. Cross-organization support must be explicit and audited.
- FastAPI now implements the authentication/session boundary: provider-neutral OIDC Authorization Code + PKCE S256, PostgreSQL-backed opaque sessions, CSRF and Origin validation, logout, `/api/v1/me`, and `/api/v1/me/organisations`. OIDC login remains disabled until issuer and client configuration is supplied.
- Migrations `0003_identity_session_foundation` and `0004_oidc_transaction_store` add the `auth` schema, issuer/subject identity links, account-bound sessions, global audit events, and one-time OIDC transaction storage. Migration `0006_oidc_browser_binding` binds each transaction to the browser that started it (SEC-01). Runtime roles cannot read auth tables directly; they execute only reviewed `auth.*` functions.
- FastAPI establishes tenant context only after session validation, verified account resolution, active membership, and a permission check. `set_tenant_context(session, tenant_id)` still accepts any UUID and transaction-local GUCs remain caller-settable; RLS is defence in depth, not authentication.
- `organisation_members` now carries a nullable `account_id` linked to `auth.accounts`. Email is not an identity key and is never used for automatic linking.
- Authenticated tenant operations are implemented for account profile and organisation discovery. Broader tenant workflows, platform administration, and MSP authority remain deferred.

## Implemented boundary (Release 0.2A)

### Authentication routes

| Route | Behaviour |
|---|---|
| `GET /api/v1/auth/oidc/start` | Generates state, nonce, PKCE S256 values, and a browser-binding secret; persists a one-time transaction and sets the binding as a short-lived cookie; redirects only to the configured issuer. |
| `GET /api/v1/auth/oidc/callback` | Consumes the transaction only when state **and** browser binding match, redeems the code, validates the ID token, resolves `(issuer, subject)`, creates a session, and sets the cookie. |
| `GET /api/v1/auth/session` | Returns `authenticated`, safe account/session timestamps, and the session-bound CSRF token; never the raw token or digest. |
| `POST /api/v1/auth/logout` | Requires Origin and CSRF validation when authenticated, revokes the server session, clears the cookie, and returns `logout_url`: an RP-initiated logout redirect (validated discovery `end_session_endpoint` + stored encrypted `id_token_hint` + configured `post_logout_redirect_uri`) so the browser also ends the IdP SSO session. `logout_url` is null when the provider advertises no end-session endpoint or no hint was stored; local sign-out still completes. Repeated calls are safe. |
| `GET /api/v1/me` | Returns safe profile metadata for the verified account only. |
| `GET /api/v1/me/organisations` | Returns only active organisations reachable through the verified account's active memberships. |

### OIDC trust and configuration

The issuer, client ID, client secret, callback URI, scopes, and discovery URL
are configuration only; no request value is accepted as an issuer or discovery
URL. Discovery must return the exact configured issuer. Only asymmetric
signing algorithms are accepted. Discovery must also advertise `S256` in
`code_challenge_methods_supported`; a missing, malformed or non-S256 value
fails closed before any authorization redirect and is never downgraded to
`plain`. The ID token signature, issuer, audience, authorized party, expiry,
issued-at time, subject, and nonce are validated against the issuer JWKS with a
bounded cache and one forced refresh for key rotation. Login stays disabled
unless all required OIDC settings are present; production rejects HTTP issuer,
callback, or web origins and insecure cookies.

### OIDC transaction persistence

`auth.oidc_transactions` stores SHA-256 digests of `state` and the browser
binding, the expected `nonce`, an AES-GCM ciphertext of the PKCE verifier, a safe
local return path, a request ID, and database-derived timestamps.
`auth.create_oidc_transaction` sets a 10-minute expiry. The binding value is a
256-bit CSPRNG secret returned only to the initiating browser as an `HttpOnly`,
`Secure` outside local HTTP, `SameSite=Lax` cookie scoped to the callback
directory; a `__Secure-` prefix is used outside development.
`auth.consume_oidc_transaction` performs an atomic conditional update that
requires both digests, so concurrent workers, restarts, missing or mismatched
bindings, replayed state, consumed transactions, and expired transactions all
fail closed. A mismatched binding consumes nothing, so an injected callback
cannot burn the legitimate login.

### Session lifecycle

The browser holds a 256-bit opaque token in an `HttpOnly`, host-only cookie.
PostgreSQL stores only its SHA-256 digest. `auth.create_session` derives a
30-minute idle expiry and 12-hour absolute expiry from `now()`;
`auth.validate_session` checks account status, revocation, and both expiries and
extends idle time only up to the absolute expiry. `auth.rotate_session`
preserves the absolute expiry and revokes the old digest. `auth.revoke_session`
is idempotent and audit-logged. A database outage fails protected requests
closed with HTTP 503.

### Cookie and CSRF behaviour

The cookie uses `Path=/`, no `Domain`, `HttpOnly`, an explicit `SameSite`
policy (`lax` by default for the top-level OIDC callback), and `Secure` outside
local development. Production requires a `__Host-` prefixed name. Unsafe
requests require both an exact trusted `Origin` and an `X-CSRF-Token` derived
from the session token with `SESSION_CSRF_SECRET`; comparison is constant-time.
Safe GET requests do not require a CSRF token.

### Database roles and identity resolution

The tenant pool uses `opspilot_app`; the auth pool uses
`opspilot_auth_login`, which inherits only the `opspilot_auth` function-execution
group. Runtime roles cannot read auth tables or assume function-owner/migrator
roles. Identity resolution calls `auth.resolve_verified_identity(issuer,
subject)` and accepts only one active account for the exact verified pair.
Email is never used for linking. Unknown, ambiguous, disabled, or inactive
identities fail closed.

### Tenant context

For an organisation operation, FastAPI validates the session, obtains the
account from the database, checks active membership and organisation status,
checks the named permission, and only then sets `app.tenant_id` from the
validated membership row. `app.user_id` is set only from the validated account.
Request headers, query parameters, bodies, cookies, and provider claims are
never authoritative identity or tenant proof. The accepted GUC residual is
recorded in [SEC-001](../security/SEC-001-tenant-guc-residual-risk.md).

### Local test issuer

The API tests use an in-process `httpx.MockTransport` issuer with generated
signing keys. They exercise discovery, JWKS, authorization URL construction,
code exchange, and valid and invalid ID tokens without a network provider.
The endpoint tests use synthetic identities and in-memory auth/tenant stores;
the opt-in disposable PostgreSQL suite exercises the real functions and
migration `0004`. See [local setup](../setup/README.md).

### Known limitations

- No production identity provider is selected, registered, or deployed.
- No platform-administrator, MSP, billing, invitation, or self-service
  organisation capability is included.
- Session rotation exists in the database, auth store and `POST
  /api/v1/auth/renew`; it remains subject to independent review.
- Expired OIDC transaction rows are pruned in bounded batches (100 rows per
  new transaction) by migration `0007_oidc_transaction_retention`, which also
  adds an `expires_at` index and a delete policy restricted to already-expired
  rows for the function owner. There is no separate scheduler; cleanup happens
  only when a login starts, so an idle instance keeps expired rows until the
  next login or an operator-run cleanup. A production housekeeping schedule and
  retention period remain owner decisions.
- Browser end-to-end login through the Next.js proxy is exercised by the
  deterministic-stub Playwright suite but remains subject to independent QA
  acceptance.
- The callback rejects malformed (non-ASCII, non-printable or oversized) state
  and binding values before hashing so they fail closed. Nginx applies a
  dedicated, configurable per-source limit (default `2r/m`, burst `20`) to
  exactly `GET /api/v1/auth/oidc/start` and returns `429`. The limit is
  per-instance and in-memory, so it is not a distributed limiter and its values
  are not load-tested; tuning remains an operational decision.
- Nginx overwrites any client `X-Request-ID` with its own request ID; the
  Next.js proxy validates or generates one, FastAPI validates it and echoes it,
  and structured request logs carry it. The access logs record the normalized
  path (`$uri`) and not the raw request target, and the Uvicorn access logger is
  disabled, so the OIDC callback's `code` and `state` query values are not
  written by the access logs to disk or stdout. Residual (SEC-OC-03,
  suspected): the global Nginx `error_log` at `warn` may embed the request
  line, including a query string, on upstream errors; the sentinel gate
  probes successful requests only. Independent security review must
  disposition this residual.
- Tenant GUCs remain forgeable by arbitrary SQL under the tenant runtime
  credential; the residual is accepted only for Release 0.2A non-production
  implementation.

## Architecture and request flow

```mermaid
flowchart LR
  B[Browser] -->|Same-origin HTTPS; opaque cookie| W[Next.js UI + reverse proxy]
  W -->|/api/v1/* pass-through| F[FastAPI modular monolith]
  B -->|OIDC redirect and callback| F
  F <-->|Authorization code; PKCE S256; state; nonce| I[Approved OIDC provider]
  F --> O[Validate OIDC response and resolve account]
  O --> S[Validate/create opaque PostgreSQL session]
  S --> P[Trusted FastAPI principal]
  P -->|same DB transaction: set app.user_id| R[Self-membership RLS lookup]
  R -->|validate membership and permission| T[Set app.tenant_id from membership row]
  T --> D[(PostgreSQL forced RLS tenant data)]
  F --> A[Security/domain audit events]
```

1. Browser starts sign-in at FastAPI. FastAPI creates transaction-specific `state`, `nonce`, PKCE `S256` verifier/challenge values, and a 256-bit browser binding, then stores only the state and binding digests plus one-time flow state server-side. It returns the binding in a short-lived, host-only, `HttpOnly`, `SameSite=Lax` cookie scoped to the callback path and redirects to a configured, allowlisted issuer with an exact registered callback URI. No user-supplied issuer/discovery URL is accepted.
2. Provider returns an authorization code to FastAPI. FastAPI consumes the one-time transaction only when the callback state and browser-binding cookie both match, then redeems the code server-side and validates the OIDC response: signature and permitted algorithm, exact issuer, client audience/authorized party as applicable, expiry/not-before, nonce, and code/PKCE binding. A missing, mismatched, expired, or replayed binding fails closed without consuming the legitimate transaction. Use a maintained library, pinned issuer configuration, safe JWKS caching/rotation, HTTPS, and no implicit flow.
3. From the verified `(issuer, subject)`, FastAPI resolves an existing local account mapping or follows an explicitly approved provisioning path. `(iss, sub)` is the stable external identity key; email, display name, groups, and organization claims are mutable attributes, never account keys or grants. Do not automatically link by email. Linking requires proof of both identities or an audited administrative action.
4. FastAPI creates a cryptographically random opaque session identifier, stores only its hash and bounded metadata in PostgreSQL, and returns it as a `Secure`, `HttpOnly`, host-only, `SameSite=Lax` cookie (`__Host-` prefix where deployable; `Path=/`, no `Domain`). The callback response redirects to a safe local UI route. Provider and API tokens are never exposed to browser JavaScript or stored in browser storage.
5. Browser calls same-origin `/api/v1/*`. Next.js proxy passes the cookie and request through without creating identity headers, changing authorization, or making tenant decisions. FastAPI hashes and validates the session, expiry, revocation, and account status; it constructs the trusted principal. Direct calls to FastAPI require the same valid session and authorization. UI route gating is only user experience.
6. For an organization-scoped API operation, FastAPI validates CSRF/origin protections for cookie-authenticated state changes, resolves the requested organization against the principal's current memberships, checks membership status and operation permission, sets transaction-local tenant context from the validated row, and performs all tenant-owned reads/writes in that transaction. Client organization IDs are selectors only. A selected organization stored in a session is not a grant and must be revalidated.
7. Commit or rollback clears transaction-local context. FastAPI returns only authorized data and writes relevant audit events without credentials, raw tokens, authorization codes, full claims, or unnecessary personal data.

### Session lifecycle

Store an opaque random session ID only in the cookie and a hash of that ID in a PostgreSQL session table. Persist account reference, creation/last activity, idle and absolute expiry, revocation, and minimal device metadata. Rotate after authentication and privilege changes; enforce expiry and revocation server-side; never log the raw ID. CSRF tokens and origin checks protect state-changing requests; SameSite is additional defense. Logout revokes the local session and clears the cookie even if the IdP is unavailable. IdP logout is a separate optional redirect.

Define idle/absolute durations, cleanup, account-disablement behavior, and invalidation after membership/role changes before release. PostgreSQL is the initial session source of truth. Do not add Redis solely for sessions; reassess only on measured load or availability need. A DB outage fails closed for protected routes.

## Identity and authorization model

| Entity | Key and purpose | Authority |
|---|---|---|
| External identity | `(issuer, subject)`; one provider principal | Provider authenticates; OpsPilot owns mapping |
| Local account | OpsPilot UUID, status and account-level attributes | OpsPilot |
| Organization membership | `(organization_id, account_id)`, status and role; one account may join multiple organizations | OpsPilot |
| Role/permission | Small role-to-named-permission mapping checked per operation and organization | OpsPilot, enforced by FastAPI |
| Platform grant | Separate, narrow platform capability; never implied by organization owner/admin | OpsPilot, explicitly audited |

Schema direction, not a migration: `accounts`; `external_identities(account_id, issuer, subject)` unique on `(issuer, subject)`; `organisation_members(organisation_id, account_id, status, ...)`; role/permission mapping. Keep tenant composite foreign keys where applicable. Email is mutable verified contact data; do not auto-merge. Current `identity_subject` needs verified issuer mapping before migration. Start with `owner`, `admin`, `member`, `viewer` and named permissions (for example `members.read`, `members.manage`); default deny. Avoid a policy engine until requirements justify it.

### Future MSP access

No implicit MSP/global tenant role, wildcard tenant context, or IdP group grant is included. A later MSP capability requires a separate ADR and explicit grant with grantee, target organization, permissions, purpose/ticket, validity, approver, revocation, and audit reference. Validate current grants per request; use step-up for sensitive work where supported; show active support context. No standing cross-tenant read path.

## Concrete RLS-safe membership bootstrap proposal

This sequence makes pre-tenant membership lookup possible under the existing non-bypass runtime role. It is defense in depth and does **not** make custom PostgreSQL GUCs cryptographically trustworthy.

1. FastAPI validates the OIDC response or an existing opaque server-side session before opening the application transaction. It obtains the verified `(issuer, subject)` and maps that pair to a local `account_id` through a narrowly scoped identity-resolution path. For an authenticated session, the server-side session row is bound to the account; for login, identity mapping must be restricted to the exact verified pair. This lookup must not accept an account ID, issuer, or subject supplied as authorization proof by the browser. The implementation must document how this identity mapping is protected under RLS (for example, the verified login/session resolver path and narrow columns/grants); it must not use a general `BYPASSRLS` API role.
2. Begin one SQLAlchemy transaction. Set transaction-local `app.user_id` only to the `account_id` resolved from the trusted principal/session. Do not derive it from a request field, cookie payload, header, or unverified claim. The value is transaction-local and must be cleared by both commit and rollback.
3. A narrowly scoped RLS policy on `organisation_members` permits `SELECT` only where `account_id = nullif(current_setting('app.user_id', true), '')::uuid`. Grant only the required `SELECT` columns/operation for this bootstrap path. Do not grant self-service writes through this policy. Optionally permit `SELECT` of organization display/status metadata only where an organization has a membership row for `app.user_id`; do not expose other members or tenant data through this policy. This membership policy is additive to, and must be carefully composed with, tenant policies so the lookup cannot enumerate organizations or bypass tenant filters for other operations.
4. Query memberships for that account, validate requested organization membership is active, verify organization status, and resolve the applicable local role/permissions. No row, suspended membership/account/organization, or insufficient permission is denied. A requested organization ID is only a filter on the self-membership query.
5. Only after validation, set transaction-local `app.tenant_id` to the organization ID read from the authorized membership row. Continue tenant-scoped operations and audit writes in the same transaction under tenant RLS. Never set tenant context from the request selector or IdP claims.
6. Commit/rollback ends the transaction and clears both settings. Never return pooled connections with a live transaction or session-level context. Do not reuse an already-open session transaction whose prior operation may have set context; define a single unit-of-work boundary and verify reset on connection reuse.

**Trust limitation:** Any SQL executed with the application database credential can set arbitrary custom GUC values, including `app.user_id` and `app.tenant_id`. A malicious query/SQL injection under that credential could forge both selectors and satisfy these policies. RLS therefore catches missing predicates and limits accidental access; it does not authenticate the application principal or contain arbitrary SQL execution. Primary controls are OIDC/session validation, FastAPI authorization, parameterized SQL, safe query construction, least privilege, and eliminating injection. Do not claim that a runtime credential cannot set these GUCs or that RLS alone guarantees tenant isolation. The exact risk, demonstrated scope, and pending Managing Director decision are recorded in [SEC-001](../security/SEC-001-tenant-guc-residual-risk.md).

Required security tests for implementation: hostile `app.user_id` and `app.tenant_id` values cannot be accepted through HTTP selectors; self-membership policy returns only rows for the transaction `app.user_id`; no/suspended membership is denied; tenant reads/writes are scoped after membership validation; forged selector attempts against direct API and Next proxy are denied; commit and rollback both clear context; pooled connection reuse starts with no inherited user/tenant context; tests use the non-superuser, non-`BYPASSRLS` runtime role. Review interactions between self-membership and tenant policies explicitly.

## Audit and operations

Audit login outcomes, identity link/unlink, account disablement, membership invitation/activation/suspension, role/grant changes, session revocation, authorization denials, and future delegated support access. Include timestamp, request ID, actor account, organization if known/authorized, action, target, outcome, reason code. Exclude secrets and full claims. Restrict audit reads; make runtime writes append-only; define retention/export. High-risk mutation behavior when audit persistence fails must be explicit.

Monitor OIDC discovery/JWKS and callback failures, session-store health, invalid session/token rates, membership denials, and DB pool pressure without logging credentials. Define incident response for IdP outage/key compromise, account compromise, and forced session revocation before production.

## Threat boundary

| Threat | Controls | Residual risk |
|---|---|---|
| Forged token, issuer confusion, key rotation | Fixed issuer allowlist; signature/issuer/audience/expiry/nonce checks; PKCE/state; vetted library; JWKS rotation | Provider compromise or validation defect |
| Session theft/fixation, CSRF, XSS | Opaque server session, secure cookie, rotation/revocation, CSRF/origin checks, CSP, TLS, bounded lifetime | XSS may act as user; stolen live cookie works until revoked/expired |
| Tenant selector tampering | FastAPI current-membership and permission check; context from membership row | Application authorization bugs |
| Hostile custom GUC / SQL injection | Parameterized SQL, restricted dynamic SQL, central unit of work, least privilege, negative tests | Runtime-role arbitrary SQL can set GUCs and defeat these RLS selectors |
| Email collision/account takeover | `(iss, sub)` mapping; no email auto-link; controlled linking | IdP recovery/assurance remains provider-dependent |
| Stale membership/session | Resolve current membership/role per request initially; define revocation | Additional DB reads; cache needs invalidation design |
| MSP/insider cross-tenant action | No implicit global privilege; future explicit scoped, expiring, audited grant | Human misuse or compromised grant workflow |
| Provider outage/lock-in | OIDC boundary; local accounts/memberships; export/exit review | Login availability depends on provider |

## Provider options and trade-offs

| Option | Benefits | Costs, risks, and fit |
|---|---|---|
| Managed OIDC: Auth0, Clerk, Cognito, ZITADEL (candidates; none selected) | Hosted credential flows, security operations, MFA/account recovery options, scale/support; OIDC reduces protocol coupling | Recurring and feature-based cost; region, DPA, audit/export, B2B capability and outage need review. Fit likely best for a small team if MD accepts terms and cost. Vendor organizations/roles must not replace local OpsPilot authorization. |
| Keycloak self-hosted | Open-source, protocol control and possible data-location control; no per-user license | UTS owns upgrades, HA, DB/backups, monitoring, abuse defenses, email, incident response and on-call. Revisit if data residency, customer control, offline/on-prem or economics justify operational burden. |
| Custom authentication | Maximum control | Rejected for initial scope: UTS assumes password/recovery/MFA/abuse/session/key/incident risk and maintenance without stated need. |

### Indicative published prices (USD, checked 2026-11-24)

Not quotes or procurement recommendations. Prices and feature packaging change; re-check official pages against actual user and organization counts, region, SSO/MFA, support, and contract terms before MD approval.

- [Auth0 pricing](https://auth0.com/pricing): page lists Free at $0, Essentials at $35/month up to 500 MAUs, Professional at $240/month up to 500 MAUs, and enterprise sales pricing; B2B/SSO features depend on plan.
- [Clerk pricing](https://clerk.com/pricing): page lists Pro at $20/month billed annually with 50,000 retained users per app; enhanced B2B at $100/month or $85/month billed annually; SSO connections may add cost.
- [Amazon Cognito pricing](https://aws.amazon.com/cognito/pricing/) and [feature plans](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-sign-in-feature-plans.html): pay-as-you-go/tier pricing; current page describes 50 free MAUs for SAML/OIDC federated users and $0.015 for each additional federated MAU, with different direct-user and security-feature pricing.
- [ZITADEL pricing](https://zitadel.com/pricing): current official page offers Free with 100 DAU, unlimited organizations, and 3 IdPs; Pro starts at $100/month with 25,000 DAU included. Verify current definitions, feature limits, region, support and overage terms before budgeting.
- [ZITADEL B2B solution](https://zitadel.com/docs/guides/solution-scenarios/b2b) and [project overview](https://zitadel.com/docs/guides/manage/console/projects-overview): project grants to partner organizations are relevant to future B2B/MSP federation. ZITADEL explicitly warns that application roles require application-side validation. This supports evaluating it as a candidate, not delegating OpsPilot membership/RBAC to it. Trade-off: its project/grant model may help federation, while OpsPilot still needs local membership, explicit MSP grants, and independent API authorization; assess operational/feature fit and pricing before any selection.
- [Keycloak production configuration](https://www.keycloak.org/server/configuration-production) and [HA overview](https://www.keycloak.org/high-availability/introduction): no per-user software fee, but infrastructure and accountable operations remain material costs.

The repository does not specify region, forecast DAU/MAU, organization counts, enterprise SSO timeline, support needs, or budget. No vendor selection can be inferred from a free-tier headline.

## Technology and decision trade-offs

- OIDC Authorization Code with PKCE `S256`, state, nonce, exact callback matching, fixed issuer/audience and a maintained library; follow [OpenID Connect Core](https://openid.net/specs/openid-connect-core-1_0.html) and [RFC 9700](https://www.rfc-editor.org/rfc/rfc9700.html).
- FastAPI owns OIDC callback, cookie session lifecycle, session validation, principal creation, membership/RBAC, and tenant context. Next.js same-origin reverse proxy forwards `/api/v1/*`; UI gates are not authorization.
- PostgreSQL backs sessions initially; Redis is deferred absent measured need. Small app-owned RBAC; no policy engine.
- Managed provider reduces credential operations but adds recurring cost/vendor dependence. PostgreSQL sessions couple auth availability to the primary DB but avoid another service. Rechecking membership per request favors revocation clarity at the cost of DB reads.
- Forced RLS and custom GUCs provide defense in depth only. They are settable by arbitrary SQL under the runtime credential; parameterized SQL and API authorization are primary controls.

## Assumptions, open decisions, and release gates

### Release 0.2 requirement identifiers

- **IA-1 Identity and session:** verified OIDC principal, issuer-qualified local identity, opaque session and lifecycle.
- **IA-2 Tenant context:** active membership discovery and tenant context derived only from the verified local account and membership.
- **IA-3 Authorization:** server-side named permission checks and default-deny role model.
- **IA-4 Audit:** global and tenant-scoped security event recording with protected attribution.
- **IA-5 Browser flow:** same-origin authentication/proxy behavior, CSRF, protected UI states and logout.
- **IA-6 Migration and operations:** compatibility, data reconciliation, role/RLS installation, recovery and operational controls.

The implementation plan's D1-D8 and D4A record the delegated phase decisions and remaining business/legal decisions. Resolver, session, RLS, API, proxy and test mechanisms are the selected non-production technical baseline, but SQL remains unexecuted and protected routes remain gated on implementation, independent technical review/catalog evidence, and acceptance tests. Earlier sections describing the mechanism as undecided are historical and superseded by the phase disposition at the top of this document.

Assumptions: HTTPS deployment can route same-origin API paths through Next.js; FastAPI is reachable only through intended ingress but still validates every session; shared logical tenancy remains suitable; initial SSO/SCIM and MSP are future needs; demo data stays synthetic.

Before implementation: MD-approved provider, budget and data terms; account invitation/provisioning and linking; MFA/assurance; cookie origin and proxy topology; session lifetime/revocation; audit retention; role-permission catalog; verified migration mapping; narrowly scoped `(iss, sub)` to account resolution under RLS; exact self-membership RLS policy and policy composition; threat review of custom-GUC trust limitation. The membership bootstrap must not use broad `BYPASSRLS`.

Release evidence must cover OIDC validation and replay rejection; cookie flags/CSRF/logout/revocation; identity mapping without email auto-link; direct FastAPI calls; absent/suspended membership; RBAC; forged organization selectors; cross-tenant reads/writes; self-membership policy; hostile GUC tests; transaction rollback and pooled-connection reuse; non-bypass runtime role; audit secrecy and coverage; outage behavior.

## Platform, organisation, and MSP identity reconciliation

The Managing Director has approved the UTS Platform Control Plane as a first-class Release 0.2 component ([ADR-006](ADR-006-platform-control-plane.md), [platform architecture](platform-control-plane-architecture.md)). This adds a distinct authority domain; it does **not** change the tenant identity model, the `(issuer, subject)` identity key, the no-email-linking rule, or the tenant-context chain.

### Three authority domains

| Domain | Principal | Authority binding | Data scope |
|---|---|---|---|
| UTS Platform Control Plane | UTS platform administrator/operator/auditor/support staff | Local account + **platform staff record** + platform role/permission binding | Platform metadata and platform audit. Customer operational data only through an approved, time-limited support grant or separately controlled break-glass. |
| Customer Organisation Administration | Customer `owner`/`admin`/`member`/`viewer` | Local account + active organisation membership + organisation role/permission | One organisation, scoped by FastAPI authorization and forced RLS. |
| MSP Partner Administration (future) | Partner staff | Future explicit delegated grant (organisation, actions, purpose, validity, approver) | Only explicitly assigned organisations, only within grant scope. Deferred; not implemented in Release 0.2. |

### Permission namespaces

- `platform.*` — platform dashboard, tenant lifecycle, staff, platform roles, entitlements, platform audit, support grants, integrations, feature flags, system operations.
- `organisation.*` / `operations.*` — organisation read/administration and operational read/write.
- `msp.*` (future) — delegated partner capability.

The namespaces are disjoint. A platform role never implies an organisation permission; an organisation `owner`/`admin` never implies a platform permission. Unknown actions deny by default.

### Shared identity, separate authority

Platform administrators authenticate through the same OIDC/session boundary as tenant users. After session validation, FastAPI separately resolves:

1. the local account;
2. the platform staff record (active/disabled);
3. the platform role bindings and named permissions;
4. for customer operational data, an active support grant (or break-glass) scoped to the target organisation.

Platform authority is never taken from an OIDC group, JWT claim, client header, or browser route guard. A platform session does not carry tenant data authority. This preserves the established invariant: tenant context is set only after a verified identity and an active, validated membership (or a validated support grant).

### Support access

Platform administrators must not automatically receive unrestricted access to customer operational data. Support access is a separate workflow with requester, approver, target organisation, purpose/ticket, scope, start/expiry, revocation, and complete audit. The requester cannot self-approve; expiry/revocation denies immediately; every action is attributed to the grant. Break-glass is a separate, dual-control, short-lived, audited path, not a standing role.

### Migration 0003 status

The superseded draft `0003_identity_control_plane.sql` is archived at `docs/architecture/archive/0003_identity_control_plane.unapproved.sql`; it is **not approved and must not be executed**. Its confirmed defects are recorded in the [Release 0.2A closure](RELEASE-0.2A-ARCHITECTURE-CLOSURE.md): forgeable custom GUCs; a second permissive self-select policy combined with the existing `ALL` policies; removal of the tenant audit path without a replacement; existing RLS tests invalidated; an init-only login role dependency; a cluster-level role created by a database migration; incomplete session rotation/CSRF storage; caller-supplied session time; no platform schema, routes, or permissions.

The current migrations are `0003_identity_session_foundation.sql`, `0004_oidc_transaction_store.sql` and `0006_oidc_browser_binding.sql`. They implement the `auth` schema, digest-only sessions, one-time browser-bound OIDC transactions, RLS/FORCE RLS, dedicated function owners, and server-derived expiry, and they pass the opt-in disposable-PostgreSQL suite. They remain unapproved until the independent review gate in §"Approval requirements" is recorded.

### Identity resolver: documented contract versus current SQL implementation

Reconciled 2026-11-26, with the table below retained as a historical record of the archived draft. The contract is the **design proposal** in this document (see "Identity resolution recommendation" and the candidate function pseudocode); the right-hand column describes the superseded draft `0003_identity_control_plane.sql`, not the current migrations. This table exists because an independent review (Nemotron 3.5 Super VL Free) flagged that the documentation presented one contract while the SQL in the worktree implemented a materially different function; the differences were verified by reading the archived draft directly. The current `0003_identity_session_foundation.sql` returns `(account_id, account_status)`, fails closed on duplicate mappings with `GROUP BY`/`HAVING`, enables and forces RLS, and derives session expiry server-side; those properties are covered by `tests/test_identity_database.py`.

| Attribute | Documented contract (design) | Current SQL implementation (draft `0003`) | Gap |
|---|---|---|---|
| Return shape | `RETURNS TABLE(account_id uuid, account_status text)` — caller can distinguish an active account from a disabled one | `RETURNS uuid` — only the account ID | Caller cannot see status; contract not met |
| Duplicate/conflicting mapping | `GROUP BY` + `HAVING count(*) = 1 AND a.status = 'active'` → zero rows, fails closed | `LIMIT 1` with no uniqueness-of-result check → returns an arbitrary winner among duplicates | **Fails closed requirement**; QA `ID-02` ("no arbitrary winner") would fail |
| Input bounds | `octet_length(p_issuer) BETWEEN 1 AND 2048`, `octet_length(p_subject) BETWEEN 1 AND 1024` inside the function | No length/null checks in the function; only table `CHECK` constraints of 512 chars exist | Function-level bound validation absent |
| Function ownership | Dedicated `opspilot_identity_resolver_owner` separate from session/audit/discovery owners | One shared `opspilot_auth_fn_owner` owns resolver, session, and audit functions | Separation-of-duties design not met |
| RLS on identity tables | `ENABLE` + `FORCE ROW LEVEL SECURITY` on `auth.accounts` and `auth.external_identities` with resolver-owner-only SELECT policies | No `ENABLE ROW LEVEL SECURITY` statement for any `auth` table in `0003` | Row-level protection of identity tables absent |
| Column grants | `SELECT (issuer, subject, account_id)`, `SELECT (id, status)` only | `GRANT SELECT ON auth.accounts, auth.external_identities` (all columns) | Grants broader than contract |
| EXECUTE grant | `GRANT EXECUTE ... TO opspilot_auth` (group), inherited by the auth login role | `GRANT EXECUTE ... TO opspilot_auth_login` directly | Group/role layering not as documented |
| Session validation | Server-side expiry/revocation derived by the database; no caller-supplied time | `validate_web_session(p_digest, p_now, p_idle)` accepts caller-supplied timestamp and idle interval | Caller-controlled time; already recorded as closure risk #8 |
| Session rotation | Rotation on renewal/privilege change with `rotated_to` linkage | No rotation column or function | Absent |

Consequences recorded here:

- The documented contract and the draft SQL are **not interchangeable**; no document may cite `0003` as evidence that the resolver contract is implemented, and no test may be written against `0003`'s resolver as if it satisfied `ID-02`.
- Closing the gap requires a redesigned and independently reviewed migration (sequencing step 2 below), not an edit to this document's claims.
- Resolution order for Release 0.2A: (1) finalise the identity/session database design; (2) redesign and independently review migration and role provisioning; (3) review and correct RLS policy composition and database privileges; (4) implement the FastAPI identity/session boundary; (5) verify authentication, session lifecycle, CSRF, and tenant isolation; (6) independently review the completed boundary; (7) begin Platform Control Plane implementation. Database design and a reviewed migration precede any identity/session implementation code.

## References

- [ADR-001](ADR-001-modular-monolith.md), [ADR-002](ADR-002-verified-tenant-context-and-rbac.md), [ADR-003](ADR-003-postgresql-and-migrations.md), [ADR-005](ADR-005-identity-provider-and-session-boundary.md), [ADR-006](ADR-006-platform-control-plane.md), [Foundation architecture](foundation-architecture.md), [Platform Control Plane architecture](platform-control-plane-architecture.md), [QA-001](../quality/QA-001-test-strategy.md).

## Release 0.2A architecture closure proposal

**Status:** Proposed for independent review and Managing Director approval. The boundary is committed on `release/0.2a-verification` (PR #1, draft; migration `0003_identity_session_foundation.sql` and the auth module) but remains **unapproved**; no additional migration or application code is authorized.

### Identity resolution recommendation

Use a normalized global `external_identities` table and a narrowly scoped `SECURITY DEFINER` lookup function called only through a separate `opspilot_auth` DB role/pool used by the auth module. Ordinary SQL through `opspilot_app` cannot execute auth functions or directly select identity/session tables. The function accepts the exact issuer and subject from a successfully validated OIDC response and returns one local account UUID only for one active mapping; unknown, conflicting, or disabled identity returns no row. It returns no email, profile, membership, organization list, or provider claims.

The function is a query boundary, not proof of authentication: FastAPI must validate OIDC first. Returning an account UUID for a match and no row otherwise is a **pairwise existence oracle**, even though it does not enumerate records in bulk. Auth-function credentials are separate from the ordinary app SQLAlchemy pool. Compromise of the auth credential permits guessed-pair probing and session operations; treat auth-module compromise as account takeover. Rate limits and monitoring reduce probing but do not remove the oracle. Full process compromise reaches both pools and is a full compromise. MD must explicitly accept this residual before implementation, or require a separately credentialed resolver process.

Candidate function contract (pseudocode; names are proposed):

```sql
CREATE ROLE opspilot_identity_resolver_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE opspilot_session_fn_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE opspilot_audit_fn_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE opspilot_org_discovery_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE opspilot_auth NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE opspilot_auth_login LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT opspilot_auth TO opspilot_auth_login;
-- Login has no membership in app, resolver-owner, migrator or table-owner roles.
REVOKE ALL ON SCHEMA auth FROM PUBLIC;
REVOKE CREATE ON SCHEMA auth FROM opspilot_app, opspilot_auth, opspilot_auth_login;
REVOKE ALL ON SCHEMA auth FROM PUBLIC;
REVOKE CREATE ON SCHEMA auth FROM PUBLIC, opspilot_app, opspilot_auth, opspilot_auth_login;
GRANT USAGE ON SCHEMA auth TO opspilot_auth_login, opspilot_identity_resolver_owner;
ALTER DEFAULT PRIVILEGES FOR ROLE opspilot_migrator IN SCHEMA auth REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA auth FROM PUBLIC, opspilot_app, opspilot_auth_login;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA auth FROM PUBLIC, opspilot_app, opspilot_auth_login;
ALTER DEFAULT PRIVILEGES FOR ROLE opspilot_migrator IN SCHEMA auth REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE opspilot_migrator IN SCHEMA auth REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
GRANT USAGE ON SCHEMA auth TO opspilot_auth;
ALTER TABLE auth.external_identities ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth.external_identities FORCE ROW LEVEL SECURITY;
ALTER TABLE auth.accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth.accounts FORCE ROW LEVEL SECURITY;
-- Resolver owner does not own tables and cannot be assumed by runtime roles.
-- Grant this role SELECT only on external identity key/account_id and account status.
-- FORCE RLS on external_identities; policy applies only to this function owner.
CREATE POLICY external_identity_resolver_read ON external_identities
  FOR SELECT TO opspilot_identity_resolver_owner USING (true);
CREATE POLICY account_resolver_read ON accounts
  FOR SELECT TO opspilot_identity_resolver_owner USING (true);
-- Only the resolver function owner receives these narrow table grants/policies.
GRANT SELECT (issuer, subject, account_id) ON external_identities TO opspilot_identity_resolver_owner;
GRANT SELECT (id, status) ON accounts TO opspilot_identity_resolver_owner;
GRANT USAGE ON SCHEMA auth TO opspilot_identity_resolver_owner;

CREATE FUNCTION auth.resolve_verified_identity(p_issuer text, p_subject text)
RETURNS TABLE(account_id uuid, account_status text)
LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, auth
AS $$
  SELECT a.id, a.status
  FROM auth.external_identities e
  JOIN auth.accounts a ON a.id = e.account_id
  WHERE e.issuer = p_issuer AND e.subject = p_subject
    AND octet_length(p_issuer) BETWEEN 1 AND 2048
    AND octet_length(p_subject) BETWEEN 1 AND 1024
  GROUP BY a.id, a.status
  HAVING count(*) = 1 AND a.status = 'active'
$$;
ALTER FUNCTION auth.resolve_verified_identity(text, text) OWNER TO opspilot_identity_resolver_owner;
REVOKE ALL ON FUNCTION auth.resolve_verified_identity(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.resolve_verified_identity(text, text) TO opspilot_auth;
```

Before implementation, DB review must confirm owner, fixed `search_path`, schema qualification, input bounds, non-null exact issuer/subject, validated unique constraint, forced RLS, no dynamic SQL, schema CREATE denied to PUBLIC/runtime, and default function privileges revoked. Function owner has no writes, is not table owner and cannot be assumed. EXECUTE is granted only to `opspilot_auth`, never `opspilot_app`. Unique constraints are validated before function EXECUTE; function returns one row only for count exactly one and active state, so conflicts fail closed. SECURITY DEFINER does not authenticate input or protect a compromised auth pool.

#### Identity and account lifecycle

- Stable key is exact `(issuer, subject)` as validated under the configured provider's issuer and audience. Normalize issuer only according to its configured exact canonical URI; do not case-fold or rewrite `sub`.
- `accounts(id, status, created_at, disabled_at, ...)`; proposed states `pending`, `active`, `disabled`. Disabled accounts cannot create or use sessions. Physical deletion is prohibited while referenced; retain/de-identify according to approved retention policy.
- `external_identities(id, account_id, issuer, subject, created_at, linked_by, ...)`, unique `(issuer, subject)`, FK to account. One account may have multiple identities only through explicit verified linking.
- Automatic registration/provisioning is off by default. Unknown OIDC identity returns generic sign-in-not-provisioned and creates no account, session, membership, or audit payload containing provider claims. Provisioning is invitation/bootstrap only after an approved ceremony.
- Never link on email equality, even if verified. Link requires a session authenticated as the existing account plus a fresh proof of the new identity; unlink requires reauthentication and cannot remove the last login identity without replacement. Operator-assisted recovery requires independent identity proof, dual-control or accountable approval, reason/ticket, and audit. Provider account deletion/recycling is treated as a new identity unless the provider guarantees non-reassignment contractually; old mapping stays disabled until reviewed.
- Membership states: `invited`, `active`, `suspended`, `removed`; only active grants access. Organization states `active`, `suspended`; only active permits use. Membership removal/suspension and role change take effect on the next authorization evaluation; no cached authorization in R0.2. In-flight transactions may complete under the authorization snapshot established at their start.
- Membership discovery after resolving active local account reads only that account's membership rows and minimum organization metadata. Organization selection is a request selector validated against those rows each request; the selection itself is never a grant.

Selected non-production membership permission matrix (deny unknown roles):

| Permission | Owner | Admin | Member | Viewer |
|---|:---:|:---:|:---:|:---:|
| `organisation.read` / `operations.read` | ✓ | ✓ | ✓ | ✓ |
| `operations.write` | ✓ | ✓ | ✓ | — |
| `members.read` / `audit.read` | ✓ | ✓ | — | — |
| `members.invite` | ✓ | ✓ (member/viewer only) | — | — |
| `members.manage` (suspend/remove member/viewer; assign member/viewer) | ✓ | ✓ | — | — |
| `organisation.manage` | ✓ | — | — | — |
| `owner.transfer` / assign owner | ✓ (cannot remove last owner) | — | — | — |
| Platform-wide capability | — | — | — | — |

This is a bounded initial proposal; routes must declare named permissions and all unlisted actions deny. Organization admins cannot grant admin/owner or platform capabilities, alter their own role, or access another organization. Owner changes require an explicit transfer to an active member and an atomic audit event; at least one active owner must remain. The matrix does not grant cross-tenant/MSP access. Domain-operation permissions may be reduced if no R0.2 domain write routes ship.

### Exact PostgreSQL security model (proposed)

Roles:

| Role | Login | Bypass RLS | Purpose / grants |
|---|---:|---:|---|
| `opspilot_migrator` | Yes, controlled operator only | No | Owns schema/objects and applies reviewed migrations; credential separate from app; never used by API. |
| `opspilot_app` | Yes, ordinary API pool | No | `USAGE` on tenant schema; required tenant DML only; no auth schema usage, auth function EXECUTE, identity/session access, DDL, role membership, or audit UPDATE/DELETE. |
| `opspilot_auth` / `opspilot_auth_login` | Group role no; login role yes | No | Login inherits only auth-function EXECUTE and schema USAGE; no direct auth table access, tenant tables, DDL, or membership in app/resolver/migrator/table-owner roles. Credentials and pool are separate from `opspilot_app`. |
| `opspilot_identity_resolver_owner` | No | No | Owns only resolver function; narrow column SELECT on global identity/account tables and resolver-only SELECT policies; no writes, no role membership. |
| `opspilot_audit_reader` | Controlled | No | Optional controlled read-only audit access, with separately reviewed policy/view and operational procedures; never used by API. |

The migrator owns objects, but forced RLS still applies to it unless it deliberately assumes privileged ownership semantics. Migration SQL runs under a controlled maintenance connection; the app credential is never the migrator. No broad app `BYPASSRLS` role is allowed. Auth schema is owned by the migrator; `CREATE` is revoked from PUBLIC and all runtime roles; default privileges revoke PUBLIC function execution. Table and sequence grants are explicit after revoking inherited/public defaults.

Proposed privilege truth table after migration (revoke existing broad grants and default PUBLIC ACLs first):

| Object | `opspilot_app` | `opspilot_auth_login` | Function owner(s) | Operator roles |
|---|---|---|---|---|
| `auth.accounts`, `auth.external_identities` | No schema/table access | EXECUTE resolver/session functions only | Resolver owner: narrow SELECT columns under FORCE RLS | Migrator owns; audit reader none |
| `auth.web_sessions` | No access | EXECUTE exact-hash session functions only | Session owner: required SELECT/INSERT/UPDATE under FORCE RLS | Migrator owns; audit reader none |
| `public.organisations` | Allowlisted SELECT; required INSERT/UPDATE; RLS | No access | Discovery owner: narrow SELECT under FORCE RLS | Migrator owns |
| `public.organisation_members` | Allowlisted SELECT and required DML; command-specific RLS | No access | Discovery owner: narrow SELECT under FORCE RLS | Migrator owns |
| `public.audit_events` | SELECT, INSERT only; tenant RLS | No access | None | Migrator owns; separate controlled read path |
| `security.global_audit_events` | No access | EXECUTE audit functions, no direct table access | Audit owner: INSERT only | Migrator owns; separate controlled read path |
| Schemas/functions | USAGE on public/tenant_api; EXECUTE discovery function | USAGE auth; EXECUTE auth functions | USAGE on owned function schemas | Migrator CREATE/ALTER only; no runtime CREATE |

Existing migration grants CRUD on organizations/memberships and must be explicitly revoked/reissued. Membership SELECT is column-limited to IDs, email/display name needed for authorized member views, role/status and timestamps; the self path can expose only that user's own rows across organizations. Organization discovery without tenant context is through fixed-column `tenant_api` function. Policy presence alone does not grant SQL privileges; validate both effective grants and policy predicates.

Tables and index/constraint direction:

```sql
auth.accounts(id uuid primary key, status text check (...), created_at timestamptz, disabled_at timestamptz);
auth.external_identities(id uuid primary key, account_id uuid not null references auth.accounts,
  issuer text not null, subject text not null, created_at timestamptz not null,
  unique (issuer, subject));
public.organisations(id uuid primary key, ...);
public.organisation_members(id uuid primary key, organisation_id uuid not null references organisations,
  account_id uuid not null references auth.accounts, role text not null, status text not null,
  unique (organisation_id, account_id), unique (organisation_id, id));
auth.web_sessions(session_hash bytea primary key, account_id uuid not null references auth.accounts,
  created_at timestamptz, last_seen_at timestamptz, idle_expires_at timestamptz,
  absolute_expires_at timestamptz, revoked_at timestamptz, rotated_to bytea null);
security.global_audit_events(..., organisation_id uuid null, actor_account_id uuid null, ...);
public.audit_events(..., organisation_id uuid not null, actor_member_id uuid null, ...);
```

Add indexes for `organisation_members(account_id, status, organisation_id)` to discover and validate current memberships; unique `(organisation_id, account_id)`; `external_identities(issuer, subject)` unique; session hash unique plus expiry/revocation cleanup index; tenant audit `(organisation_id, occurred_at DESC, id DESC)`; global audit `(occurred_at DESC, id DESC)` and suitable actor/action indexes only as query patterns require. Use composite tenant FKs for tenant-owned references.

RLS policy composition is explicit. PostgreSQL combines permissive policies with OR and restrictive policies with AND; a second permissive self-membership policy alone broadens visibility. Replace the current all-command membership policy with command-specific policies. Membership `SELECT` has exactly one permissive policy containing both allowed paths; `INSERT`, `UPDATE`, and `DELETE` each have tenant-only policies. There is no extra permissive self-membership policy and no user-context path in write policies. Proposed membership SELECT rule is:

```sql
USING (
  organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
  OR account_id = nullif(current_setting('app.user_id', true), '')::uuid
)
```

This deliberate self-row visibility is limited to membership rows for that account across its own organizations; column list is limited to membership ID, organization ID, account ID, role, status and timestamps needed for self-service context. `INSERT`, `UPDATE`, and `DELETE` use tenant-only `USING`/`WITH CHECK`, separate grants and policies, and no user-context alternative. Organization metadata is exposed only through `tenant_api.discover_my_organisations()` SECURITY DEFINER function taking no caller ID, reading `app.user_id` transaction-locally and returning fixed columns (organization ID, name, slug, status, membership role/status) for active user memberships. Its dedicated non-login owner has SELECT on only required columns and explicit RLS SELECT policies on organization/membership tables; opspilot_app gets USAGE on tenant_api and EXECUTE on this function only, with no direct organization listing without tenant context. Owner, schema ACL, fixed search path, and effective RLS must be reviewed like the identity resolver. The function cannot make `app.user_id` unforgeable; malicious SQL can set it, as documented. The final SQL must catalog every policy, role, command, grant and combined effect; this pseudocode is not executed.

All tenant-owned tables use `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY`. Each policy uses safe missing-value handling; absent/empty context matches no rows. Invalid UUID context must fail the statement and transaction (fail closed); HTTP never accepts GUC values. Tenant write checks require `organisation_id = app.tenant_id`. Revoke existing broad grants, then grant `opspilot_app` `SELECT` on allowlisted organization/member columns, `INSERT/UPDATE` on organizations only if organization administration is approved, and `INSERT/UPDATE/DELETE` on memberships only for named member-management operations; RLS governs each command. Tenant audit receives `SELECT, INSERT`, not `UPDATE/DELETE`. Global auth/session tables are in a separate restricted schema; session lookup is by hash and account binding, not organization selector. Global audit is inaccessible directly; writes go through allowlisted auth functions; a controlled reader uses a separate audited path.

Tenant discovery contract pseudocode:

```sql
CREATE ROLE opspilot_org_discovery_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE SCHEMA tenant_api AUTHORIZATION opspilot_migrator;
REVOKE ALL ON SCHEMA tenant_api FROM PUBLIC;
REVOKE CREATE ON SCHEMA tenant_api FROM opspilot_app;
GRANT USAGE ON SCHEMA tenant_api TO opspilot_app, opspilot_org_discovery_owner;
ALTER TABLE public.organisations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organisations FORCE ROW LEVEL SECURITY;
ALTER TABLE public.organisation_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organisation_members FORCE ROW LEVEL SECURITY;
-- Replace existing all-command policies with one SELECT predicate per table.
DROP POLICY organisations_tenant_isolation ON public.organisations;
DROP POLICY organisation_members_tenant_isolation ON public.organisation_members;
CREATE POLICY organisations_select ON public.organisations FOR SELECT
  USING (id = nullif(current_setting('app.tenant_id', true), '')::uuid
    OR id IN (SELECT m.organisation_id FROM public.organisation_members m
      WHERE m.account_id = nullif(current_setting('app.user_id', true), '')::uuid));
CREATE POLICY members_select ON public.organisation_members FOR SELECT
  USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid
    OR account_id = nullif(current_setting('app.user_id', true), '')::uuid);
CREATE POLICY members_insert ON public.organisation_members FOR INSERT
  WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY members_update ON public.organisation_members FOR UPDATE
  USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
CREATE POLICY members_delete ON public.organisation_members FOR DELETE
  USING (organisation_id = nullif(current_setting('app.tenant_id', true), '')::uuid);
GRANT SELECT (id, slug, name, status) ON public.organisations TO opspilot_app;
GRANT SELECT (id, slug, name, status) ON public.organisations TO opspilot_org_discovery_owner;
GRANT SELECT (id, organisation_id, account_id, email, display_name, role, status, created_at, updated_at)
  ON public.organisation_members TO opspilot_app;
GRANT SELECT (id, organisation_id, account_id, role, status) ON public.organisation_members TO opspilot_org_discovery_owner;

CREATE FUNCTION tenant_api.discover_my_organisations()
RETURNS TABLE(organisation_id uuid, slug text, name text, status text, role text, membership_status text)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public
AS $$
  SELECT o.id, o.slug, o.name, o.status, m.role, m.status
  FROM public.organisation_members m JOIN public.organisations o ON o.id = m.organisation_id
  WHERE m.account_id = nullif(current_setting('app.user_id', true), '')::uuid
    AND m.status = 'active' AND o.status = 'active'
$$;
ALTER FUNCTION tenant_api.discover_my_organisations() OWNER TO opspilot_org_discovery_owner;
REVOKE ALL ON FUNCTION tenant_api.discover_my_organisations() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tenant_api.discover_my_organisations() TO opspilot_app;
```

The migration must first inventory and remove/recreate **all** policies on each covered relation; PostgreSQL permissive policies combine with OR, so adding a restrictive-looking permissive policy cannot narrow an existing one. Proposed final catalog: `organisation_members SELECT` has exactly one permissive policy with `(tenant-context predicate OR self-account predicate)`; each write command has only its tenant predicate plus applicable restrictive guards; `organisations SELECT` has one tenant-or-own-membership predicate; all tenant-owned relations have exactly one intended tenant predicate per command. No other permissive policies remain. The discovery owner gets required SELECT columns and is subject to FORCE RLS; it is not table owner, has no writes, no login, no bypass and cannot be assumed. The function returns fixed columns and no members list. `opspilot_app` receives no auth schema privileges and only tenant_api USAGE/EXECUTE. This path still trusts transaction-local `app.user_id`; arbitrary SQL can forge it.

**ACL baseline:** only the migrator may CREATE/ALTER schemas and objects; revoke schema CREATE from PUBLIC, app, auth login, and function owners in `auth`, `tenant_api`, `public`, and any security schema. Runtime roles receive schema USAGE only where needed. Every function owner is NOLOGIN/NOSUPERUSER/NOBYPASSRLS, is not a member of runtime/migrator/table-owner roles, and is not assumable by runtime roles. Migrator default privileges revoke PUBLIC function EXECUTE and PUBLIC table/sequence privileges in every protected schema; explicit grants are then issued by object and column. Catalog acceptance inspects `pg_namespace`, `pg_roles`, `pg_auth_members`, `pg_default_acl`, `information_schema.role_table_grants`, `pg_proc.proacl`, and `pg_policies` for the effective final state. No application role has `SET ROLE` into an owner or migrator role.

`opspilot_app` has no auth schema usage or session-function execution. The separate `opspilot_auth` role receives EXECUTE on `resolve_session(hash)`, `revoke_session(hash)`, `rotate_session(old_hash,new_hash,expiry)`, and `create_session_for_verified_identity(issuer,subject,hash,expiry)`, but no direct table privileges. Function owners are dedicated `NOLOGIN`, `NOBYPASSRLS` roles, not table owners; RLS and narrow column grants permit only required operations. Results expose account UUID, expiry and status only. Session creation first resolves one active unique identity, then inserts for that account; it accepts no account UUID. Rotation revokes the exact old hash and binds the new hash to the same account atomically. Revocation is exact-hash and idempotent. Revoke-all is controlled, audited operator recovery, not a public account-ID API. Compromise of auth credential can invoke these functions; full process compromise is full compromise. Ordinary request SQL must not share the auth pool.

Session function contracts: `resolve_session(hash)` returns a row only if exact hash matches, is not revoked, remains within both expiry bounds and account is active; `revoke_session(hash)` is exact-hash idempotent; `create_session_for_verified_identity(issuer,subject,hash,expiry)` requires exactly one active mapping; `rotate_session(old_hash,new_hash,expiry)` atomically revokes old and binds new to same account. Validate hash length/format and expiry bounds; reject duplicate hashes. Functions use fixed search path, no dynamic SQL, explicit owners/grants and PUBLIC execute revoked. Only auth module uses the isolated credential. Store only a keyed digest of browser secret; HMAC key is in server secret management, never PostgreSQL or logs. Session hash key rotation uses key ID alongside digest; old keys remain verification-only for the maximum absolute session lifetime, then are retired. A key compromise triggers revoke-all plus key rotation.

**GUC trust limit:** `set_config('app.user_id', ..., true)` and `set_config('app.tenant_id', ..., true)` are transaction-local, not unforgeable. A malicious SQL statement under `opspilot_app` can set either to arbitrary values and satisfy these policies. RLS mitigates accidental omitted filters and constrains ordinary queries; it does not defend against SQL injection, arbitrary SQL, compromised app process/credential, or a malicious function caller. Parameterized queries, API authorization, least privilege, reviews and monitoring remain primary controls.

### Backend/API contract and unit of work

All browser traffic uses HTTPS same-origin `https://<public-app-host>/api/v1/*`; deployment routes these paths to a Next.js server proxy and keeps FastAPI's service origin private. Next's proxy forwards method, path/query, body, `Cookie`, content negotiation and correlation ID only; strips hop-by-hop and untrusted identity headers; forwards response status and allowlisted headers including each `Set-Cookie`; it does not follow auth redirects silently or invent identity. If Next cannot preserve multiple `Set-Cookie` values, use a deployment reverse-proxy rewrite instead. No cross-origin credentialed browser API is supported in R0.2. CORS denies unconfigured origins; exact public origin is configured server-side. Trust forwarded headers only from named ingress addresses.

Proposed endpoints:

| Method/path | Auth/CSRF | Behavior |
|---|---|---|
| `GET /api/v1/auth/oidc/start` | Anonymous; no caller issuer | Create one-time state/nonce/PKCE transaction with short expiry; redirect to configured issuer and exact callback. `return_to` accepts only fixed local path allowlist. |
| `GET /api/v1/auth/oidc/callback` | Anonymous protocol callback | Invalid/missing/replayed protocol proof returns HTTP 400 `AUTH_CALLBACK_INVALID` with fixed generic JSON; unknown, duplicate, conflicting or disabled local identity returns HTTP 403 `AUTH_NOT_PROVISIONED` with the same body for all ineligible cases. No session cookie or session row on either failure. Valid callback sets cookie then HTTP 303 to configured fixed local path. |
| `GET /api/v1/auth/session` | Session cookie; read-only | HTTP 200 with minimal account/session state and CSRF token; invalid/expired/revoked cookie returns 401 `AUTH_REQUIRED`; no organization authority. |
| `POST /api/v1/auth/logout` | Session + CSRF + exact Origin | Revoke current session and append global event atomically, clear cookie with same attributes, HTTP 204; repeat valid logout returns 204. Works locally when IdP unavailable. |
| `POST /api/v1/auth/renew` | Session + CSRF + recent auth policy | Rotate opaque session if eligible; old hash revoked atomically; return HTTP 200 and replacement cookie. Ineligible/revoked session returns 401 `AUTH_REQUIRED`; no refresh token to browser. |
| `GET /api/v1/me/organisations` | Session | HTTP 200 list of only current user's active eligible organization IDs and minimal metadata; no memberships returns empty list. |
| `POST /api/v1/me/active-organisation` | Session + CSRF; selector body | Validate membership and organization, record selection event, HTTP 204. Invalid/inactive/non-member selector returns HTTP 403 `ACCESS_DENIED` with identical body and no selection change. Selection persists only as preference, never as authorization. |
| Protected resource routes | Session; permission dependency | Revalidate account, membership and permission on each request; deny by default. |

Stable error body is `{"error":{"code":"ACCESS_DENIED","request_id":"<opaque-correlation-id>"}}`; no exception text, tenant existence, account state, claims or SQL details. Frozen status mapping: invalid/replayed OIDC protocol `400 AUTH_CALLBACK_INVALID`; unknown/duplicate/disabled identity `403 AUTH_NOT_PROVISIONED` with identical body; missing/expired/disabled session `401 AUTH_REQUIRED`; membership/organization/permission denial `403 ACCESS_DENIED`; CSRF rejection `403 CSRF_REJECTED`; auth DB outage `503 AUTH_UNAVAILABLE`; required audit write outage `503 AUDIT_UNAVAILABLE`. Callback success sets the cookie then `303` to fixed local path; logout `204`; organization preference update `204`. `GET /auth/session` is read-only. No state-changing GET.

FastAPI dependency order: resolve opaque cookie through isolated auth pool in its own short transaction; close it before protected request unit-of-work; then begin exactly one app DB transaction, set transaction-local `app.user_id` from auth-session-bound account, load requested membership and organization through approved discovery rules, require active states, resolve centralized named permission, and only then set `app.tenant_id` from validated DB membership row. Execute tenant reads/writes and required tenant audit insert; commit once on success. On exception/denial rollback before releasing connection; no GUC-bearing session is reused. Any denial audit is sent through isolated auth/audit path, not a second transaction on the tenant connection. No external OIDC network call occurs inside a DB transaction. Callback validates provider response first, then uses auth pool to resolve identity, insert session and global success audit atomically; no tenant GUC.

CSRF: generate an independent 256-bit CSPRNG synchronizer token, store only its keyed hash bound to session hash, expose plaintext through `GET /auth/session`, and keep in UI memory. Compare constant-time; rotate/invalidate on session rotation/revocation. Require token on POST/PUT/PATCH/DELETE and every unsafe method. Require exactly one `Origin` parsed as scheme/host/effective port exactly matching configured origin; reject malformed, duplicate or `null`. If Origin absent, require exactly one syntactically valid same-origin Referer; reject if both absent. No suffix matching. `SameSite=Lax` is additional defense. State-changing GET prohibited. Direct API clients need opaque cookie and CSRF token; no alternate bearer flow in R0.2.

### Session, frontend, and secrets

Session ID is at least 256 bits from a CSPRNG; DB stores only a SHA-256 digest, never the raw ID. Selected non-production idle expiry is 30 minutes and absolute expiry is 12 hours. Multiple concurrent sessions per account are allowed independently; no global cap in R0.2. Login creates a fresh ID; renewal rotates and revokes the previous ID. Membership/role/account status is revalidated on every request. Logout revokes the current session; an operator recovery procedure can revoke all sessions. Cookie: `__Host-opspilot_session`, `Secure; HttpOnly; SameSite=Lax; Path=/`, no Domain. Local development may use an explicit loopback-only override. Store no provider tokens unless required for a separately reviewed protocol feature. Redact authorization headers, query codes/state, cookies, session hashes, token claims, password/reset values and secrets from logs/errors/traces.

FastAPI owns protocol callback, session and authorization. Next.js owns presentation, same-origin pass-through and UX redirects only; route gating is not security. Passwords are not stored by OpsPilot in the recommended federated design. Provider handles password reset, credential recovery, MFA and recovery proof; OpsPilot separately controls account disablement, identity linking and membership recovery. Do not expose login errors that disclose whether a local account exists.

### Audit architecture

Two append-only streams are proposed because existing `audit_events` requires a tenant and tenant membership actor, while authentication failures can occur before either exists:

- **Global security events**: account/session/authentication/identity-link events with nullable `actor_account_id`, nullable `organisation_id` only when independently validated, fixed event type/outcome/reason code, request correlation UUID, timestamp from DB, target opaque ID, bounded allowlisted JSON fields. Examples: login success/failure, logout/revocation, account disablement, identity linking, bootstrap/admin action, suspicious denial before tenant resolution.
- **Tenant audit events**: organization selection after validated membership; invitation/activation/suspension/removal; role/permission changes; tenant-scoped access denials and sensitive admin operations. Actor references local account plus tenant membership; tenant FK and RLS constrain reads.

Details schema is allowlisted per event, size-limited (proposed maximum 4 KiB), rejects arbitrary claims or caller-provided JSON, and contains no secrets, raw tokens/cookies/session IDs, email unless a documented need is approved, or complete request bodies. Actor is derived from principal, target from authorized operation, tenant from validated membership; never from caller assertions. Runtime can insert but cannot update/delete either stream. Audit reader is separately controlled, least privilege, access itself audited. Tamper resistance against database owners/administrators requires protected export to separately controlled append-only storage, retention schedule, integrity monitoring and backup; these operations and retention period require security/legal approval. Auth failure logging must avoid storing submitted identity subject when unnecessary and should use reason codes.

Critical role grant, account disablement, membership/role mutation, and session revocation commit atomically with their required audit event; failure to insert audit rolls back the security-sensitive state change. Identity linking/recovery is excluded from end-user R0.2 flows. Successful login/session issuance also requires durable global audit insert in the same auth transaction; audit outage returns HTTP 503 `AUDIT_UNAVAILABLE` and creates no session. Failed login remains denied; if its event cannot be stored, increment a bounded/rate-limited metric and alert without retaining subject/token, and return the same generic denial. Rate-limit callbacks by source and issuer to prevent audit/storage exhaustion. No secret is emitted in alerts.

Operational recovery: provider handles password reset/MFA proof. OpsPilot account disablement, identity relinking, membership restoration and revoke-all require a documented operator runbook with requester proof, two-person approval for identity/owner changes, incident/ticket ID, independent verification, atomic security event, and post-action session revocation. Self-service identity linking/unlinking and membership recovery are out of R0.2. Provider loss is handled by operator-assisted identity rebind only after verifying both old account ownership and new identity; no email-only recovery.

### Migration and legacy compatibility

Use a forward-only, staged expand/backfill/validate/enforce migration; never rewrite migrations 0001/0002 and never drop identity data automatically:

1. Verify migration ledger at startup/operator run; acquire advisory lock; refuse if migration already recorded or schema drift is detected. Run as controlled migrator, not app role.
2. Add auth schema, accounts, external identities, sessions, security audit, nullable `account_id` on memberships, new indexes/constraints as `NOT VALID` where supported; retain old columns/constraints. Add new policies/grants without enabling new auth features.
3. Inventory every legacy membership row by synthetic source only: role/status distribution, duplicate subject across tenants, blank/unknown values, account ambiguity, and orphan org references. Existing subject is not trusted as `(issuer, subject)` and email is never a linking key. Do not auto-map any legacy row. The default is `account_id NULL`, status quarantined/blocked for auth use; generate reconciliation report with counts and row IDs, no secrets. Map only through verified identity proof plus accountable administrator approval, recording evidence/timestamp/actor.
4. Dry-run on empty database and synthetic representative legacy database. Assert source row count equals mapped + quarantined + explicitly excluded; no unexplained row; unique `(issuer, subject)` and `(organisation_id, account_id)`; no orphan; no role elevation; no account/session secret stored plaintext.
5. Deploy compatible code only after approved identity/role decisions; dual-read old fields only during bounded reconciliation window. Switch auth to normalized account/membership model; verify API, policies, and audit. Then validate constraints and enforce non-null only for rows explicitly accepted into authenticated membership; quarantined records remain inaccessible.
6. Feature-enable sign-in only after independent gates. Preserve old columns through one release/reconciliation window; later removal needs separate reviewed migration and backup evidence.

Rollback: disable auth feature and keep all protected routes denied; prefer forward corrective migration. Before enforcing, restore from verified backup only under approved recovery procedure. Never downgrade by deleting identity/session/membership mappings or reverting to caller-selectable tenant context. Test rollback on disposable synthetic data and distinguish backup restoration from schema downgrade.

### Provider recommendation (non-binding)

Recommend **ZITADEL Cloud as the first provider for commercial/technical due diligence**, using generic OIDC and local OpsPilot accounts/authorization. Current public pricing lists Free at 100 DAU and Pro starting at $100/month with 25,000 DAU included; B2B organizations, MFA/passkeys and OIDC are product capabilities. Vendor docs describe managed operations and selectable cloud data location, but the listed regions and cross-border/subprocessor terms must be checked against UTS requirements. Public DPA allows subprocessor processing and cross-border transfers subject to terms; regional residency must not be assumed from a region selector alone. ZITADEL supports self-hosting under enterprise arrangements, which improves placement control but transfers operations to UTS. [Pricing](https://zitadel.com/pricing/detail), [organization model](https://zitadel.com/docs/guides/manage/console/organizations-overview), [cloud service description](https://zitadel.com/docs/legal/service-description/cloud-service-description), [DPA](https://zitadel.com/docs/legal/data-processing-agreement).

Alternatives, indicative published terms reviewed 2026-11-24 (USD; recheck before procurement):

| Provider | Public price signal / B2B & OIDC | Strengths | Main trade-off for UTS |
|---|---|---|---|
| ZITADEL Cloud | Free 100 DAU; Pro starts $100/mo, 25k DAU included; organization-oriented, OIDC, MFA; SSO/SCIM feature/plan details require validation | Strong B2B organization model; managed cloud and self-hosted option; published DAU model | Higher floor than early-stage free options; evaluate exact SSO/SCIM, SLA, regional availability, subprocessors and exit/export. |
| Auth0 | Free up to 25k MAU, 5 organizations and one enterprise connection; Essentials page shows $35/mo up to 500 MAU; B2B/SSO/MFA packaging varies by plan | Mature managed OIDC, B2B features, extensive integration ecosystem | Product/plan complexity and costs as enterprise features/usage scale; check region and export. [Pricing](https://auth0.com/pricing). |
| Clerk | Free tier includes 100 retained orgs with up to 20 members/org; Pro $25/mo monthly (or $20 annual) and one enterprise SSO connection; enhanced B2B $100/mo ($85 annual) for unlimited members/custom roles | Strong Next.js integration, B2B org UX, MFA and SSO | Product gravity toward Clerk's frontend/session model conflicts with FastAPI-owned callback/session boundary; small-org caps and MRU billing; avoid coupling local RBAC to Clerk. [Pricing](https://clerk.com/pricing). |
| Amazon Cognito | Lite/Essentials free up to 10k direct/social MAU; SAML/OIDC-federated free tier only 50 MAU then $0.015/federated MAU; Plus/security add-ons vary | AWS region placement and service integration; OIDC/SAML, MFA | Feature tiers and AWS operational coupling; B2B organization lifecycle/RBAC remains app-owned. [Pricing](https://aws.amazon.com/cognito/pricing/). |
| WorkOS AuthKit | AuthKit free up to 1M MAU; enterprise SSO and Directory Sync $125/connection/mo for first 15; RBAC and audit products | Clear enterprise SSO/SCIM per-connection model, org support | Often economical until many customer IdP connections; multiple products/connection costs; review AuthKit session ownership versus FastAPI-owned design. [Pricing](https://workos.com/pricing). |
| Keycloak self-hosted | Software license $0; infrastructure and operating costs not included | OIDC/SAML, control of data location and configuration | UTS owns upgrades, HA, patching, abuse protection, backups, monitoring, email/SMS and incident response; not preferred without an IAM operations owner. [Production guide](https://www.keycloak.org/server/configuration-production). |

ZITADEL is only the due-diligence lead, not a selected provider. MD approval is required for provider, hosting/data region, DPA/subprocessor terms, forecast usage/cost, support/SLA, and exit plan. Keep OIDC adapter and local OpsPilot authorization portable; export identity mapping, account/member links and audit records; document issuer migration/relink ceremony.

### Closure decisions and remaining MD gates

Technical proposal now selects: local issuer-qualified identity mapping; restricted resolver function; local memberships/RBAC as authority; transaction-local account then tenant context; opaque PostgreSQL sessions; same-origin web proxy; per-request membership/permission revalidation; split global/tenant audit; no implicit MSP capabilities. These are proposed decisions pending independent review.

The MD's 2026-11-26 delegation resolves the technical choices above for local/non-production implementation. Provider/legal/commercial terms, hosting region, budget, audit retention/export, and production threat disposition remain human decisions. Coding may proceed under the delegated scope, but protected-route activation and release acceptance require independent closure of the critical technical findings and executable evidence. Production login remains disabled until a provider is selected and configured.

## Independent review disposition (2026-11-24)

Security, Backend/API, Database, and QA reviewers each returned **Approve with changes**. This is approval of the planning direction only; it is not approval to implement. The following items are blocking design gates, not implementation details to be guessed by engineers.

### Blocking design gates

1. **Verified identity to local account resolution.** The proposal is the dedicated auth-pool resolver in the design sections above; it accepts the server-verified `(issuer, subject)` pair and defines schema, grants, RLS, and unknown/duplicate/disabled behavior. Its pairwise match/no-match response is an existence oracle; bulk table enumeration is not granted. MD must accept that residual or require process isolation. No broad `BYPASSRLS` runtime role is proposed. The existing membership table cannot provide this safely: its subject is organization-scoped and has no issuer.
2. **Policy composition and discovery.** Specify the effective `SELECT`, `INSERT`, `UPDATE`, and `DELETE` policies for memberships and organizations under PostgreSQL's permissive/restrictive composition. If a self-membership read is allowed before tenant selection, prove that it exposes only the resolved account's own membership rows and only required organization metadata. It must not grant self-service writes, reveal other members, or enumerate organizations. Test actual visibility under `opspilot_app`; do not infer safety from policy names.
3. **RBAC and bootstrap ceremony.** Approve a permission-by-operation matrix, first privileged-account creation procedure, and treatment of unknown legacy roles before any privileged path is enabled. Organization owner/admin must never imply platform-wide access.
4. **Session and CSRF contract.** Specify idle and absolute expiry, rotation, concurrent sessions, revocation latency after account/membership/role changes, and database-outage behavior. Define a CSRF token mechanism, unsafe methods, exact Origin/Referer validation, absent-header behavior, and callback state/replay/return-path rules.
5. **Public origin and proxy contract.** Define the browser-visible HTTPS origin, whether FastAPI is network-private, trusted proxy-header configuration, and the exact same-origin `/api/v1/*` forwarding behavior. The current Next.js readiness proxy is not a general API proxy. Specify forwarding for methods, body, cookies, status, selected headers and `Set-Cookie`; never accept identity from proxy headers. If cross-origin browser access is unsupported, reject it and define CORS accordingly. Direct API clients must still authenticate and authorize.
6. **Audit and lifecycle.** Specify an allowlisted, bounded event schema for global pre-organization events and tenant events, access/retention/export rules, and which high-risk actions fail closed when audit persistence fails. Define account states and linking/unlinking authority, proof, re-linking, disablement, and session invalidation behavior.
7. **Provider and data decisions.** Provider, budget, region/data terms, initial provisioning/invitation channel, and any MFA/enterprise SSO release gate remain MD decisions. Features dependent on those decisions stay excluded until recorded.

### Candidate database policy shape for review

The proposed policy shape and grants are specified above as a design target, not executed SQL. Before any protected route is enabled, migration acceptance must demonstrate the complete final policy catalog and grants from PostgreSQL, including every policy per table/command and effective OR/AND composition, plus the resolver/discovery function owners' forced-RLS behavior. Until that gate passes, protected routes remain disabled. No option is approved merely by appearing here.

Identity resolution occurs before `app.user_id` exists, so the self-membership policy does not solve login-time lookup. The mechanism is specified as a proposal; implementation remains gated on MD residual-risk acceptance and independent review of effective role grants, RLS behavior, and negative tests. It preserves the non-superuser/non-`BYPASSRLS` runtime posture and does not grant bulk table reads. Custom GUCs remain forgeable by arbitrary SQL under the tenant application credential.

### Required implementation evidence additions

- OIDC negative cases independently reject wrong issuer/audience, invalid signature or disallowed algorithm, expired/not-yet-valid token, nonce/state mismatch, state/code replay, PKCE mismatch, untrusted discovery/JWKS origin, unsafe callback/return path, and unknown signing key; key rotation succeeds only under the configured issuer. Every denial creates no session and leaks no credential material.
- Identity mapping tests cover issuer-qualified subject, changed/colliding email, unknown/duplicate/disabled mappings, and unproven link/unlink attempts.
- Paired-tenant API tests assert both response and unchanged foreign data for valid member reads/writes, forged organization selectors, no/suspended account or membership, inactive organization, lower-role admin attempts, and admin attempts at platform-wide access. Run through the same-origin proxy and direct FastAPI origin, using the non-bypass runtime role.
- Session tests cover idle/absolute expiry, rotation, concurrent sessions, logout revocation and cookie clearing, disabled account, membership/role change, IdP outage during local logout, and database outage fail-closed behavior. CSRF cases cover valid, absent, invalid, and cross-origin requests for every unsafe method.
- RLS tests cover policy catalog/composition, account-only membership discovery, organization metadata discovery, no enumeration without tenant context, context clearing after commit and rollback, and reuse of the same pooled connection. These tests do not claim arbitrary-SQL containment.
- Audit tests inspect persisted rows and captured logs for auth failure, denial, role change, and revocation; assert the absence of raw cookies/session IDs, provider tokens, authorization codes, full claims, and unnecessary personal data. Define and test failure behavior for each required audit write.
- Browser E2E uses a deterministic OIDC test provider/stub and verifies redirect/callback, safe return path, cookie attributes, protected route, proxy forwarding, direct API denial, logout, CSRF rejection, and API/session-store outage UI.
- Migration tests account for every synthetic legacy row, inventory duplicates/unknown roles/statuses/orphans, keep ambiguous identities unlinked/denied, and reconcile row counts and privilege grants on empty and representative legacy databases. Separate backup-restore evidence from schema rollback evidence; do not claim one from the other.
