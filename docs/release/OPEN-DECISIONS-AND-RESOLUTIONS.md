# Open decisions and resolutions — Phase 1

> **Decision history.** Some entries refer to earlier release gates and require revalidation against the current product. Do not treat an old proposed disposition as current approval. Current product and release status is in [MVP scope](../product/MVP-SCOPE.md) and the [MVP 3 acceptance report](../quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md).

- **Date:** 2026-12-14
- **Branch:** `feat/p0.6-demo-documentation` @ `3956de4` (+ carrying commit)
- **Status authority:** This document records engineering assessments and
  recommendations. G-18 and G-19 below were recorded by the Managing
  Director on **2026-12-14** (see §3 and §4); all other items remain
  assessments, not decisions, until they are formally recorded by UTS. No independent
  review sign-off is claimed anywhere in this document.
- **Baseline records inspected:** Release 0.2A gate reconciliation
  (including R-05 row and WEB-01/SEC-01/SEC-02 addenda), ADR-005
  (identity/session boundary), ADR-006 (Platform Control Plane), ADR-007
  (Nginx), SEC-001 (tenant-GUC residual), QA-001, route-permission
  register, and the current source at HEAD.

## Disposition summary

| ID | Item | Disposition | Evidence |
|---|---|---|---|
| R-05 | Disabled-account messaging | **RESOLVED — retain generic message. Do not reopen without new evidence.** | Code re-verified 2026-12-14 |
| WEB-01 | Public Origin validation behind Nginx | **RESOLVED in code; live-verified 2026-12-14 for inventory writes** | `proxy-origin.ts`; live site-create probe; `E2E-PROXY-002` (prior CI) |
| SEC-01 | OIDC state browser binding | **RESOLVED in code** (implemented 2026-12-08, `3a2af77`); independent review still open (G-13/G-15) | Migration 0006; CI run 48013688271 (prior) |
| SEC-02 | S256 PKCE enforcement via discovery | **RESOLVED in code** (implemented 2026-12-08, `52cb553`); independent review still open (G-13/G-15) | `oidc.py`; CI run 48066871011 (prior) |
| G-18 | Platform Control Plane scope | **UTS MANAGEMENT DECISION 2026-12-14: APPROVED — DEFER PAST PHASE 1 MVP.** ADR-006 remains Proposed | §3 below |
| G-19 | Release-owner go/no-go for Phase 1 integration | **UTS MANAGEMENT DECISION 2026-12-14: CONDITIONAL GO** — authorised to prepare and validate integration via a single draft PR to `main`; merging requires satisfactory CI evidence and final PR review (conditions in §4) | §4 below |

## 1. R-05 — Disabled-account messaging: RESOLVED

The 0.2A reconciliation recorded R-05 as requiring an owner decision:
the generic sign-in failure message is safe but does not distinguish
"disabled" from "not yet provisioned", and a finer message would require
changing the applied `auth.resolve_verified_identity` security-definer
function.

**Decision (recorded 2026-12-14): retain the generic message.**

- Verified in current code: `authenticated-workspace.tsx` renders
  "We could not sign you in. Your account may be disabled or not yet
  provisioned." for the unified failure; the API returns a single
  `403 AUTH_NOT_PROVISIONED` body for unknown, duplicate and disabled
  identities alike (ADR-005 contract, unchanged).
- Rationale: the generic message is the security-conscious choice — it
  leaks no provisioning state to an unauthenticated caller, and the
  applied security-definer function is not rewritten to serve UI copy.
  Operators who need the distinction use RUNBOOK-001/002 account queries,
  which is the correct channel.
- **Do not reopen without new evidence** (e.g. a demonstrated support
  burden caused by the generic message, with a design that preserves the
  no-oracle property). The 0.2A reconciliation R-05 row is superseded by
  this disposition for Phase 1; the historical row is retained there.

## 2. WEB-01 / SEC-01 / SEC-02 — security items: RESOLVED in code

### WEB-01 — Public Origin validation

- **Defect (historical):** behind Nginx, the Next.js proxy compared the
  browser `Origin` with the internal bind origin, so legitimate writes
  through the public origin were rejected with 403.
