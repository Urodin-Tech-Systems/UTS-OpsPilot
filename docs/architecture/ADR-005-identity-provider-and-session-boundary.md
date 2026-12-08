# ADR-005: OIDC identity and FastAPI-owned session boundary

- **Status:** Technical baseline selected for non-production implementation under AI Operations Director delegation (MD, 2026-11-26). Provider selection, purchase, production activation, and release acceptance are not approved by this ADR.
- **Date:** 2026-11-24
- **Decision owners:** Managing Director (provider, budget, residency and terms); CTO (technical recommendation)
- **Related:** [ADR-001: Modular monolith](ADR-001-modular-monolith.md), [ADR-002: Verified tenant context and RBAC](ADR-002-verified-tenant-context-and-rbac.md), [ADR-003: PostgreSQL and migrations](ADR-003-postgresql-and-migrations.md)
- **Design detail:** [Identity and access architecture](identity-access-architecture.md)

## Context

The repository is a Next.js/TypeScript frontend, FastAPI/Python API, and PostgreSQL modular monolith. The API currently exposes health routes only. `set_tenant_context(session, tenant_id)` accepts an arbitrary UUID and sets the transaction-local `app.tenant_id`; PostgreSQL policies trust this custom setting. The runtime role is non-superuser and has `NOBYPASSRLS`, but neither property authenticates the supplied tenant context. Existing `organisation_members.identity_subject` is not qualified by issuer and is stored on the membership row, so it is not a safe global identity key. The Managing Director has authorized Release 0.2 planning; implementation remains pending approval of this design.

ADR-002 already requires FastAPI to verify identity, resolve active membership, authorize server-side, and derive tenant context. This ADR refines the implementation boundary without replacing that invariant or ADR-001's modular monolith.

## Proposed decision

1. **Authentication protocol:** Use OIDC Authorization Code flow with PKCE `S256`, transaction-specific `state` and `nonce`, a browser-bound one-time transaction cookie, exact registered callback URIs, fixed/allowlisted issuer and audience, signature and time validation, safe JWKS rotation, and a maintained implementation library. Store only digests of the state and binding values; a callback must present both and is rejected without consuming the transaction when the binding is missing, mismatched, expired, or replayed. Do not use implicit flow or accept issuer/discovery URLs supplied by a requester.
2. **Authentication/session owner:** FastAPI owns the OIDC callback, identity validation, local account mapping, session creation/validation/revocation, principal construction, authorization, and audit events. Next.js or the deployment edge provides a same-origin `/api/v1/*` reverse proxy and optional UI route gates. UI gates are for navigation only. FastAPI must protect requests made through the proxy and direct requests to its API origin.
3. **Browser session:** Issue a cryptographically random opaque session identifier in a host-only `Secure`, `HttpOnly`, explicitly `SameSite` cookie (`__Host-` prefix where deployment permits; `Path=/`, no `Domain`). Store only a keyed hash of the identifier and bounded session metadata in PostgreSQL. Enforce idle and absolute expiry, rotation, account/session revocation, logout, and CSRF/origin protection server-side. Never expose provider tokens, API tokens, passwords, or session secrets to browser JavaScript or logs.
4. **Identity and domain authority:** Map a verified provider principal by stable `(issuer, subject)` to a local account. Do not use email as the immutable key and do not auto-link accounts by matching email. OpsPilot owns account enablement, organization memberships, local roles/permissions, and tenant selection. Provider organization, group, or role claims are not OpsPilot grants.
5. **Authorization:** Use a small initial app-owned role set and a centralized named permission map, enforced by FastAPI dependencies/services with deny-by-default behavior. Platform capabilities are separate from organization roles. Custom roles and a general policy engine are deferred until requirements justify them.
6. **Tenant lookup and RLS:** Resolve verified identity to a local account, then set transaction-local `app.user_id` only from that trusted account. A narrowly scoped RLS SELECT policy exposes that account's own membership rows for membership discovery/validation. Check active account, active membership, organization status, and operation permission before setting transaction-local `app.tenant_id` from the validated membership row. Perform tenant work in that same transaction; commit/rollback clears both settings. Do not use a broad `BYPASSRLS` role or set tenant context from a request selector. Custom GUCs remain forgeable by arbitrary SQL under the runtime credential, so RLS is defense in depth—not cryptographic identity or protection from SQL injection/application compromise. Parameterized SQL and the FastAPI trust boundary remain primary controls.
7. **Audit:** Record authentication outcomes, identity links, account/membership lifecycle, role changes, session revocations, authorization denials, and future privileged support actions. Use an allowlisted payload containing actor, action, target, outcome, time, request ID, and organization where appropriate. Exclude credentials, raw tokens/cookies, full claims, and unnecessary personal data. Runtime application permissions should be append-only for audit records.
8. **MSP:** Do not add a global MSP role, implicit parent-organization access, wildcard tenant context, or support impersonation in Release 0.2. Any later MSP access requires an explicit, scoped, time-bounded, revocable, purpose-bound grant with approval, visible active-support context, and audit trail, defined by a separate ADR.

