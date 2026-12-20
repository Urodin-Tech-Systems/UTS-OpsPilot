# Email provider setup

OpsPilot sends transactional email through its existing provider, routing, outbox and worker pipeline. It supports tenant-managed provider configuration and an optional platform-managed sender. Do not build a separate mail path around the application.

## Supported provider paths

- **SMTP:** generic authenticated SMTP, including Brevo SMTP.
- **Brevo API:** provider API adapter.
- **Resend API:** provider API adapter.
- **Other provider adapters:** SendGrid, Mailgun and SES where configured and supported by the current provider registry.
- **Platform provider:** centrally configured SMTP provider shared by API and worker processes.

Provider free-plan limits change. Check the provider's current plan, account restrictions and sending policies before relying on a quota. Free tiers are useful for development and controlled pilot tests, not a delivery guarantee.

## Platform SMTP configuration

The API and worker must receive the same platform email settings:

- `EMAIL_PLATFORM_PROVIDER`
- `EMAIL_PLATFORM_SENDER_ADDRESS`
- `EMAIL_PLATFORM_SENDER_NAME`
- `EMAIL_PLATFORM_REPLY_TO_ADDRESS`
- `EMAIL_PLATFORM_TIMEOUT_SECONDS`
- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_FROM`
- `SMTP_USERNAME`
- `SMTP_PASSWORD`

Supply secrets through a private ignored environment file or an approved secret manager. The local `.env.email` file used for development is not part of the repository and must remain untracked. Do not paste credentials into GitHub, documentation, logs or screenshots.

## Sender and DNS

For customer-facing delivery, use a domain controlled by UTS or the deploying organisation. Complete the provider's sender/domain verification and publish the required SPF and DKIM records. Configure DMARC with an intentional policy and reporting address. Successful SMTP authentication does not make a sender address legitimate or deliverable.

The MVP 3 controlled test used Brevo's shared sender domain and confirmed receipt. That test does not verify a UTS-owned sender domain.

## Safe test procedure

1. Use a provider account and sender the organisation is authorised to use.
2. Select one recipient who has explicitly agreed to receive the test.
3. Check provider verification and routing category before sending.
4. Send one clearly labelled test message through the intended OpsPilot path.
5. Record provider acceptance/message identifier without exposing secrets.
6. Confirm inbox receipt separately; record spam/junk placement if relevant.
7. Inspect the OpsPilot delivery record and worker outcome.
8. Stop if the provider rejects the sender, recipient or message; do not retry blindly.

A successful SMTP connection proves only that the relay can be reached and authenticated. SMTP DATA acceptance proves the provider accepted the message for processing. Inbox receipt is a separate check.

## Routing and fallback

Email categories are routed explicitly. Configure primary and fallback providers intentionally. OpsPilot must not silently change the sender. A fallback policy must be visible and documented; if no permitted provider is available, the delivery should remain failed/queued according to policy rather than pretending to have sent.

Keycloak remains the authentication authority. Email delivery does not create a competing password-reset or account-verification system.

## MVP 3 verification and remaining work

- Platform SMTP configuration resolved successfully in OpsPilot.
- SMTP authentication and a controlled live message through the platform adapter passed.
- The provider accepted the message and receipt was confirmed in the receiving Gmail inbox.
- Automated tests cover adapters, provider routing, outbox, retries and worker behaviour.
- A live message through the complete outbox-to-worker pipeline was not separately verified.
- A UTS-controlled production sender domain and SPF/DKIM/DMARC are not yet configured in this repository.
- API credentials found in local MOVA/AgriFlow environments were not used as proof of API-provider access; local SMTP was the verified route.

See the [MVP 3 acceptance report](../quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md).
