# OpsPilot documentation

This directory is the entry point for OpsPilot engineering, security, quality,
operations and product documentation. **MVP 1 and MVP 2 are merged into
`main`; MVP 3 implementation and local integrated acceptance are complete on
`feat/mvp3.5-customer-onboarding-readiness`, tagged `v0.4.0-mvp3-internal.1` at
`70cc5a9`. PR #13 remains open and unmerged.** MVP 2A-2D were consolidated by
PR #8 (merge `008a952`): Service Registry & Monitoring, Incident Management,
Notifications & Operational Reporting, and Integrations & Automation. The
final consolidation CI run `49738163338` passed Backend, Frontend, Browser E2E
and Nginx E2E checks.

MVP 3 includes the continuous worker, email administration/delivery, onboarding
readiness and Brevo/Resend adapters. Provider verification now checks the exact
sender domain and sending identity using deterministic transport tests; real
provider credentials, DNS authentication and live inbox delivery remain
unverified. Local evidence: 78 browser E2E tests (7 skipped), 9 onboarding
lifecycle tests, 11 targeted email/onboarding regression tests after final
verification hardening, 102 PostgreSQL integration tests, 439 backend tests,
97 frontend unit tests, 35 Brevo/Resend adapter/API tests, Nginx E2E, production
build and logical backup/restore. See the MVP 3 acceptance report for scope and
explicit external blockers.
Neither MVP 1/2 nor the MVP 3 feature branch is production-approved. G-13/G-14/
G-15 independent reviews and G-16 formal acceptance remain outstanding. See
[MVP scope](product/MVP-SCOPE.md), [QA matrix](quality/QA-ACCEPTANCE-MATRIX.md),
[MVP 3 operational acceptance](quality/MVP3-OPERATIONAL-ACCEPTANCE.md),
[manual MVP 1–3 acceptance guide](quality/MVP3-MANUAL-ACCEPTANCE-TEST-GUIDE.md),
[real Keycloak system exercise](quality/REAL-OPEN-SOURCE-SYSTEM-TEST-KEYCLOAK.md),
[evidence index](quality/EVIDENCE-INDEX.md), [transactional email provider
setup](operations/EMAIL-PROVIDER-SETUP.md) and [Phase 1 readiness](release/PHASE-1-MVP-READINESS.md).

## Documentation rules

1. **One status authority per claim.** A design document does not approve an
   implementation. A test report does not approve a release. The Managing
   Director (MD) retains final release authority; Security, Database, Backend/API
   and QA retain their independent review authority.
2. **Separate the current state from the target state.** Use explicit labels:
   `IMPLEMENTED`, `VERIFIED`, `IMPLEMENTED / NOT INDEPENDENTLY VERIFIED`,
   `PROPOSED`, `BLOCKED`, `NOT IMPLEMENTED`, `NOT VERIFIED`, `DEPRECATED`.
   "Implemented" never means "accepted".
3. **A pass is evidence-limited.** A check is `VERIFIED` only for the command,
   commit, environment and date recorded. JSON `200`, a successful build, lint
   or type-check never proves browser behaviour or security acceptance.
4. **Blocked is not pass.** `BLOCKED` and `NOT VERIFIED` must never be
   summarised as `PASS`, including in release notes or dashboards.
5. **Record contradictions instead of erasing history.** A dated reconciliation
   may supersede an earlier operational status, but must preserve the earlier
   record and identify both authorities. See
   [RELEASE-0.2A-GATE-RECONCILIATION.md](quality/RELEASE-0.2A-GATE-RECONCILIATION.md).
6. **No invented evidence.** Do not add commands, results, dates, reviewers,
   provider choices, RPO/RTO values or approvals that were not supplied or
   executed.
7. **No secrets or real customer data in documentation.** Use synthetic
   identifiers, `.invalid` email addresses and placeholder credentials. Never
   paste cookies, tokens, session digests, OIDC codes, private keys or real
   provider credentials.