- **Fix (committed `98bcee1`):** `apps/web/src/lib/proxy-origin.ts`
  compares unsafe-request `Origin` against the explicitly configured
  `OPSPILOT_PUBLIC_ORIGIN`; missing/malformed configuration fails closed
  with `503 ORIGIN_NOT_CONFIGURED`; `Host`/`X-Forwarded-*` are never used
  for the decision; `Sec-Fetch-Site` (when present) must be `same-origin`.
  Re-verified line-by-line in source 2026-12-14.
- **Live verification 2026-12-14 (this assessment):** Playwright/Chromium
  against the running demo stack (`https://localhost:8443` → Nginx →
  Next.js proxy → FastAPI, Keycloak login as `demo.admin`) created a site
  through the real UI: write accepted, row rendered, "Site created."
  confirmation, zero console errors
  (`evidence/p0.6/phase1-site-created-live.png`). This is a genuine
  through-Nginx write, not a direct-API or unit-test inference.
- **Honest scope limit:** on 2026-12-14 only the inventory site-write was
  probed live. Member writes, transfer initiation/completion, session
  renewal and logout through Nginx were **not individually re-probed**;
  they share the same proxy-origin code path and are covered by the
  existing browser/Nginx E2E suites (prior CI evidence) plus same-day
  unit suites (45 passed, including proxy-origin decisions). A full live
  re-probe is recommended before a demo, but is not a code blocker.
- **Disposition:** RESOLVED for Phase 1. Independent Security/Backend
  review of the origin policy remains part of G-13/G-15 (production gate).

### SEC-01 — OIDC state browser binding

- **Concern (historical):** the OIDC `state` value alone did not bind the
  transaction to the initiating browser, leaving a login-CSRF/interception
  gap.
- **Fix (committed `3a2af77`, migration `0006_oidc_browser_binding`):**
  start issues a 256-bit binding in a short-lived host-only `HttpOnly;
  SameSite=Lax` cookie scoped to the callback directory; only its SHA-256
  digest is stored; `auth.consume_oidc_transaction(state, binding)`
  consumes a transaction only on an exact state **and** binding match, so
  a mismatch consumes nothing; callback fails closed on missing,
  mismatched, expired or replayed bindings. Re-verified in
  `security.py`/`auth.py`/`auth_store.py` 2026-12-14.
- **Evidence:** API + disposable-PostgreSQL regression tests; prior CI run
  48013688271 on `3a2af77` (Backend, Frontend, Browser E2E green).
- **Risk assessment:** real but bounded in the demo (local Keycloak,
  synthetic users). The fix is correct and complete as implemented; **no
  further code change is warranted for Phase 1.** Residual: independent
  Security/Backend review (G-13/G-15) — production gate, not an MVP blocker.

### SEC-02 — S256 PKCE enforcement through discovery

- **Concern (historical):** discovery did not require the issuer to
  advertise S256, so a provider unable/unwilling to honour PKCE S256
  would have accepted transactions the client believed were protected.
- **Fix (committed `52cb553`):** `OidcProvider.discover()` requires
  `code_challenge_methods_supported` to be a non-empty string list
  containing exact `S256` (missing/malformed/empty/lowercase fails
  closed before any transaction is persisted or redirect issued);
  `build_authorization_url()` re-checks the advertised method.
  Re-verified in `oidc.py` 2026-12-14.
- **Evidence:** regression tests for supported/missing/malformed/
  unsupported methods and discovery failures; prior CI run 48066871011 on
  `52cb553` green; backend suite re-run 2026-12-14 (279 passed).
- **Disposition:** RESOLVED; **no code change made or needed.** Do not
  weaken: any future discovery refactor must preserve fail-closed S256
  enforcement. Independent review remains G-13/G-15.

## 3. G-18 — Platform Control Plane: recommendation to defer past Phase 1

