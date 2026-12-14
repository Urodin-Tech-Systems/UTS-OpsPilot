# SEC-001 adversarial test plan

- **Date:** 2026-12-14
- **Status:** PoC executed (isolated); full plan is the acceptance suite for the future Option D implementation (not yet built).
- **Evidence:** [PoC output](evidence/sec001/sec001-poc-output.txt) — 9/9 PASS on disposable postgres:16-alpine, synthetic tenants A/B, 2026-12-14. Script: scripts/security/sec001_poc.py. Demo DB/volumes never used.

## Scenario matrix

| ID | Scenario | Expected (target design) | PoC result |
|---|---|---|---|
| AT-01 | Ordinary tenant user via API | Own tenant only (app authorisation) | N/A (app unchanged) |
| AT-02 | SQLi under current opspilot_app | Today cross-tenant (vulnerability proven); target: no shared data credential | Baseline proven |
| AT-03 | Arbitrary SQL under tenant A credential | Tenant A data only | PASS |
| AT-04 | GUC rewrite app.tenant_id=B under A | Inert | PASS |
| AT-05 | SET ROLE to tenant B role | Denied | PASS |
| AT-06 | A login to B database | FATAL permission denied at connect | PASS |
| AT-07 | Connection-pool reuse across transactions | Cannot change database; state cleared | PASS (single-connection reuse) |
| AT-08 | Suspended tenant (NOLOGIN) | Connection denied | PASS |
| AT-09 | Revoked membership, valid session | Control-plane check denies routing before DB connect | NOT IN POC — app test required at Stage 3 |
| AT-10 | Cross-tenant ID substitution in API | Authorisation denies | Existing suites; retest at Stage 3 |
| AT-11 | Compromised FastAPI process | Not containable by DB design; mitigations staged | LIMITATION (stated) |
| AT-12 | DBA/superuser/owner abuse | Not contained by RLS or tenant DBs | LIMITATION (explicit) |

## Full-suite requirements before production

Per-tenant pool exhaustion; concurrent cross-tenant transactions; credential rotation mid-flight; suspend during active sessions; migration fan-out failure isolation; backup/restore of one tenant without others; audit-chain integrity after migration. Each needs a disposable environment and recorded evidence; none is claimed done.
