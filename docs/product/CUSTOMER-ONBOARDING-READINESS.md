# Customer onboarding and operational readiness (MVP 3.5)

- **Status:** IMPLEMENTED / LOCAL EVIDENCE; independent review and CI verification pending.
- **Date:** 2026-12-17.
- **Scope:** In-product onboarding checklist, computed readiness and the
  persisted completion acknowledgement for one organisation workspace.
- **Non-goals:** Billing, guided product tours, external customer success
  automation, and automatic production remediation. No external status page or
  analytics integration is included.

## Behaviour

Readiness is always computed from the tenant's current persisted
configuration, not cached or caller-supplied. The checklist has five required
steps and two recommended steps:

| Step | Required | Complete when |
|---|---|---|
| Workspace profile | Yes | Organisation is active with a non-empty name and slug. |
| Team and ownership | Yes | At least one active member and at least one active owner or administrator exist. |
| Initial service | Yes | At least one active service exists. |
| Monitoring source | Yes | At least one active monitoring source is linked to an active service. |
| Email delivery | Yes | An enabled routing policy can resolve to a verified provider or permitted platform fallback, or (with no unusable policy) a verified provider or configured platform email exists. |
| Integrations | No | At least one enabled integration exists. |
| Scheduled reports | No | At least one enabled scheduled report exists. |

Email readiness follows delivery resolution semantics: a provider counts only
when its status is `verified`. Disabled routing policies are ignored. An
enabled policy is unusable when neither its primary nor fallback provider is
verified and it is not `platform_if_available` with platform email configured.

When an active service is missing, the monitoring step is blocked with an
explicit reason. A pending step with no management permission hides its action
label and path server-side; the API returns permission-filtered `can_action`,
`action_label` and `action_path` fields. The frontend gates action links on the
returned step permission flag, not on a role-name guess.

## State and persistence

The API derives the state from current facts and the persisted acknowledgement:

- `not_started`: no required step is complete and no completion is recorded.
- `in_progress`: some required steps are complete and the workspace is not ready.
- `ready`: all required steps are complete and no completion is recorded.
- `complete`: completion is recorded and all required steps remain complete.
- `needs_attention`: completion is recorded but a required step has since
  regressed (`completion_stale=true`).

Completion and reopening require `organisation.manage` (currently the owner
role). Every actual transition writes one audit event
(`onboarding.completed` or `onboarding.reopened`) in the same transaction as
the write to `organisation_onboarding`; repeated no-op requests do not add an
audit row. Completion stores the completing member and timestamp, and a later
configuration regression does not silently erase that history.

Migration `0023_onboarding_readiness` creates `organisation_onboarding` with a
primary key on `organisation_id`, composite foreign keys to the organisation
and completing member, a completion-shape check, forced row-level security and
SELECT/INSERT/UPDATE grants for `opspilot_app` (no DELETE grant). The tenant
schema mirror `tenant_schema_0011_onboarding_readiness` keeps per-tenant
provisioning in parity; tenant provisioning copies existing rows using
`organisation_id` as the conflict target.

## API and proxy

| Method | Route | Permission |
|---|---|---|
| GET | `/api/v1/organisations/{organisation_id}/onboarding` | `organisation.read` |
| POST | `/api/v1/organisations/{organisation_id}/onboarding/complete` | `organisation.manage` |
| POST | `/api/v1/organisations/{organisation_id}/onboarding/reopen` | `organisation.manage` |

Unsafe methods require the existing Origin and session-bound CSRF checks.
Incomplete completion attempts return `409 ONBOARDING_NOT_READY`. Responses
use `Cache-Control: no-store`. The browser reaches only the three documented
shapes through the Next.js same-origin proxy allowlist, which rejects
lookalike suffixes and invalid tenant selectors.

The web page `/organisations/{organisation_id}/onboarding` displays progress,
per-step detail and reachable configuration links, with a mobile stack for
step headers and actions. Workspace navigation links to it from inventory,
services, incidents, members, email, integrations, notifications, reports and
audit pages.

## Verification

- Backend contract/domain tests: `apps/api/tests/test_onboarding.py` (auth,
  permission matrix, CSRF/Origin, completion/reopen, state mapping, action
  filtering, readiness rules and email routing behavior).
- Frontend unit tests: `apps/web/src/lib/onboarding.unit.spec.ts` and the proxy
  allowlist cases in `apps/web/src/app/api/v1/[...path]/route.unit.spec.ts`.
- Browser E2E: `apps/web/e2e/onboarding.spec.ts` (owner checklist/navigation
  and viewer read-only view).
- Opt-in PostgreSQL integration: `tests/test_onboarding_database.py` (readiness
  facts, idempotent completion/reopen, audit rows, stale state, owner-only
  mutation, routing policy readiness), plus onboarding RLS assertions in
  `tests/test_database_rls.py`.
- CI enables `RUN_MVP35_DATABASE_INTEGRATION=1` and runs the onboarding database
  suite in the no-skips database job.