**UTS management decision (2026-12-14): APPROVED — the Platform Control Plane is
deferred past Phase 1 MVP.** The Platform Control Plane is not required
to deliver the first usable OpsPilot MVP; existing organisation-scoped
administration, RBAC, tenant isolation and audit sufficiently support
the initial product scope. ADR-006 remains `Proposed`. Platform-level
tenant lifecycle management, operator access controls, support grants
and related capabilities will be revisited before onboarding production
tenants. (The rationale that follows was the engineering recommendation
on which this decision was based.)

### What tenant administrators genuinely need — and already have

Tenant self-administration is organisation-scoped and is delivered by
P0.3 inside the tenant boundary: organisation rename, member
invite/role-change/suspend/remove, role-based permissions
(owner/admin/member/viewer), site/asset management, transfers, and the
audit viewer. None of this depends on platform-level authority, and
tenant isolation is enforced by FastAPI authorization derived from the
verified session plus PostgreSQL RLS — a Platform Control Plane adds
**no** tenant-isolation property that is missing today.

### What is operator-only / future infrastructure

Platform staff management, tenant lifecycle operations (suspend/
provision at SaaS scale), support-access grants, break-glass, platform
audit stream, entitlements/billing, feature flags and MSP delegation
(ADR-006 §Decision) are UTS-operator capabilities for running a hosted
multi-tenant service. For the Phase 1 demo there is exactly one operator
(the developer/MD) and synthetic data; the documented operator runbooks
(RUNBOOK-001 first-administrator provisioning, RUNBOOK-002 legacy-account
reconciliation, RUNBOOK-003 migration/restore) plus the idempotent demo
seed are a proportionate support model at this scale.

### Can deferral compromise the MVP?

| Property | Effect of deferring G-18 |
|---|---|
| Tenant isolation | None. Enforced server-side per request + RLS; platform roles never implied tenant access by design |
| Auditability | None for tenant audit (P0.5). Operator actions today are runbook/SQL actions by the single operator on synthetic data |
| Supportability | Mildly reduced: no UI for operator tasks; runbooks carry the process. Acceptable for one operator + demo data; unacceptable for production tenants — hence a production gate, not an MVP gate |
| Core product | None. Inventory/accountability/audit value is tenant-facing and complete without it |

### Dependencies and deferred work (recorded, not dropped)

Deferral means: ADR-006 remains Proposed and unimplemented; no platform
schema/routes/permissions are built in Phase 1; the archived unapproved
`0003_identity_control_plane` draft stays archived and unexecuted. Before
any production tenant exists, G-18 (or an MD-approved equivalent operator
model) must be revisited together with G-12 (production IdP), G-13/G-14/
G-15 reviews, production hosting/TLS, and backup/PITR/RPO. Building the
control plane now would expand the review surface (new schema, grants,
support-grant model, negative tests) ahead of the identity-boundary
reviews it depends on — ADR-006 itself sequences PCP implementation
**after** independent review of the identity/session boundary, which has
not happened (G-13/G-15 open). Deferral is therefore also the
sequentially correct choice, not merely a scope preference.

**Recorded 2026-12-14:** UTS approved the deferral above. G-18 is
therefore **deferred by decision**, not closed by implementation:
ADR-006 stays `Proposed`, no platform schema/routes are built in Phase 1,
and the item reopens as a production-readiness requirement before any
production tenant is onboarded.

## 4. Other open release gates (G-12 … G-19)

Source: Release 0.2A gate reconciliation (2026-12-10, with the UTS G-19 GO decision
record for 0.2A dated 2026-12-12), re-assessed for Phase 1.

