# Security model and current limitations

Security is part of the product boundary, not a badge. This page summarises the controls implemented in the MVP 3 code and identifies what has not yet been independently reviewed or proven in production.

## Identity and sessions

- OIDC Authorization Code flow with PKCE.
- Discovery, issuer, audience, nonce, state, signature and expiry validation.
- FastAPI establishes and validates the OpsPilot application session.
- Sessions are opaque, stored server-side, expire, rotate and can be revoked.
- Unsafe requests use the existing CSRF and Origin checks.
- Keycloak was used for a real login acceptance exercise. That is not an independent identity/security audit.

## Tenant isolation and permissions

- Tenant identity is derived from the verified application session and active membership.
- API permissions are enforced server-side.
- In production mode, each tenant has a separate PostgreSQL database and tenant-specific LOGIN role.
- Forced row-level security provides defence in depth inside tenant databases.
- Shared-GUC tenancy is limited to non-production/demo mode and is rejected by production settings.
- The API process still has access to the tenant connection credentials configured for it. Per-tenant databases reduce a database-level compromise's blast radius; they do not protect against a fully compromised application process or database superuser.

## Secrets and providers

- Provider credentials are not returned to the browser.
- Tenant provider credentials use the application's encrypted credential handling.
- Platform SMTP secrets are supplied through private environment configuration to API and worker processes.
- Never commit local `.env` files, API keys, SMTP passwords, OIDC secrets, tokens or unredacted logs.
- A live SMTP test confirmed delivery using a shared Brevo sender domain. Production requires a sender domain controlled by UTS or the deploying organisation and verified with SPF, DKIM and DMARC.

## Operational safety

- Webhook delivery validates destinations and revalidates network targets; a DNS-rebinding time-of-check/time-of-use residual remains documented.
- Worker delivery is at-least-once. Receivers must deduplicate deliveries.
- Automation is deliberately bounded. OpsPilot does not offer unrestricted remote shell or autonomous production remediation.
- Monitoring ingestion is authenticated and idempotent. A real production collector remains to be selected and tested.

## Outstanding security work

- Independent security, database and backend/API reviews remain outstanding.
- Production infrastructure, secret manager, central observability and recovery controls are not qualified.
- The deployment threat model and customer operational model need review before production.
- Documented residual risks must be revisited as hosting and monitoring choices are made.

Historical security review packages and SEC-001 records remain under this directory and `docs/quality/`. They describe the scope and evidence available at their recorded dates; they are not current security approvals.