## Identity-provider alternatives

| Option | Assessment | Proposed disposition |
|---|---|---|
| Managed OIDC provider (Auth0, Clerk, Amazon Cognito, ZITADEL are candidates) | Reduces UTS's password, recovery, MFA, abuse-control, key-rotation, and availability operations. OIDC keeps the protocol boundary portable. Costs depend on active-user definitions, organizations, SSO/MFA, support, region, and plan; provider outage and data-processing terms remain material risks. | **Preferred operating model**, vendor unselected. Obtain current workload-based pricing, regional/data terms, export/exit, support/SLA, and feature comparison for MD decision. |
| Self-hosted Keycloak | Strong standards and control fit, potential data-location control, and no per-user license charge. UTS becomes responsible for secure hosting, upgrades, database/backups, monitoring, HA, abuse controls, email, incident response, and on-call availability. | Keep as a future alternative if residency, customer-control, offline/on-premises, or total-cost requirements justify a named operations owner and support model. |
| Custom password and session implementation | Maximum control, but UTS would own password storage, reset/recovery, MFA, rate limiting, abuse response, session security, email, key rotation, and incident handling. | Reject for initial scope absent a specific requirement a managed OIDC provider cannot meet. |
| Browser SPA storing access/refresh tokens | Direct browser/API flow is standards-compatible but increases browser token exposure and makes refresh, CSRF, and CORS boundaries more complex for this first-party web application. | Not selected for the initial browser client. Reconsider only with a distinct native/API-client requirement and its threat model. |
| IdP-owned organizations and role claims as authorization source | Can assist login routing/federation but claims are provider-specific and may be stale or misconfigured relative to OpsPilot's membership lifecycle. | Reject as the authority for local membership, roles, permissions, and tenant context. |