| Gate | Requires | Satisfied by current implementation/evidence? | Still missing | Who must provide closure | Phase 1 MVP blocker? |
|---|---|---|---|---|---|
| G-12 Live/production IdP | Approved production provider, region, DPA, budget, config; independent verification | Partially for demo only: local Keycloak realm is a *live* IdP for the demo stack (login/logout/account-switching exercised). No production provider selected | Production selection + verification | MD/provider decision + independent verification | **No** (production gate). Demo IdP suffices for Phase 1 |
| G-13 Independent Security review | Fresh verdict on current implementation | No — security review package prepared; SEC-01/02/cookie/logging hardening implemented with CI evidence, but no approval recorded | Independent reviewer verdict | Independent security reviewer | **No** for labelled non-prod demo; **yes** for production |
| G-14 Independent Database review | Catalog-backed approval of SQL, ACLs, RLS, migrations 0001–0012 | No — tests exist (prior CI); no fresh catalog approval | Database reviewer verdict incl. migration 0012 | Independent database reviewer | **No** for demo; **yes** for production |
| G-15 Independent Backend/API review | Approval of FastAPI boundary, error contracts, tenant context | No — package/tests exist; not approved | Backend reviewer verdict | Independent backend reviewer | **No** for demo; **yes** for production |
| G-16 QA acceptance | QA disposition of executable evidence; QA-001 OPEN/NOT APPROVED | No — evidence exists (prior CI + 2026-12-14 local runs) but is unaccepted | QA acceptance, incl. suites not rerun 2026-12-14 | Independent QA | **No** for demo; **yes** for production |
| G-17 Inventory Core DB/API + web UI | Implementation + evidence + reviews | **Implemented** (migration 0005+, P0.4 transfers, live-verified site write 2026-12-14); reviews outstanding per G-13–G-16 | Independent reviews only | Reviewers above | **No** (implementation complete) |
| G-18 Platform Control Plane | ADR-006 minimum foundation | Not implemented (by design — see §3) | Eventual scoped packages before production tenants | UTS management (deferred 2026-12-14), then reviewers | **No — deferred by UTS management decision on 2026-12-14** |
| G-19 Release-owner go/no-go | UTS release-owner disposition on complete evidence | **CONDITIONAL GO recorded 2026-12-14** for preparing/validating integration (single draft PR to `main`, CI must pass, failures documented, reviews stay visible, no production claim, merge only after satisfactory evidence + final PR review). Release classification: **Phase 1 non-production MVP / demonstration release** | Satisfactory CI evidence on the exact PR HEAD; final PR review before merge | Managing Director (final merge review) | **Satisfied for preparation/validation; merge itself remains gated by condition 5** |

Related implemented-but-review-open gates from the reconciliation (G-07
session renewal route, G-08 `authorize_organisation()` route wiring,
G-09 route-permission register, G-10 browser E2E, G-11 cookie/header
preservation, G-20 Nginx foundation, G-21/WEB-01, G-22/SEC-01, G-23/SEC-02,
G-29/G-30 logging & migration/backup controls) are all **implemented with
prior CI or local evidence and remain review-open**. None blocks a
non-production MVP demonstration; all block production-readiness claims
until their named independent reviews close. G-21 in the reconciliation
still says "CI AND REVIEW OPEN" for WEB-01; the 2026-12-14 live probe
plus the earlier Nginx CI job (run 48858535393 at `48ddd29`) close the
"CI run on the new commit" limb for the origin policy itself — the review
limb stays open under G-13/G-15.

## 5. Decisions taken in this assessment (this commit)

| # | Decision/change | Rationale | Evidence |
|---|---|---|---|
| D-P1-1 | Expose `custodian_label` on asset read responses (LEFT JOIN mirroring `transfers_store.py`); collapsed asset rows now name the custodian for every role including viewer | Collapsed rows showed generic "Assigned member" because members/transfers load only when the panel is expanded, and viewers lack `members.read`. Accountability — the product's core promise — must be visible at list level | Targeted tests 39 passed incl. new label assertion; full backend suite, typecheck, frontend units green; live probe after rebuild |
| D-P1-2 | No code change for WEB-01, SEC-01, SEC-02, R-05 | All four verified correct in current source; changing security code without a defect would add risk, not remove it | §1–§2 |
| D-P1-3 | Recommend G-18 deferral; **UTS management approved 2026-12-14** | §3 rationale; UTS management decision recorded above | None for Phase 1 |

## 6. Deferred / future decisions (explicitly not taken now)

- Production IdP provider, region, DPA and budget (G-12) — MD/commercial.
- Production hosting, TLS automation, backup/PITR/RPO/RTO values — owner
  decisions; none are invented here.
- Audit retention/export policy beyond the implemented CSV export.
- Inventory text search (name/serial/hostname) — recommended in the UX
  assessment as the top post-Phase-1 refinement; out of scope for this
  stabilization commit.
