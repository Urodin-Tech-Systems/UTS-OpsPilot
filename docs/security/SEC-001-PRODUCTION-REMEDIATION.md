# SEC-001 — Production remediation investigation and recommendation

- **Date:** 2026-12-14
- **Status:** IMPLEMENTED 2026-12-15 on `feat/sec001-tenant-isolation`
  (Option D, internally verified; see §7). The investigation text below is
  the historical record and is preserved unchanged. Migrations 0001–0012
  unchanged; 0013 adds the control-plane registry.
- **Decision authority:** Managing Director decision 2026-12-14 — approved to
  proceed with remediation investigation and design; the technical
  recommendation was assigned to the project engineering decision process. SEC-001 must not be
  preserved as an accepted *production* residual risk.
- **Companion records:** [SEC-001 residual risk](SEC-001-tenant-guc-residual-risk.md)
  (non-production acceptance, history preserved),
  [ADR-010](../architecture/ADR-010-tenant-database-isolation.md),
  [adversarial test plan](../quality/SEC-001-ADVERSARIAL-TEST-PLAN.md),
  [migration plan](../architecture/TENANT-ISOLATION-MIGRATION-PLAN.md),
  PoC evidence [sec001-poc-output.txt](../quality/evidence/sec001/sec001-poc-output.txt).

## 1. Question

Can production tenant isolation depend on PostgreSQL custom GUCs
(`app.tenant_id`, `app.user_id`) set by the application process under one shared
login role (`opspilot_app`)? No — if an attacker obtains arbitrary SQL execution
under that credential (SQL injection, compromised FastAPI process, stolen
credential), they can rewrite the GUCs and read/write any tenant's rows subject
to the role's grants. RLS keyed on caller-settable values is defence in depth,
not a tenant boundary against that threat. This document investigates options,
proves the recommended one on an isolated disposable PostgreSQL, and records
the recommendation. It does not implement it.

## 2. Current implementation (inspected 2026-12-14)

- **Tenant tables:** `organisations`, `organisation_members`, `audit_events`
  (0001/0003), `sites`, `assets` (0005), `asset_transfers` (0011). All: RLS
  ENABLE + FORCE, policies on `current_setting('app.tenant_id')`, plus the
  `app.user_id` self-membership predicate (0003). Grants to `opspilot_app`
  minimal (no DELETE on tenant tables after 0008).
- **Control/auth tables** in `auth.*` (0003/0004/0006/0007/0009/0012): accounts,
  external identities, web sessions, global audit, OIDC transactions; access
  via SECURITY DEFINER functions owned by dedicated NOLOGIN roles.
- **Roles:** one shared `opspilot_app` LOGIN; `opspilot_auth_login` (member of
  NOLOGIN `opspilot_auth`); `opspilot_migrator`; PUBLIC CONNECT revoked.
- **Process:** `apps/api/opspilot_api/db.py` sets both GUCs transaction-locally
  (`set_config(..., true)`) from the verified session only. SQLAlchemy pool:
  `pool_size=5`, `max_overflow=10`. This is correct application behaviour and
  still forgeable by any SQL under the same credential.
- **Demo evidence:** CI run 49305930045 on PR #2 HEAD `04c441b` (all 4 jobs,
  incl. PostgreSQL suites) proves current behaviour — it does not prove
  production isolation against arbitrary SQL. Admitted limitation, unchanged.

## 3. Options compared

Criteria: arbitrary-SQL resistance, SQL-injection blast radius, compromised
FastAPI, stolen credential, tenant credential isolation, pooling/reuse, role
switching, revocation/suspension, migration complexity, performance/ops,
backup/DR, cost at 10/100/1,000 tenants, modular-monolith fit.

### A. Per-tenant login roles, shared schema/database

Tenant identity = `session_user`/`current_user` (RLS on a role-derived
mapping, GUCs removed as authority). **Pros:** GUC forgery inert; SET ROLE to
another tenant denied unless granted; single schema/migration path; pooling
per role harder (pool must be keyed by tenant role). **Cons:** one compromised
login still reaches only its tenant, but FastAPI still holds *all* tenant
credentials (compromised process = all tenants); hundreds of roles, role
provisioning and per-tenant credential rotation in one database; cross-tenant
queries for support/reporting need deliberate break-glass design.
SQLi under tenant credential: contained to that tenant. Stolen *app* credential:
there is no single app credential — theft is per-tenant.

### B. Trusted DB authorisation with private transaction context

E.g. SECURITY DEFINER function that validates a signed/short-lived assertion
and sets context server-side. **Pros:** keeps shared schema and pooling;
revocation checkable in DB. **Cons:** security collapses to assertion-signing
key handling inside the DB/app; a DEFINER function accepting a caller-supplied
UUID is *not* secure and must never be built that way (any caller with EXECUTE
forges any tenant). Signing keys in DB roles, function ownership and search_path
hardening become the whole control — high implementation risk, easy to get
subtly wrong, and a compromised FastAPI holding signing capability still
impersonates any tenant. Assessment: acceptable only with per-request
unforgeable credentials the DB verifies independently — at which point it
approaches option A/D complexity without their hard boundary.

### C. Separate databases + credentials per tenant

Tenant identity = (database, login role) of the authenticated connection.
**Pros:** strongest practical boundary: cross-DB connect denied by PostgreSQL
itself, GUCs inert, SET ROLE denied, suspension = NOLOGIN/revoke CONNECT,
per-tenant backup/restore/suspension, noisy-neighbour and credential blast
radius per tenant. **Cons:** migration runner must fan out to N databases;
connection pooling per tenant (PgBouncer transaction pooling + bounded pools);
cross-tenant reporting/control-plane queries need a separate store; ops cost
per tenant (roles, DBs, backups) grows linearly — trivial at 10–100, manageable
at 1,000 with automation (instance holds many DBs), wasteful if a tenant needs
its own instance. Modular monolith still fits: one codebase, tenant routed by
verified session → control-plane lookup → tenant DB connection.