8. **Stable identifiers.** Requirements, tests, commands and decisions use
   stable IDs so reports can link to them. Command IDs begin `CMD-` (see the
   [command catalogue](setup/COMMAND-CATALOGUE.md)).
9. **Environment is part of the command.** State whether a command runs on the
   Windows host, WSL2 Ubuntu, an Ubuntu server, the Docker host, an application
   container or a PostgreSQL client. PowerShell and Bash are not
   interchangeable.
10. **Cross-link on change.** A change that affects API behaviour, schema,
    roles, permissions, migrations, environment variables, deployment,
    operations, security controls, monitoring, backup/recovery or user
    procedures must update the relevant document and the index below.

## Authority and status map

| Document | Purpose | Authority | Current status |
|---|---|---|---|
| [RELEASE-0.2A-GATE-RECONCILIATION.md](quality/RELEASE-0.2A-GATE-RECONCILIATION.md) | Current gate register and reconciliation of the non-production audit acceptance with the overall release verdict | QA/documentation control record; does not approve release | **Current; Release 0.2A NOT READY** |
| [RELEASE-0.2A-ARCHITECTURE-CLOSURE.md](architecture/RELEASE-0.2A-ARCHITECTURE-CLOSURE.md) | Identity/session architecture, trust boundaries and closure requirements | Architecture design record | **NOT READY / design record; not an approval** |
| [QA-001-test-strategy.md](quality/QA-001-test-strategy.md) | Requirements traceability, test layers, evidence rules and security matrix | QA planning and evidence policy | R0.1 QA OPEN / NOT APPROVED; R0.2A NOT READY |
| [SECURITY-REVIEW-PACKAGE-R0.2A.md](security/SECURITY-REVIEW-PACKAGE-R0.2A.md) | Review scope, implemented controls, limitations and evidence supplied to independent reviewers | Security review input | **Prepared for review; not a security approval** |
| [SECURITY-REVIEW-PACKAGE.md](quality/SECURITY-REVIEW-PACKAGE.md) / [DATABASE-REVIEW-PACKAGE.md](quality/DATABASE-REVIEW-PACKAGE.md) / [BACKEND-API-REVIEW-PACKAGE.md](quality/BACKEND-API-REVIEW-PACKAGE.md) | G-13/G-14/G-15 independent review packages (2026-12-14, updated 2026-12-15 to the implemented ADR-010 baseline at `b16494b`) | Review inputs | **Prepared; independent reviews deferred/outstanding — not approvals** |
| [SEC-001-tenant-guc-residual-risk.md](security/SEC-001-tenant-guc-residual-risk.md) | Tenant GUC residual risk and accepted non-production scope | MD-accepted residual risk for R0.2A non-production only | **Accepted with scope limits; not production acceptance** |
| [RELEASE-0.2-IMPLEMENTATION-PLAN.md](product/RELEASE-0.2-IMPLEMENTATION-PLAN.md) | Release 0.2 epics, sequencing, gates and platform work packages | Product/engineering plan | Planning baseline; protected routes not accepted |
| [SPRINT-3-PLAN.md](product/SPRINT-3-PLAN.md) | Revised incremental Sprint 3 execution sequence | Proposed plan for review | **IN PROGRESS; S3.1-S3.4 local evidence; review open** |
| [INVENTORY-CORE-DESIGN.md](product/INVENTORY-CORE-DESIGN.md) | Inventory Core domain, API, permission and test design | MD-approved permission matrix; schema/API/UI implemented locally; review required | **IMPLEMENTED / LOCAL EVIDENCE / UNVERIFIED; REVIEW OPEN** |
| [MVP-SCOPE.md](product/MVP-SCOPE.md) | MVP boundary and release mapping | Product scope | MVP 1/2 merged; MVP 3 implemented on feature branch with local integrated acceptance passed; live provider delivery and production release remain gated |
| [SERVICE-REGISTRY-MONITORING.md](product/SERVICE-REGISTRY-MONITORING.md) | MVP 2A Service Registry + Monitoring Foundation: domain, derived health, token ingestion contract, tenant isolation | Implementation record | **IMPLEMENTED / MERGED INTO MAIN; CI VERIFIED; INDEPENDENT REVIEW DEFERRED** |
| [CUSTOMER-ONBOARDING-READINESS.md](product/CUSTOMER-ONBOARDING-READINESS.md) | MVP 3.5 customer onboarding checklist, computed readiness rules, persisted acknowledgement and proxy allowlist | Implementation record | **IMPLEMENTED; LOCAL INTEGRATED ACCEPTANCE PASS; PR #13 CI PASS ON d925403; PR OPEN** |
| [EMAIL-PROVIDER-SETUP.md](operations/EMAIL-PROVIDER-SETUP.md) | Brevo/Resend free-plan setup, sender-domain requirements, secrets, quotas and live-delivery acceptance | Operator setup guide | **Adapters implemented; deterministic tests; real-provider delivery NOT VERIFIED** |
| [PHASE-1-MVP-READINESS.md](release/PHASE-1-MVP-READINESS.md) | Phase 1 MVP acceptance checklist, evidence of 2026-12-14, remaining blockers, and the recommended integration sequence | Phase 1 readiness assessment; does not approve merge or production | **Demo-ready subject to CI + MD G-19; production NOT READY** |
| [OPEN-DECISIONS-AND-RESOLUTIONS.md](release/OPEN-DECISIONS-AND-RESOLUTIONS.md) | R-05, WEB-01, SEC-01, SEC-02 dispositions; G-18 deferral recommendation; G-12–G-19 gate assessment | Decision record (MD confirmation still required for G-18/G-19) | R-05/WEB-01/SEC-01/SEC-02 resolved in code; G-18 deferral recommended |
| [INVENTORY-UX-ASSESSMENT.md](quality/INVENTORY-UX-ASSESSMENT.md) | Inventory UI/UX assessment from live inspection; keep/refine/redesign recommendation (Option B: focused refinement) | UX assessment record | F-01 fixed in carrying commit; F-02–F-04 recommended next |
| [BROWSER-E2E-PLAN.md](quality/BROWSER-E2E-PLAN.md) | Browser E2E strategy, deterministic identity stub, scenarios and evidence rules | QA plan | **IMPLEMENTED / LOCAL + CI EVIDENCE; QA REVIEW OPEN** |
| [S3.4-MANUAL-ACCEPTANCE-TEST-GUIDE.md](quality/S3.4-MANUAL-ACCEPTANCE-TEST-GUIDE.md) | Operator manual acceptance guide for the Inventory Core web experience | QA/manual test guide | **MANUAL GUIDE; local use only; not an approval** |
| [MVP3-MANUAL-ACCEPTANCE-TEST-GUIDE.md](quality/MVP3-MANUAL-ACCEPTANCE-TEST-GUIDE.md) | Full manual acceptance journey for identity, inventory, monitoring, incidents, notifications, integrations, email, onboarding and operations | QA/manual test guide | **Prepared for Fortune's first full-system manual pass; not yet executed** |
| [REAL-OPEN-SOURCE-SYSTEM-TEST-KEYCLOAK.md](quality/REAL-OPEN-SOURCE-SYSTEM-TEST-KEYCLOAK.md) | Recorded real Keycloak target-system exercise through OpsPilot | QA/system integration evidence | **1 Playwright test passed on disposable E2E tenant; synthetic critical event; no production polling adapter claim** |
| [GUIDED-DEMO.md](demo/GUIDED-DEMO.md) | End-to-end guided walkthrough: sign-in, inventory, members, asset transfer, audit dashboard and CSV export | Demo walkthrough | **Current (P0.6); validated against the live demo stack** |
| [MANUAL-TEST-GUIDE.md](demo/MANUAL-TEST-GUIDE.md) | Sequential manual browser test procedure for the live demo stack: owner, member and viewer workflows, data-integrity/audit checks, usability checks and a blank results table | Manual test guide | **Current; tests not pre-marked — developer to execute** |
| [EVIDENCE-INDEX.md](quality/EVIDENCE-INDEX.md) | Index of milestone records, test evidence, architecture/security docs, screenshots and demo instructions | QA/documentation control record | **Current (P0.6); distinguishes implemented / reviewed / planned / deferred** |
| [COMMAND-CATALOGUE.md](setup/COMMAND-CATALOGUE.md) | Stable command catalogue with environments, risks and verification status | Operations/setup reference | Mixed `TESTED`/`UNVERIFIED`; statuses recorded per command |
| [CI.md](operations/CI.md) | GitHub Actions pipeline, local parity and limitations | CI operations reference | **CI verified on main; Protect main ruleset active** |
| [Local setup](setup/README.md) | Developer setup for the Windows host, Docker and local services | Setup guide | Current for the foundation and MVP 2 development workflow |
| [Database setup and roles](../infra/db/README.md) | Roles, migrations, RLS contract and database test switches | Database operator reference | Current; non-production scope |
| [RUNBOOK-001](operations/RUNBOOK-001-first-administrator-provisioning.md) | First-administrator ceremony | Operational runbook | Local/non-production; limitations recorded |
| [RUNBOOK-002](operations/RUNBOOK-002-legacy-account-reconciliation.md) | Legacy membership-to-account reconciliation | Operational runbook | Local/non-production; limitations recorded |
| [ADR-001](architecture/ADR-001-modular-monolith.md) | Modular monolith | Architecture decision | Accepted architecture direction |
| [ADR-002](architecture/ADR-002-verified-tenant-context-and-rbac.md) | Verified tenant context and RBAC | Architecture decision | Design direction; implementation boundaries still gated |
| [ADR-003](architecture/ADR-003-postgresql-and-migrations.md) | PostgreSQL and migrations | Architecture decision | Accepted architecture direction |
| [ADR-004](architecture/ADR-004-provider-boundaries-and-human-controlled-operations.md) | Provider boundaries and human-controlled operations | Architecture decision | Accepted architecture direction |
| [ADR-005](architecture/ADR-005-identity-provider-and-session-boundary.md) | Identity provider and session boundary | Architecture decision | Proposed boundary; provider not selected |
| [ADR-006](architecture/ADR-006-platform-control-plane.md) | Platform Control Plane | Architecture decision | Approved as R0.2 component; not implemented |
| [ADR-007](architecture/ADR-007-nginx-reverse-proxy.md) | Nginx reverse-proxy foundation | Architecture decision | Accepted direction; local foundation implemented; production TLS `NOT IMPLEMENTED` |
| [ADR-008](architecture/ADR-008-central-hosting-and-geographic-resilience.md) | Central hosting and geographic recovery | Architecture decision | Accepted direction; implementation `NOT IMPLEMENTED`; RTO/RPO `DECISION REQUIRED` |
| [ADR-009](architecture/ADR-009-customer-hosted-and-managed-support.md) | Customer-hosted/hybrid deployments and managed support | Architecture decision | Accepted direction; implementation `NOT IMPLEMENTED` |
| [Deployment architecture](deployment/DEPLOYMENT-ARCHITECTURE.md) | Environments, topology, configuration, tenancy and current status | Architecture reference | Design; local development subset implemented |
| [Geographic recovery](deployment/GEOGRAPHIC-RECOVERY.md) | Failover/failback, split-brain, backups and recovery criteria | Design record | `DESIGN ONLY` |
| [Customer-hosted and support](deployment/CUSTOMER-HOSTED-AND-SUPPORT.md) | Dedicated/on-premise/hybrid modes and governed support access | Design record | `DESIGN ONLY` |
| [Operational readiness](operations/OPERATIONAL-READINESS.md) | Statelessness, workers, storage, observability, secrets, backups | Operations reference | `PARTIAL`; production `NOT IMPLEMENTED` |
| [Foundation architecture](architecture/foundation-architecture.md) | Foundation design | Architecture reference | Release 0.1 baseline |
| [Identity and access architecture](architecture/identity-access-architecture.md) | Detailed identity/access design | Architecture reference | Design only where marked |
| [Platform Control Plane architecture](architecture/platform-control-plane-architecture.md) | Platform control plane design | Architecture reference | Design only; no code/schema |
| [Official system architecture](<architecture/UTS OpsPilot Official System Architecture.md>) | Long-term system architecture | Product architecture reference | Long-range guidance; not all implemented |