- Merge of the Phase 1 PR into `main` — authorised to prepare/validate
  (the conditional UTS GO decision, 2026-12-14); actual merge requires satisfactory
  integration evidence and final PR review (G-19 condition 5).

## 7. UTS production-readiness decisions — 2026-12-14 (addendum, reconciled 2026-12-15)

UTS recorded these decisions on 2026-12-14. This section preserves the approved scope and the decisions deliberately left open.
This addendum supersedes earlier "formal UTS confirmation still required" notes for
the items below; earlier sections are preserved as history. Reconciled
2026-12-15 on consolidation into PR #3: dispositions are unchanged except
SEC-001, whose implementation (not merely design) is now complete and
internally verified at `b16494b` (milestone tag
`v0.3.0-mvp1-internal.1`); its independent review limbs remain open.

| ID | Decision (2026-12-14) | Status after decision |
|---|---|---|
| G-12 | Production IdP DEFERRED UNTIL END OF PROJECT. Demo Keycloak is not a production decision. | OPEN (deferred by decision) |
| G-13 | Independent security review APPROVED TO PROCEED. Package: docs/quality/SECURITY-REVIEW-PACKAGE.md | OPEN — package prepared and updated to the implemented ADR-010 baseline; independent reviewer required (deferred until the product is sufficiently advanced) |
| SEC-001 | APPROVED TO PROCEED with remediation. Recommendation: ADR-010 Option D hybrid (per-tenant DBs + control plane), PoC 9/9. | IMPLEMENTED at `b16494b` (per-tenant databases/credentials, control-plane resolver, provisioning/migration tooling, adversarial DB suite) and internally verified; independent G-13/G-14/G-15 review and G-16 acceptance remain outstanding — not a formally accepted production residual |
| G-14 | Independent database review APPROVED TO PROCEED. Package: docs/quality/DATABASE-REVIEW-PACKAGE.md | OPEN — package prepared and updated; the Stage-7 re-review of the implemented design is the outstanding action |
| G-15 | Independent backend/API review APPROVED TO PROCEED. Package: docs/quality/BACKEND-API-REVIEW-PACKAGE.md | OPEN — package prepared and updated to the implemented tenant-routing baseline; independent reviewer required |
| G-16 | QA acceptance APPROVED TO PROCEED. Matrix: docs/quality/QA-ACCEPTANCE-MATRIX.md | OPEN — matrix maintained with executed evidence; independent QA acceptance pending (deferred) |
| G-18 | DEFER past Phase 1 MVP (unchanged, not reopened) | Deferred by decision; minimum operator model required before production onboarding |
| G-19 | CONDITIONAL GO for cumulative Phase 1 integration (unchanged). Satisfied for preparation/validation via canonical PR #3 (superseding PR #2); merge gated on green CI on the exact PR HEAD and this reconciliation. | Satisfied for validation; merge executed only under those conditions (see PR #3) |

### Deferred production decisions register

Decision: DEFER UNTIL ADVANCED DEVELOPMENT STAGE (2026-12-14) for
infrastructure, hosting, DNS, TLS, deployment topology, hosting provider,
backups/DR values, monitoring, incident response, support model, production
IdP costs. Basic security/operational design continues meanwhile; no
requirement is invented.

| Decision | Evidence needed | Revisit milestone |
|---|---|---|
| Production IdP (G-12) | Deployment/customer/region/cost profile at advanced stage | End of project |
| Hosting provider/region/topology, DNS/TLS | Production tenancy + ADR-010 implemented (done at `b16494b`) | Pre-production |
| Backup/DR, RPO/RTO | Per-tenant DB architecture live (implemented); restore drills | Pre-production |
| Monitoring/incident response | Production topology known | Pre-production |
| Operator/support model (G-18 minimum) | Production onboarding planned | Before first production tenant |
| SEC-001 independent review of the implemented ADR-010 design | G-13/G-14/G-15 reviewers (packages in `docs/quality/`) | When the product is sufficiently advanced (deferred by UTS direction) |
