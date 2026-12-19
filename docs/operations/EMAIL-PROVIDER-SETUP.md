# Transactional email provider setup

OpsPilot supports tenant-managed email providers and an optional platform-managed sender. The current free-provider integrations are **Brevo** and **Resend**. They use the existing encrypted credential store, category routing, outbox, retry and worker pipeline; they do not create a second email system.

## Free-plan starting points

| Provider | Published free-plan allowance (check provider before use) | Notes |
|---|---:|---|
| [Brevo](https://www.brevo.com/pricing/) | 300 emails/day | Transactional email is included; free-plan messages carry Brevo branding. |
| [Resend](https://resend.com/pricing) | 3,000 emails/month, capped at 100/day | Free plan supports a small number of verified sending domains; retention and account limits apply. |

These are provider-side plan limits, not an OpsPilot service-level guarantee. Providers can change quotas, restrict new accounts, require review, or suspend sending. A successful API request means the provider accepted the message; it does not guarantee inbox placement. OpsPilot classifies provider throttling responses and schedules retry through the existing outbox/worker. Do not treat a free tier as a dependable channel for high-volume or critical customer communications.

## Before enabling a provider

1. Create a provider account using an organisation-controlled email address.
2. Add a sending domain that the organisation controls. Avoid using a personal mailbox or an address whose domain cannot be administered.
3. Publish the exact SPF and DKIM records supplied by the provider. Configure DMARC for the domain and verify DNS propagation. Do not invent or copy DNS values from another domain.
4. Verify the domain and sender in the provider dashboard. Send only to an explicitly approved test recipient during acceptance.
5. Create an API key with the minimum permissions needed for transactional sending and verification. Keep it in a secret manager or protected local environment file. Never paste it into chat, GitHub issues, source code, test output or logs.
6. Configure the exact sender address in OpsPilot and use the provider verification action. Brevo verification checks the account key, the sender domain's `verified` and `authenticated` flags, and the sender's active status. Resend verification checks that the exact sender domain is `verified` and has sending enabled. Fix any DNS or sender issue in the provider account before retrying.
7. After provider verification succeeds, perform a controlled test send and confirm receipt at the approved mailbox.

## Platform-managed provider

A single platform-managed sender can use SMTP, Brevo API, Resend, or another supported adapter. The API **and background worker must receive the same provider settings**. For a Brevo SMTP relay, use a private environment file or secret manager:

```dotenv
EMAIL_PLATFORM_PROVIDER=smtp
EMAIL_PLATFORM_SENDER_ADDRESS=notifications@your-verified-domain.example
EMAIL_PLATFORM_SENDER_NAME=UTS OpsPilot
EMAIL_PLATFORM_TIMEOUT_SECONDS=30
SMTP_HOST=smtp-relay.brevo.com
SMTP_PORT=587
SMTP_USERNAME=<Brevo-SMTP-login>
SMTP_PASSWORD=<Brevo-SMTP-key>
```

For Brevo API, use `EMAIL_PLATFORM_PROVIDER=brevo` and `EMAIL_PLATFORM_BREVO_API_KEY`. For Resend, use `EMAIL_PLATFORM_PROVIDER=resend` and `EMAIL_PLATFORM_RESEND_API_KEY`. Provider selection is explicit; there is no automatic switch between these credentials. The SMTP adapter uses STARTTLS on port 587 and verifies SMTP authentication without sending a message. A successful SMTP verification does **not** prove that the sender address is approved or that a message reaches an inbox.

For this repository's local Compose demo, keep real provider credentials in a separate ignored `.env.email` file and load it after `.env.demo`:

```powershell
docker compose --env-file .env.demo --env-file .env.email --profile demo up -d --build api worker
```

The Compose API and worker services receive the same variables. Use this only for controlled local acceptance with synthetic OpsPilot data and an explicitly approved test recipient. Do not expose the demo stack publicly. For a deployed environment, inject the secrets through its secret manager and use a sender domain the organisation controls; a personal Gmail sender is not suitable for production/pilot delivery. Restart both API and worker after changing provider configuration.

For Brevo API, provider verification additionally checks the account, authenticated sender domain, and active sender identity. For Resend, verification checks that the exact sender domain is verified and sending is enabled. The application must report the platform provider as available before onboarding can count platform-managed email as ready.

## Tenant-managed provider

An organisation owner with email-management permission can add Brevo or Resend from **Organisation ? Email**. Use the provider's API key as the credential `api_key`; no additional provider-specific config is currently required. Credentials are encrypted at rest and are never returned by the API. Verify the provider before selecting it in category routing.

Configure the relevant message-category routing policy explicitly. Select a verified primary provider and, if needed, a verified fallback with a deliberate fallback policy. OpsPilot does not silently switch senders. Review delivery history and worker queue state after the controlled send.

## Operational safeguards

- Keep API keys out of browser storage, repository files, logs and screenshots.
- Use a verified domain and a real sender address; `.invalid` addresses are only for tests.
- Use an explicit, approved test recipient. Do not run bulk tests against staff or customer lists.
- Respect the provider's daily/monthly quota and any account-specific rate limits. A 429 response is throttled and retried according to the outbox policy; retries do not increase the provider's quota.
- Keep the platform provider disabled until the secret, sender and DNS setup are complete. Missing provider configuration must remain visible as unavailable, not be treated as success.
- Keycloak remains the authentication authority. Email adapters do not implement a competing password-reset or account-verification system.
- Free-plan availability and limits must be rechecked at the time of deployment: [Brevo pricing](https://www.brevo.com/pricing/), [Resend pricing](https://resend.com/pricing/). API references: [Brevo transactional send](https://developers.brevo.com/docs/send-a-transactional-email), [Resend send email](https://resend.com/docs/api-reference/emails/send-email).

## Current acceptance status

The Brevo and Resend adapters have deterministic transport tests, including sender-domain and sender-identity verification, and are integrated into provider validation and routing. The shared and tenant PostgreSQL enum migrations are `0024_email_provider_types.sql` and `tenant_schema_0012_email_provider_types.sql`. No live credentials are stored in this repository. Real-provider verification, delivery, sender-domain authentication and inbox receipt remain **not tested** until an account owner configures a real key and approved sender/recipient.