Archived material under [architecture/archive](architecture/archive) is
historical and not executable unless a later reviewed document explicitly says
otherwise. The archived
`0003_identity_control_plane.unapproved.sql` must not be applied.

## Environment vocabulary

Use these terms consistently:

- **Windows host** - the developer workstation shell (PowerShell 5.1).
- **WSL2 Ubuntu** - a Linux environment inside Windows, if used.
- **Ubuntu Server** - a standalone Linux host or CI runner.
- **Docker host** - the machine running the Docker engine and Compose services.
- **Application container** - a future web/API container; neither is currently
  defined in `compose.yaml`.
- **PostgreSQL client** - `psql` connecting to the database; it may run on the
  host, in WSL, or inside a container.

## Documentation contribution checklist

Before merging a documentation change, check whether it affects:

- [ ] API route, request/response schema, error code or authentication requirement.
- [ ] Database schema, role, grant, policy, migration or backup/recovery step.
- [ ] Permission name, role entitlement, tenant boundary or audit event.
- [ ] Environment variable, secret, origin, cookie or provider configuration.
- [ ] Local setup, CI, deployment, upgrade, rollback or operations procedure.
- [ ] Security control, threat model, residual risk or review evidence.
- [ ] Monitoring, alert, log, retention or incident procedure.
- [ ] User or administrator workflow, empty/error/denied state or accessibility.
- [ ] Test strategy, fixture, command, expected result or evidence artifact.

