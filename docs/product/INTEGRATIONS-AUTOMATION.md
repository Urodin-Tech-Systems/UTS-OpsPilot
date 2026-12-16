# MVP 2D — Integrations & Automation Foundations

Status: implemented and merged into `main` by PR #8 (merge `008a952`). Integrated CI run `49738163338` passed all four CI jobs. See also
`docs/quality/ROUTE-PERMISSION-REGISTER.md` (MVP 2D routes) and
`infra/db/README.md` (migrations 0017 / tenant schema 0005).

## What was built

- **Integration registry** (`integrations`): tenant-scoped inbound/outbound
  webhook integrations with name, description, type, status, config,
  secret hint, last success/failure and error code. Create shows the
  secret exactly once; it is never returned by list/get, logged, or
  stored in plaintext (inbound: SHA-256 hash; outbound signing secret:
  Fernet-encrypted with `OPSPILOT_INTEGRATION_KEY`). Create, update,
  enable/disable and secret rotation are audited.
- **Inbound webhooks** (`POST /api/v1/integrations/inbound`): bearer-token
  auth resolved server-side through the control-plane token index
  (`control.integration_token_index`, or the narrow
  `integration_token_lookup` SECURITY DEFINER function in shared mode).
  Optional HMAC signature (`X-OpsPilot-Signature` over
  `timestamp.body`) with ±5 min tolerance when supplied; token is always
  required. 32 KiB body limit, JSON content-type required,
  `monitoring.event` payloads normalised to a monitoring event +
  incident through existing services-store logic. Delivery rows record
  processed/duplicate/rejected; `(organisation, integration, dedupe_key)`
  uniqueness makes replays idempotent. This route is deliberately NOT
  exposed through the browser proxy.
- **Outbound webhooks**: transactional outbox rows enqueued inside the
  originating operation (`emit_ops_event`, wired into incident lifecycle
  and monitoring severity escalation). Delivery is signed
  (HMAC over timestamp+body, delivery-id/timestamp/event headers),
  bounded retries (30s doubling to 1h, `max_attempts`), redirects
  rejected, and history/retry/process-due exposed in the API and UI.
  Destinations are SSRF-validated at configuration and again at delivery
  (HTTPS only by default; loopback/private/link-local/reserved rejected;
  mixed DNS answers rejected). Residual risk: DNS is resolved for
  validation and again by the HTTP client (rebinding TOCTOU) — accepted
  and documented, not hidden.
- **Event model**: `incident.created/acknowledged/assigned/
  severity_changed/resolved/reopened/closed`, `service.health_changed`,
  `integration.event`, `monitoring.event`. Unsupported types are recorded
  as rejected deliveries, never converted into actions.
- **Automation rules** (`automation_rules`/`automation_executions`):
  trigger + optional `severity_in`/`service_id` conditions + one allowed
  action (`create_incident` or `notify_admins` via the existing
  notification service). Executions are unique per
  (organisation, rule, dedupe_key); automation-sourced events never
  re-trigger rules. No arbitrary code, shell, SQL or unrestricted HTTP.

## Permissions

`integrations.read`/`integrations.write` and
`automations.read`/`automations.write`: owner/admin/member may read and
write; viewer may read. Enforced server-side on every route.

## Honest limitations

- No third-party product integrations exist; only generic webhook
  foundations. No marketplace, workflow engine, or AI actions.
- Outbound delivery runs when an authorised user invokes process-due
  (or a future scheduler); there is no background worker yet. This is
  an API-driven processing model: deliveries only progress when
  process-due is invoked, so unattended/timely production delivery must
  not be claimed for MVP 2. MVP 3 or MVP 4 must add a scheduled worker
  that periodically claims due deliveries, honours bounded backoff and
  records attempts/outcomes without user invocation.
- DNS-rebinding TOCTOU residual risk as noted above.
- Database integration and browser E2E suites run in CI against
  disposable PostgreSQL; local verification covered unit, lint,
  typecheck and frontend unit suites (see EVIDENCE-INDEX).
