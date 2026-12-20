# Customer onboarding and operational readiness

**Status:** Implemented and merged in MVP 3.
**Purpose:** Help an organisation administrator see whether the workspace has the minimum configuration needed to start using OpsPilot operationally.

## What it checks

Readiness is computed from current persisted organisation configuration. It is not a checklist that a user can mark green without completing the underlying setup.

| Step | Required | Readiness condition |
|---|---:|---|
| Workspace profile | Yes | Active organisation with a valid name and slug |
| Team and ownership | Yes | Active membership and an active owner or administrator |
| Initial service | Yes | At least one active service |
| Monitoring source | Yes | Active source linked to an active service |
| Email delivery | Yes | A verified provider or permitted configured platform route is available |
| Integrations | Recommended | At least one enabled integration |
| Scheduled reports | Recommended | At least one enabled scheduled report |

The API filters action links and labels according to the current user's permissions. A user who can view readiness is not automatically allowed to change organisation configuration or mark onboarding complete.

## Completion and audit

The owner can record a completion acknowledgement only when all required steps are ready. Completion and reopening are persisted and audited. If a required configuration later regresses, the previous acknowledgement remains in history and the state changes to `needs_attention`; the application does not silently erase the record.

The API routes are:

| Method | Route | Permission |
|---|---|---|
| GET | `/api/v1/organisations/{organisation_id}/onboarding` | `organisation.read` |
| POST | `/api/v1/organisations/{organisation_id}/onboarding/complete` | `organisation.manage` |
| POST | `/api/v1/organisations/{organisation_id}/onboarding/reopen` | `organisation.manage` |

Unsafe requests use the existing CSRF and Origin checks. Incomplete completion attempts return `409 ONBOARDING_NOT_READY`.

## Database

Shared migration `0023_onboarding_readiness.sql` creates the persisted acknowledgement table. Tenant schema migration `tenant_schema_0011_onboarding_readiness.sql` keeps tenant databases aligned. Migration `0024_email_provider_types.sql` and tenant schema `0012_email_provider_types.sql` add the provider types used by email administration.

## Verification

Backend, database, frontend and browser tests cover readiness rules, permission filtering, completion/reopen behaviour, audit records, proxy allowlisting and the onboarding workspace. See the [MVP 3 acceptance report](../quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md) for recorded totals and limits.
