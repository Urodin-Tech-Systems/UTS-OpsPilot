# MVP 2C — Notifications & Operational Reporting

Status: implemented and merged into `main` by PR #8 (merge `008a952`). Integrated CI run `49738163338` passed all four CI jobs.
In-app notifications are the working delivery channel for this increment.

## 1. Notification triggers

Notifications are generated inside the per-tenant database from lifecycle
operations (same transaction as the change), never from caller-supplied input:

| Event | Recipients |
| --- | --- |
| Incident created | Owner(s) and administrator(s) |
| Incident acknowledged | Creator and assignee |
| Incident assigned / reassigned | New assignee |
| Incident severity escalated | Owner(s)/administrator(s) |
| Incident resolved | Creator and assignee |
| Incident reopened | Creator and assignee |
| Incident closed | Creator and assignee |
| Service health degraded / unavailable / recovered | Owner(s)/administrator(s) |

Routine healthy heartbeats and unchanged events produce no notification.
Repeated/replayed events are deduplicated by a unique
`(organisation_id, recipient_member_id, dedupe_key)` constraint, so replays
create at most one notification per intended recipient.

## 2. Preferences

Per-user, per-organisation preferences with three categories:
`incidents`, `assignments`, `health` — all default **on** for new users.
Turning a category off suppresses only that category; in-app rows are simply
not created. Preferences cannot be set for another user. Access requires
`notifications.read`/`notifications.write` (all roles, including viewer for
read; write = mark-read / preference change).

Ordering note: notifications are listed newest-first and paginated
(`limit`/`offset`, default 25, max 100). `unread_only` and `category`
filters are supported. Mark-read is scoped to the authenticated member —
marking another member's notification returns 404, never leaks existence.

## 3. Delivery architecture (outbox)

- `notifications` — one row per recipient; category, title, message,
  incident/service references, read state, timestamps.
- `notification_outbox` — one row per (notification, channel).
  `in_app` rows are `delivered` immediately. `email` rows are created only
  when SMTP is configured (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`,
  `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS`); otherwise they are
  `skipped_not_configured`.
- **Email delivery is NOT verified** — no real SMTP provider was configured
  for this increment. Do not claim email delivery works in production
  until a provider is configured and an end-to-end send is verified.
- Notification creation never fails the originating incident operation:
  generation happens in the same transaction for in-app rows, and email
  is an outbox row (future worker), not a synchronous send.

## 4. Operational reporting

`GET /organisations/{id}/reports/summary` returns two clearly labelled
groups — they must not be mixed:

- **Current-state** (as of now, filters service/site/severity/status do
  not change the base population): total services, monitored vs
  not-monitored, health distribution (healthy/degraded/unavailable/
  unknown derived by `derive_health` — a service with no valid event is
  `unknown`, never healthy), active incidents, incidents by severity,
  incidents by status, unassigned incidents.
- **Period-based** `[from, to)` (default: last 30 days, max range 366 days):
  incidents created, incidents resolved, mean/median resolution duration
  (only over incidents with both timestamps inside the window logic),
  daily creation trend, incidents per service.

Filters (all validated server-side): `from`, `to`, `service_id`,
`site_id`, `severity`, `status`. A `service_id`/`site_id` that does not
exist in the caller's tenant database returns 422 — it is never silently
ignored and never resolved against another tenant.

Permissions: `reports.read` = all roles (incl. viewer);
`reports.export` = owner/administrator/member (viewer denied).

## 5. CSV export

`GET /organisations/{id}/reports/incidents.csv` exports incidents matching
the same filters, capped at 1000 rows. Cells pass through
`sanitize_csv_cell` (formula-injection protection: leading `= + - @` and
control characters are neutralised). Headers include incident reference,
title, severity, status, service, assignee, timestamps.

## 6. Security posture

- All reads/writes run in the caller's per-tenant database resolved from
  the verified session + active membership (SEC-001/ADR-010). Tenant,
  organisation, member, service and site identifiers in the URL/body are
  validated against that database; none of them select the database.
- Forced RLS is enabled on all three new tables as defence in depth only.
- No secrets in notifications, reports, logs or API responses.

## 7. Known limitations

- Email delivery unverified (requires real SMTP provider).
- Report export capped at 1000 rows; no PDF export.
- No notification digest/batching; no push/webhook channels.
- `reports.read` for viewers shows organisation aggregates — confirm this
  matches product intent before production onboarding.