Public price pages consulted on 2026-11-24 are indicative, not quotes; they and their feature definitions can change. The [architecture comparison](identity-access-architecture.md#vendor-and-implementation-options) records current price signals and source links. No free tier or vendor is selected by this ADR.

## Consequences and risks

- FastAPI remains the single authoritative security boundary; Next.js does not make authorization decisions.
- PostgreSQL-backed sessions avoid adding Redis without measured need but couple authentication availability to database availability and require cleanup/retention policy.
- Current membership schema needs an additive identity/account mapping and a carefully reviewed self-membership lookup policy. Existing `identity_subject` values must not be auto-linked by email or assumed to have trusted issuer provenance.
- Revalidating membership and role for every protected request costs database work but provides clear revocation behavior. Any future cache needs a documented invalidation and maximum-staleness policy.
- The two-stage `app.user_id` then `app.tenant_id` design can let RLS restrict accidental queries, but a caller able to execute arbitrary SQL with `opspilot_app` can set both values. It cannot defend against a compromised application credential or SQL injection. This residual limitation must remain explicit in product/security claims.
- Provider outages prevent new OIDC login; protected operations fail closed on session-store or identity-validation errors. Recovery, key compromise, provider outage, and emergency session revocation require an operational procedure before production.
- Provider selection requires MD review of operating region/residency, data-processing terms, expected active users and organizations, B2B/SSO/MFA timeline, support, budget, and exit path.

## Approval and implementation gates

The original ADR disposition above was written before the 2026-11-26 delegation and is retained as historical review context. Under the delegated authority, non-production technical implementation may proceed according to the phase disposition below. Provider registration/terms, production hosting, protected-route activation, and Release 0.2 acceptance remain unauthorized until their separate gates are met.

Before Release 0.2 acceptance, independent tests must cover OIDC validation and replay rejection, browser-bound transaction enforcement (missing, mismatched, expired and replayed bindings), and cross-browser callback injection; account linking; session cookie, CSRF, expiry, revocation, and logout; account/membership suspension; authorization allow/deny cases; forged organization selectors; cross-tenant reads and writes through direct API and same-origin proxy; missing membership; GUC transaction cleanup and pool reuse; runtime-role RLS; route protection inventory; and audit/log redaction.

## References

- [OpenID Connect Core 1.0](https://openid.net/specs/openid-connect-core-1_0.html)
- [RFC 9700: OAuth 2.0 Security Best Current Practice](https://www.rfc-editor.org/rfc/rfc9700.html)
- [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- [OWASP CSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
- [Keycloak production configuration](https://www.keycloak.org/server/configuration-production) and [high availability](https://www.keycloak.org/high-availability/introduction)
- [Auth0 pricing](https://auth0.com/pricing), [Clerk pricing](https://clerk.com/pricing), [Amazon Cognito pricing](https://aws.amazon.com/cognito/pricing/), and [ZITADEL pricing](https://zitadel.com/pricing), checked 2026-11-24; confirm current terms before any provider decision.

## Independent review disposition

Security, Backend/API, Database, and QA reviewers each returned **Approve with changes**. The direction in this ADR is retained, but it is not implementation-approved. In particular, the identity-to-account resolver before `app.user_id`, the effective membership/organization policy composition and grants, the first-admin ceremony, the permission matrix, the session/CSRF contract, the audit model for pre-organization events, and the public proxy/origin topology remain blocking design details. Do not implement this ADR by guessing those mechanisms.

The self-membership policy must not be added as a second permissive policy without a truth-table review: PostgreSQL combines permissive policies with OR. The final proposal must enumerate effective `SELECT`/`INSERT`/`UPDATE`/`DELETE` behavior, organization metadata visible before tenant selection, and runtime grants. Login-time identity resolution is a separate problem because it occurs before `app.user_id`; it must be restricted to the exact server-verified issuer/subject and must not introduce a general `BYPASSRLS` role.

## Phase implementation disposition (2026-11-26)

The Managing Director delegated technical architecture decisions for this phase to the AI Operations Director. The selected implementation baseline is provider-neutral OIDC Authorization Code + PKCE S256, exact configured issuer/client/callback, local `(issuer, subject)` identity mapping, no email linking, no public bootstrap, operator-controlled one-time CLI provisioning, opaque server-side sessions (30-minute idle / 12-hour absolute), cookie-bound CSRF with exact Origin validation, and current membership/role revalidation on every protected request. Initial roles are `owner`, `admin`, `member`, and `viewer`, deny by default; no MSP or platform-wide customer-data authority is introduced. MFA, enterprise SSO, invitations, and self-service organization creation are deferred.

The OIDC implementation remains disabled unless its issuer, client credentials, and fixed callback are explicitly configured. This phase targets local/non-production Compose only. A separate auth DB credential and a tenant runtime credential improve least privilege but share the FastAPI process; they do not isolate a process compromise. The custom PostgreSQL GUC remains forgeable by arbitrary SQL under the tenant credential. These residuals are accepted only for non-production implementation and do not authorize deployment. Provider/legal terms, budget, residency/region, production threat disposition, and audit retention/export remain open human decisions. Authenticated protected-route activation and Release 0.2 acceptance remain gated on independent security/database/QA review and reproducible negative evidence.

The implementation plan records measurable protocol-negative, session-revocation, CSRF, paired-tenant API, proxy/browser, RLS pool-reuse, audit-redaction, migration reconciliation and rollback evidence. Existing tests that directly set a tenant GUC are not evidence of authenticated end-to-end tenant isolation. The RLS limitation remains: arbitrary SQL under the runtime credential can set custom GUCs.

## Release 0.2A closure addendum (proposed)

The detailed architecture document and implementation plan add a proposed isolated `opspilot_auth` connection role/pool for identity/session functions, command-specific membership policies, a deny-by-default permission matrix, concrete session/CSRF and API outcomes, split audit streams, staged migration, and QA test IDs. These supersede the earlier open-ended mechanisms above for review purposes, but do not authorize implementation.

The proposed resolver is owned by a dedicated non-login/non-bypass role, uses forced RLS and narrow SELECT grants/policies, exact `(issuer,subject)` matching, uniqueness validation before EXECUTE grants, no `PUBLIC` execution, fixed search path, and no dynamic SQL. `opspilot_app` cannot execute auth functions or read auth tables. A separately credentialed auth pool can still be abused if its credential/auth module is compromised; a full process compromise can access both pools. The Managing Director must explicitly accept this residual or require a more isolated service boundary. Custom GUCs remain forgeable by arbitrary SQL under the tenant runtime role.

ZITADEL Cloud is proposed as the first non-binding provider diligence candidate; no provider, account, contract, region, or purchase is approved. MD approval remains required for provider/legal terms, region, spend, bootstrap ceremony, initial permission matrix, session defaults, invitations, audit retention/export, MFA/SSO scope, and the residual threat model. Fresh independent review must clear all Critical/High findings before this ADR can be accepted for implementation.