Then:

1. Update the affected document rather than creating a duplicate authority.
2. Add or update the index row above when adding a new authoritative document.
3. Add a stable command ID and verification status when adding a command.
4. Run the available documentation link check or manually verify relative links.
5. State what was **not** run and what remains `UNVERIFIED`/`BLOCKED`.
6. Do not commit credentials, evidence containing secrets or unsanitised logs.

## Known documentation gaps

These are open and must not be inferred as complete:

- Route-to-permission register covers foundation and MVP 2 API routes but is not independently reviewed.
- Browser E2E exists as committed, CI-verified evidence (`43 passed (1.9m)` in
  run `47622254409`, including 14 inventory tests across 13 IDs and
  `E2E-ERROR-002` database-outage recovery); reviewed screenshots exist under
  `docs/quality/evidence/s3.4/`, but no sanitized evidence-retention decision or
  QA acceptance exists.
- No independent Security, Database, Backend/API or QA approval of the current
  identity/session or Inventory Core implementation.
- No selected production identity provider, hosting topology/region, approved
  principal or backup destination, production retention period, or RPO/RTO. A
  forward-only migration runner and a disposable restore drill now exist, but no
  production deployment pipeline or off-site recovery is implemented.
- Inventory Core DB/API and UI are implemented and merged into `main`, but not independently reviewed.
- No background worker, object storage abstraction or central monitoring.
- No geographic failover/failback, customer-hosted/hybrid packaging or managed
  support capability.
- No platform control-plane schema, route, permission or test.

## MVP 2 - operational capabilities

`docs/product/NOTIFICATIONS-REPORTING.md` records MVP 2C notifications,
preferences, outbox and operational reporting. `docs/product/INTEGRATIONS-
AUTOMATION.md` records MVP 2D inbound/outbound webhook foundations and
bounded automation. Both increments, together with MVP 2A and 2B, are merged
into `main` by PR #8. The outbox is persisted, but outbound processing is
still API-triggered through `process-due`; a background worker remains MVP
3/4 follow-on work. Production email delivery is not verified.