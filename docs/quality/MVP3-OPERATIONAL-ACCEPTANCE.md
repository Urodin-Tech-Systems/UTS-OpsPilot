# MVP 3 - Integrated Operational Acceptance

- **Execution date:** 17 December 2026
- **Environment:** Local Windows 11 / Docker Desktop; disposable PostgreSQL 16, deterministic OIDC/API stack and synthetic test identities/records.
- **Result:** **LOCAL INTEGRATED AUTOMATED ACCEPTANCE PASSED; REAL-PROVIDER DELIVERY BLOCKED.**
- **Release status:** Not production-approved; no deployment performed.

## Acceptance evidence

| Area | Result | Evidence / boundary |
|---|---:|---|
| Shared database migrations | **24 / 24 applied** | Applied from an empty disposable PostgreSQL 16 database; ledger checked through `0024_email_provider_types`. The existing E2E database also passed the migration `--check`. |
| Tenant schema provisioning | **Passed** | Tenant-isolation integration provisioned separate tenant databases and applied tenant upgrades through `tenant_schema_0012_email_provider_types`. |
| Backend/API suite | **439 passed** | `pytest apps/api/tests -q`; five upstream Starlette/httpx deprecation warnings, no test failures. |
| PostgreSQL integration suites | **102 passed** | RLS, identity, inventory, services, incidents, MVP2C, MVP2D, integrated MVP2, worker, email pipeline, onboarding and tenant isolation; no skips. |
| Browser E2E | **78 passed, 7 skipped** | Full configured Playwright suite against the disposable integrated stack; zero failures and no retries. Skips are the existing demo/member/transfer-gated cases. Includes monitoring-to-incident-to-notification/reporting/integration flow and database outage/recovery. |
| Onboarding browser lifecycle | **9 passed** | Five lifecycle tests plus four UI-driven tests: readiness steps/navigation, actual service monitoring-source setup, provider setup, completion, persisted state, idempotency, stale readiness, reopening, audit, viewer/member restrictions and cross-tenant denial. |
| Targeted browser regression after sender-verification hardening | **11 passed** | Re-ran all onboarding lifecycle and email-administration specs after the final adapter/UI changes. |
| Email provider administration E2E | **Passed** | Existing provider/scheduled-report flow plus Brevo and Resend API-key provider creation and secret-redaction checks. Synthetic keys only. |
| Frontend unit tests | **97 passed** | `npm run test:unit`. |
| TypeScript / ESLint | **Passed** | `npm run typecheck`; `npm run lint`. |
| Ruff | **Passed** | Full `ruff check apps/api tests`. |
| Production frontend build | **Passed** | `npm run build`; onboarding and email-administration routes included. Next.js emitted a non-blocking multiple-lockfile workspace-root warning. |
| Brevo / Resend adapter and API tests | **35 passed** | Deterministic transport tests for send payloads, authentication headers, provider verification endpoints, registry/config validation, error classification and API behaviour. No external provider calls. |
| Nginx reverse-proxy gate | **1 passed** | Dedicated disposable stack; authenticated write through Nginx, TLS/HTTP redirect, security headers, request correlation, query-string redaction, OIDC rate limiting and fail-closed invalid-origin configuration. No skips. |
| GitHub PR CI on final implementation commit | **4 / 4 jobs passed** | [Run #50121459855](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/50121459855) on `d925403`: backend, frontend, browser E2E and Nginx E2E. |
| Backup / restore drill | **Passed** | PostgreSQL 16 `pg_dump` / `pg_restore` into a disposable scratch database; verified all 24 migration entries, sampled table counts, RLS summary, forced RLS and OIDC function catalog; scratch database removed. This is not off-site/PITR or RPO/RTO proof. |
| Persistent demo health | **Passed** | `https://localhost:8443/api/v1/health/ready` returned `{"status":"ready","database":"available"}` after testing. Demo database and Docker volumes were not reset or deleted. |

## Implemented and verified

- Brevo transactional delivery uses the documented `api-key` header and `/v3/smtp/email` endpoint. Verification checks the API account, the exact sender domain's `verified` and `authenticated` states, and that the exact sender address is active.
- Resend delivery uses Bearer authentication and `/emails`. Verification checks that the exact sender domain is listed as `verified` and that its sending capability is enabled.
- `EmailStore.verify_provider` supplies the persisted sender address to the adapter, so a valid API key cannot by itself mark an unverified sender/domain ready.
- Both provider types are wired through the enum, API request validation, adapter registry, tenant provider allowlist, credential validation, platform-provider configuration and email administration UI. Verification failures now have actionable administrator-facing messages.
- Shared migration `0024_email_provider_types.sql` and tenant migration `tenant_schema_0012_email_provider_types.sql` add both enum values. Tenant provisioning applies the tenant migration in order.
- Provider HTTP 429 responses are classified as retryable throttling and preserve `Retry-After` for the existing retry pipeline. Provider-enforced quotas remain authoritative; this run did not load-test free-tier limits.
- Frontend verification errors explain missing/unverified domains, disabled sending and inactive Brevo senders rather than displaying only raw error codes.
- Onboarding browser tests exercise the actual workspace setup screens and the persisted completion/reopen lifecycle. Test fixture reset clears email, scheduled-report and worker records so state does not leak between specs.
- Operator setup instructions and example environment settings are in [Transactional email provider setup](../operations/EMAIL-PROVIDER-SETUP.md).

## External and operational items not tested

1. **Real Brevo/Resend delivery - BLOCKED.** No provider credentials were configured in the local `.env` or process environment. No live API request or email was sent.
2. **Sender-domain authentication - NOT TESTED.** SPF, DKIM and DMARC records must be published and verified for a domain controlled by the account owner.
3. **Inbox placement and recipient acceptance - NOT TESTED.** A successful provider API response alone does not prove delivery to an inbox.
4. **Free-tier quota endurance - NOT TESTED.** Adapter 429/`Retry-After` behaviour is covered deterministically, but provider account quotas and daily/monthly limits were not load-tested.
5. **Long-duration worker soak / production-scale concurrency - NOT TESTED.** Database tests cover worker claims, leases, retries, persistence and recovery paths, but do not establish production throughput or endurance.
6. **Off-site backup, PITR, RPO/RTO - NOT TESTED.** The local logical backup/restore drill is limited to schema/data restoration in the same disposable PostgreSQL cluster.
7. **Independent security reviews and formal release sign-off - NOT COMPLETED.** G-13/G-14/G-15 and G-16 remain separate release gates.

## Environment safety and cleanup

- Migration, tenant-isolation, backup/restore, browser and Nginx tests used disposable PostgreSQL/test resources and synthetic data.
- The Nginx-specific containers and network were removed by the gate script. The backup/restore scratch database was removed. The pre-existing disposable `opspilot-e2e-api` and `opspilot-e2e-db` harness containers were left running for reuse; they are separate from the persistent demo stack.
- The existing persistent OpsPilot demo stack remained running and healthy. Its database and Docker volumes were not reset, deleted or modified. AgriFlow and MOVA services were not modified.
- The original local-only Nginx development certificate and key were restored after the Nginx test.
- Existing untracked user files were preserved; no scratch scripts or output files were staged as part of this acceptance work.
- No provider credentials were added to the repository.
- No merge or deployment was performed.

## Acceptance decision

**Local implementation and integrated automated acceptance: PASS.** The MVP 3 feature set is sufficiently integrated for controlled pilot preparation, subject to the external provider and release gates above.

**Production email readiness: BLOCKED.** It becomes testable after the account owner supplies a Brevo or Resend API key through a protected secret channel, verifies a sender domain, and approves a test recipient. The key must not be committed or pasted into source control or logs.

**Production release: NOT APPROVED.** Do not represent this local acceptance report as proof of live transactional email delivery, production hosting readiness, independent security review or production-scale endurance.