### D. Hybrid: shared control plane + isolated tenant data stores (RECOMMENDED)

Control plane (identity, sessions, tenant registry, provisioning) in a shared
database with existing DEFINER-function discipline; tenant data (organisations'
sites/assets/transfers/audit) in per-tenant databases with per-tenant logins
(option C for data). Compromised FastAPI remains a serious threat in *every*
option — it must be mitigated by short-lived/scoped credentials, PgBouncer,
secrets management and least-privilege grants as staged work, and stated
honestly rather than solved by assertion.

| Scenario | A roles-only | B trusted context | C per-tenant DBs | D hybrid (C+control) |
|---|---|---|---|---|
| Arbitrary SQL under app/shared credential | Contained per tenant role | Key-dependent; forgeable if designed naively | No shared data credential exists | As C for data; control plane separately credentialled |
| SQL injection (runtime role) | One tenant | Potentially all tenants if assertion forgeable | One tenant | One tenant (data) |
| Compromised FastAPI | All tenants (holds all creds) | All tenants (holds signer) | All tenants (holds all creds) — mitigate, don't deny | As C; control-plane creds separate |
| Stolen DB credential | One tenant | Signer = all tenants | One tenant / one DB | One tenant / one DB; control cred separate |
| Pool reuse leak | Pool keyed by role required | GUC leak possible if mis-set | DB is per-connection; reuse cannot change DB | As C |
| Revocation/suspension | ALTER ROLE NOLOGIN per tenant | Check in function | NOLOGIN / revoke CONNECT per tenant | As C + registry flag |
| Cost 10 / 100 / 1,000 | Low / medium / high ops | Low infra, high assurance cost | Low / medium / medium with automation | Medium / medium / medium with automation |

## 4. Threat model (summary; full scenarios in test plan)

Ordinary tenant user (no SQL access) — unaffected by any option; FastAPI
authorisation is the boundary. SQLi under current `opspilot_app` — today:
full cross-tenant; target: one tenant. Arbitrary SQL under a *tenant*
credential — target: that tenant only. Compromised FastAPI — all options:
serious; target architecture limits *credential theft* blast radius and adds
short-lived credentials, it does not make a fully compromised process safe.
Stolen application credential — today total; target: per-tenant. Compromised
DBA/owner/superuser — **no option protects against this**; RLS does not
constrain superusers or table owners. Pool leakage — target: DB-bound
connections cannot leak across tenants; transaction-local GUCs cleared.
Revoked membership — application + control-plane check before routing;
suspended tenant — NOLOGIN. Cross-tenant ID substitution — inert under C/D.
Malicious support access — requires the deferred minimum operator model
(G-18); support grants are future break-glass design, not assumed away.

## 5. Isolated adversarial PoC (executed 2026-12-14)

Script `scripts/security/sec001_poc.py` against disposable container
`opspilot-sec001-poc` (`postgres:16-alpine`, port 55471, synthetic data only;
demo containers/volumes untouched, container removed after run):
**9/9 PASS** — baseline GUC forgery demonstrated (same `poc_app` login reads
tenant B after rewriting `app.tenant_id`); target: per-tenant DBs/roles —
A sees only A, identity derives from (database, session_user), GUC rewrite
inert, `SET ROLE` denied, A-login→B-database FATAL denied, connection reuse
across transactions cannot leak, NOLOGIN suspension denies connection.
Evidence: [sec001-poc-output.txt](../quality/evidence/sec001/sec001-poc-output.txt).
Limitations: proves PostgreSQL connection/role/database boundaries only;
does not prove application routing, credential lifecycle, pooling at scale,
or backup/restore — see migration plan.

## 6. Recommendation

**Adopt D (hybrid), with C as the tenant-data mechanism** — see ADR-010
(Proposed pending formal UTS acceptance). Rationale: it is the only option that removes
caller-settable tenant identity from the data boundary using PostgreSQL's own
authentication, at operational cost proportionate to a Malawi-market SaaS
starting with few tenants and scaling by automation to 1,000. It fits the
modular monolith (ADR-001): one FastAPI codebase, tenant routing from the
verified session via the control plane. Keep the current shared design for
non-production/demo only; do not onboard production tenants on it.

Explicit non-claims: RLS/tenant DBs do not protect against superuser/owner or
a fully compromised FastAPI holding tenant credentials; those need separate
controls (below) and G-13/G-14/G-15 independent review.

## 7. Implementation and verification (2026-12-15)

Implemented on `feat/sec001-tenant-isolation`: control-plane registry
(migration 0013), per-tenant databases/LOGIN roles with least-privilege
grants, the `TenantDatabaseResolver` credential broker, idempotent
provisioning + data-migration CLIs, and store routing for inventory,
members, transfers, audit and tenant discovery. Production settings reject
shared mode (fail closed). Adversarial suite
(`tests/test_tenant_isolation_database.py`, disposable PostgreSQL):
**13 passed**, covering AT-03..AT-11 equivalents plus migration
reconciliation, concurrency and pool exhaustion; unit broker tests
(`apps/api/tests/test_tenant_routing.py`) pass within the 295-test backend
suite. Remaining: browser E2E and live demo verification are recorded in
the QA matrix; per-tenant backup/PITR, short-lived credentials and
independent G-13/G-14/G-15 review (G-16) remain deferred. Non-claims in §6
stand unchanged.
