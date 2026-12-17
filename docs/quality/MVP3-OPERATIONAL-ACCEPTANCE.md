# MVP 3 ? Integrated Operational Acceptance

**Execution date:** 17 December 2026
**Environment:** Local Windows 11 / Docker Desktop; disposable PostgreSQL 16 and OIDC/API test stack; synthetic test identities and records
**Result:** **LOCAL INTEGRATED ACCEPTANCE PASSED, WITH REAL-PROVIDER DELIVERY BLOCKED**
**Release status:** Not production-approved; no deployment performed.

## Acceptance evidence

| Area | Result | Evidence / boundary |
|---|---:|---|
| Shared database migrations | **24 / 24 applied** | Fresh disposable PostgreSQL 16 database; migration ledger verified through `0024_email_provider_types`. |
| Tenant schema provisioning | **Passed** | Tenant-isolation integration provisions separate tenant databases and applies schema upgrades through `tenant_schema_0012_email_provider_types`. |
| Backend/API suite | **434 passed** | `pytest apps/api/tests -q`; 5 upstream Starlette/httpx deprecation warnings, no test failures. |
| PostgreSQL integration suites | **102 passed** | RLS, identity, inventory, services, incidents, MVP2C, MVP2D, integrated MVP2, worker, email pipeline, onboarding and tenant isolation. |
| Browser E2E | **75 passed, 8 skipped** | Full configured Playwright suite against the disposable integrated stack; no failures. Includes monitoring?incident?notifications/reporting/integrations and database outage/recovery. |
| Onboarding browser lifecycle | **7 passed** | Owner completion, reload persistence, idempotent completion, reopen, stale readiness, admin/viewer permissions, no-membership and cross-tenant denial. |
| Frontend unit tests | **95 passed** | `npm run test:unit`. |
| TypeScript / ESLint | **Passed** | `npm run typecheck`; `npm run lint`. |
| Ruff | **Passed** | `ruff check apps/api tests`. |
| Production frontend build | **Passed** | `npm run build`; onboarding route included. Next.js emitted a non-blocking multiple-lockfile workspace-root warning. |
| Brevo / Resend adapters | **20 focused tests passed** | Deterministic HTTP transport; send payloads, auth headers, provider verification endpoints, provider registry/config validation and retryable 429 handling with `Retry-After`. No network calls. |
| Backup / restore drill | **Passed** | PostgreSQL 16 `pg_dump` / `pg_restore` into disposable scratch DB; verified all 24 migration entries, sampled table counts, RLS summary, forced RLS and OIDC function catalog; scratch DB removed. This is not off-site/PITR or RPO/RTO proof. |

## Implemented and verified

- Brevo transactional adapter uses the Brevo `api-key` header and transactional email endpoint. Provider verification uses the account endpoint.
- Resend adapter uses Bearer authentication and the email send endpoint. Provider verification checks the domains endpoint.
- Both provider types are wired through the provider enum, API request validation, adapter registry, tenant provider allowlist, credential validation and platform-provider environment configuration.
- Shared migration `0024_email_provider_types.sql` and tenant schema migration `tenant_schema_0012_email_provider_types.sql` add both enum values. Tenant provisioning applies the new tenant migration in order.
- Provider 429 responses are classified as retryable throttling and preserve the provider `Retry-After` value for the existing retry pipeline.
- Onboarding browser tests now exercise the actual completion/reopen lifecycle and audit idempotency. Test fixture reset clears email, scheduled-report and worker records so state does not leak between specs.
- The ready-state message now tells non-owner roles that an organisation owner must perform the completion action.
- Operator setup instructions and example environment settings are in [Transactional email provider setup](../operations/EMAIL-PROVIDER-SETUP.md).

## External and operational items not tested

1. **Real Brevo/Resend delivery ? NOT TESTED.** No provider credentials were available to this run. No live API request or email was sent.
2. **Sender-domain authentication ? NOT TESTED.** SPF, DKIM and DMARC records must be published and verified for a domain controlled by the account owner.
3. **Inbox placement and recipient acceptance ? NOT TESTED.** A successful provider API response alone does not prove delivery to an inbox.
4. **Production free-tier quotas ? NOT load-tested.** Brevo/Resend published free-plan quotas can change and account-level restrictions may apply. Providers enforce their own limits; 429 handling is covered by deterministic tests.
5. **Long-duration worker soak / production-scale concurrency ? NOT TESTED.** Database tests cover worker delivery claims, leases, retry paths and persistence, but do not establish production throughput or endurance.
6. **Off-site backup, PITR, RPO/RTO ? NOT TESTED.** The local logical backup/restore drill is limited to schema/data restoration in the same disposable PostgreSQL cluster.
7. **Independent security reviews and formal release sign-off ? NOT COMPLETED.** G-13/G-14/G-15 and G-16 remain separate release gates.

## Environment safety and cleanup

- All migration, tenant-isolation, backup/restore and browser tests used disposable PostgreSQL/test resources and synthetic data.
- The disposable E2E containers, network and restore-drill database were removed after testing.
- The existing persistent OpsPilot demo stack remained running and healthy; its database and Docker volumes were not reset or deleted.
- Existing untracked user files were preserved.
- No provider credentials were added to the repository.
- No merge or deployment was performed.

## Acceptance decision

**Local implementation and integrated automated acceptance: PASS.** The MVP 3 feature set is sufficiently integrated for controlled pilot preparation, subject to the external provider and release gates above.

**Production email readiness: BLOCKED.** It becomes testable only after the account owner supplies Brevo or Resend credentials through a protected secret channel, verifies a sender domain, and approves a test recipient.

**Production release: NOT APPROVED.** Do not represent this local acceptance report as proof of live transactional email delivery, production hosting readiness, independent security review or production-scale endurance.
