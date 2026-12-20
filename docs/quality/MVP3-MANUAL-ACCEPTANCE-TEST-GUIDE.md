# OpsPilot MVP 1–3 Manual Acceptance Test Guide

> **Manual procedure, not a result.** This guide is a checklist for a human operator. It must not be read as evidence that every listed step has been manually completed. Automated MVP 3 evidence is recorded separately in the [final acceptance report](MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md).

- **Purpose:** the guide through the current OpsPilot product after the last manual review, which covered MVP 1.
- **Status:** manual exploratory acceptance; not production approval.
- **Version under test:** **v0.4.0-mvp3-internal.1**.
- **Environment:** disposable E2E PostgreSQL/API stack, current web source, synthetic identities and organisations.
- **Expected duration:** 2–3 hours for the full pass. Run one section at a time.

## 1. What you are testing

OpsPilot's workflow is now:

1. Establish who the user is and which organisation they belong to.
2. Record sites, assets and custodians.
3. Register the services that depend on that infrastructure.
4. Receive monitoring events and derive service health.
5. Turn critical events into incidents, investigate and resolve them.
6. Notify operators, report activity and integrate external systems.
7. Configure email delivery and scheduled reports.
8. Confirm onboarding readiness and operational processing.
9. Prove permissions, tenant boundaries and audit history remain intact.

Follow this workflow end to end rather than treating each page as an isolated feature.

## 2. Test environment and safety

### 2.1 Environment

The persistent demo web/API containers were built before MVP 2 and do not contain the current Services and Incidents pages. Use the disposable E2E environment:

| Component | Local endpoint / name |
|---|---|
| OpsPilot web | http://localhost:3100 |
| OpsPilot API | http://127.0.0.1:8010 |
| OIDC test stub | http://localhost:9000 |
| E2E PostgreSQL | Docker container opspilot-e2e-db |
| Real Keycloak target | http://localhost:8081 |

This E2E database contains synthetic Organisation A and Organisation B. It is separate from the persistent demo database.

### 2.2 Start the web application

Confirm Docker Desktop is running and the opspilot-e2e-api and opspilot-e2e-db containers are healthy. In PowerShell:

    Set-Location C:\Users\fortu\UTS\Projects\UTS-OpsPilot\apps\web
    $env:E2E_BASE_URL = "http://localhost:3100"
    $env:OPSPILOT_API_BASE_URL = "http://127.0.0.1:8010"
    $env:OPSPILOT_OIDC_ISSUER = "http://localhost:9000"
    $env:OPSPILOT_PUBLIC_ORIGIN = "http://localhost:3100"
    $env:E2E_DB_CONTAINER = "opspilot-e2e-db"
    npm run dev -- --hostname 127.0.0.1 --port 3100

Leave this terminal running. Open http://localhost:3100.

### 2.3 Sign in as a test role

Open Developer Tools → Console on http://localhost:3100, set the cookie for the role you want, then click **Continue to sign in**:

    document.cookie = "e2e_user=E2E-USER-OWNER; path=/";

| Cookie value | Role / purpose |
|---|---|
| E2E-USER-OWNER | Full organisation owner; onboarding and administration |
| E2E-USER-ADMIN | Organisation administrator |
| E2E-USER-ACTIVE | Member; day-to-day service and incident work |
| E2E-USER-VIEWER | Read-only user |
| E2E-USER-NO-MEMBERSHIP | Authenticated identity with no organisation membership |
| E2E-USER-DISABLED | Disabled-account denial |

To change roles, sign out in OpsPilot, set the cookie to the next identity, then sign in again.

Test organisations:
- Organisation A: aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa — E2E Organisation A.
- Organisation B: bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb — E2E Organisation B.

### 2.4 Safety rules

- Use only the disposable E2E database and synthetic data.
- Do not enter real staff names, patient information, customer hostnames, serial numbers, passwords, API keys or provider credentials.
- Do not run database-resetting Playwright specs while doing the manual pass. Their beforeEach fixtures deliberately clear and reseed the E2E organisations.
- Do not stop Keycloak, PostgreSQL, the OpsPilot demo stack, or other UTS project containers as a failure simulation.
- Do not run the destructive demo reset command or use docker compose down -v.
- Do not test against production or send test emails to real recipients.
- Record BLOCKED if a prerequisite is missing. Never turn a blocked test into a pass.

## 3. Recording results

For each scenario record:
- **PASS** — observed result matches expected.
- **FAIL** — actual result differs or an unsafe action succeeds.
- **BLOCKED** — prerequisite/environment capability unavailable.
- **N/A** — feature intentionally outside current scope.

For failures, record scenario ID, role, page, action, expected and actual result, timestamp and screenshot. Do not capture cookies, bearer tokens, one-time secrets, API keys or passwords.

---

## 4. Part A — Identity, tenancy and organisation access

Use owner, member, viewer and no-membership identities.

| ID | Action | Expected result |
|---|---|---|
| ID-01 | Open an organisation page while signed out. | Sign-in gate; no protected data. |
| ID-02 | Sign in as owner and open Organisation A. | Correct organisation and Owner role appear. |
| ID-03 | Sign in as viewer and reopen A. | Same data is readable; write/manage actions absent. |
| ID-04 | Sign in as no-membership user and open A. | Access denied; no A records. |
| ID-05 | Sign in as member of A and change URL to Organisation B. | Server denies access; no B data. |
| ID-06 | Use a random organisation UUID. | Safe not-found/denied state; no 500 or data disclosure. |
| ID-07 | Sign out and sign in as another role. | Previous session revoked; new role reflected. |
| ID-08 | Inspect browser-visible session responses. | No raw IdP access/refresh token or session secret exposed to browser JavaScript. |

**Pass condition:** role and tenant access are enforced server-side, not merely by hiding buttons.

## 5. Part B — Inventory and accountability (MVP 1)

Follow the detailed [S3.4 Inventory Core manual guide](S3.4-MANUAL-ACCEPTANCE-TEST-GUIDE.md). At minimum:

| ID | Action | Expected result |
|---|---|---|
| INV-01 | List Sites and Assets as member. | Only Organisation A records; search and lists work. |
| INV-02 | Create and edit a synthetic site. | Changes persist after refresh. |
| INV-03 | Create an asset and associate it with an active site. | Asset appears with correct site. |
| INV-04 | Archive a site with active assets. | Blocked; site remains active. |
| INV-05 | Archive and restore an asset. | Record retained; status changes explicit. |
| INV-06 | Initiate and complete an asset transfer. | Custody/site update and transfer history recorded. |
| INV-07 | Attempt cross-organisation or invalid custodian/site assignment. | Server rejects; record unchanged. |
| INV-08 | Open Audit trail after mutations. | Inventory and transfer actions are recorded and filterable. |

## 6. Part C — Service registry and monitoring (MVP 2A)

Open /organisations/{organisationId}/services.

| ID | Action | Expected result |
|---|---|---|
| SVC-01 | Open Services as viewer. | Read-only; no register/archive/source controls. |
| SVC-02 | Register a service as member with unique identifier, category, environment and criticality. | Service created; initial health is **Not monitored**. |
| SVC-03 | Open service details. | Metadata, health, event history and monitoring-source area visible. |
| SVC-04 | Create a monitoring source. | One-time opspilot_ing_ token displayed; save locally. |
| SVC-05 | Send an ok heartbeat. | API accepts (202); service becomes Healthy. |
| SVC-06 | Send warning event. | Service becomes Degraded. |
| SVC-07 | Send critical alert. | Service becomes Unavailable; monitoring-origin incident is created where rules apply. |
| SVC-08 | Replay same source event ID. | Accepted as duplicate; no second event written. |
| SVC-09 | Send invalid token. | API returns 401; no event or incident created. |
| SVC-10 | Rotate source token, then use old token. | New token shown once; old token rejected. |
| SVC-11 | Revoke source and retry ingestion. | Source revoked; ingestion rejected. |
| SVC-12 | Archive and restore service. | Active source revoked on archive; restore requires a new source. |
| SVC-13 | Leave service without fresh events for over 30 minutes if practical. | Health becomes Stale, never Healthy. |

### 6.1 Manual event sender (PowerShell)

After creating a source, copy the token into a local variable. Do not paste it into chat or commit it.

    $serviceId = "<service-id>"
    $token = "<one-time-ingestion-token>"
    $body = @{
      source_event_id = "manual-heartbeat-001"
      event_type = "heartbeat"
      severity = "ok"
      occurred_at = (Get-Date).ToUniversalTime().ToString("o")
      message = "Manual health check passed."
    } | ConvertTo-Json
    $headers = @{ "X-OpsPilot-Ingestion-Token" = $token }
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8010/api/v1/services/$serviceId/monitoring-events" -Headers $headers -ContentType "application/json" -Body $body

Change the event ID for each new event. Use severity warning or critical for controlled alert scenarios. Reuse an event ID only for the duplicate/replay test.

## 7. Part D — Incident management (MVP 2B)

Open /organisations/{organisationId}/incidents.

| ID | Action | Expected result |
|---|---|---|
| INC-01 | Create manual incident against a registered service. | New reference, severity and status visible. |
| INC-02 | Generate critical monitoring event for a service without an active incident. | Monitoring-origin incident appears and links to service/event. |
| INC-03 | Acknowledge incident. | Acknowledged status and actor/time recorded. |
| INC-04 | Start investigation. | Status changes to Investigating. |
| INC-05 | Assign to active organisation member. | Assignee displayed and change recorded. |
| INC-06 | Add investigation note. | Note appears in activity timeline and survives refresh. |
| INC-07 | Change severity as owner/admin. | Change persists; viewer cannot change it. |
| INC-08 | Resolve with a meaningful summary. | Resolved status and summary visible. |
| INC-09 | Reopen resolved incident with reason. | Returns to active state; reopen recorded. |
| INC-10 | Resolve and close as authorised manager. | Closed status visible; history retained. |
| INC-11 | Inspect linked events and activity timeline. | Source, event, actor, transitions and notes coherent. |
| INC-12 | Attempt incident mutation as viewer. | No write action; direct API mutation denied. |

**Pass condition:** monitoring and manual incidents share a controlled lifecycle with complete activity history.

## 8. Part E — Notifications and operational reporting (MVP 2C)

Open Notifications and Reports.

| ID | Action | Expected result |
|---|---|---|
| NTF-01 | Create incident as member. | In-app notification created for configured recipients. |
| NTF-02 | Open Notifications. | Relevant items and notification preferences visible. |
| NTF-03 | Mark one/all notifications read. | Read state persists after refresh. |
| NTF-04 | Open Operational reports as member. | Report view loads with organisation data. |
| NTF-05 | Export incidents CSV as authorised user. | CSV downloads with filtered records. |
| NTF-06 | Open Reports as viewer. | Read-only report; CSV export unavailable. |
| NTF-07 | Review scheduled report queue/execution where configured. | Execution state visible; failed work not silently reported as sent. |

Do not claim email delivery merely because an outbox row or in-app notification exists.

## 9. Part F — Integrations and automation (MVP 2D)

Open /organisations/{organisationId}/integrations.

| ID | Action | Expected result |
|---|---|---|
| INT-01 | Create inbound webhook integration. | Integration created; one-time secret shown. |
| INT-02 | Send valid signed inbound event. | API accepts and processes delivery. |
| INT-03 | Replay same inbound delivery. | Replay identified; not processed twice. |
| INT-04 | Send invalid signature/token or stale timestamp. | Rejected; no unauthorised event applied. |
| INT-05 | Create outbound webhook using approved test receiver. | Destination and event subscriptions saved. |
| INT-06 | Create monitoring.event → notify_admins automation rule. | Rule saved and enabled. |
| INT-07 | Trigger rule with test event. | Execution status recorded; no unrestricted action. |
| INT-08 | View as viewer. | Read-only; no create/rule mutation controls or exposed secrets. |

Do not point outbound webhooks at a real customer endpoint during this pass.

## 10. Part G — Email administration and scheduled reports (MVP 3)

Open /organisations/{organisationId}/email as owner.

| ID | Action | Expected result |
|---|---|---|
| EML-01 | Open Email administration. | Provider, sender/routing and delivery-history sections available. |
| EML-02 | Open as member/viewer. | Management controls hidden or denied by role. |
| EML-03 | Add provider using synthetic-only configuration. | Provider stored as configured; secret not echoed. |
| EML-04 | Update/rotate synthetic credentials. | Update succeeds; prior secret not displayed. |
| EML-05 | Configure sender identity and routing policy. | Category routing resolves to intended configured provider/fallback. |
| EML-06 | Review history, retries and dead letters. | Queue state and failure reason visible; retry explicit and audited. |
| EML-07 | Create scheduled operational report. | Schedule stored with timezone, recipients and enabled state. |
| EML-08 | Disable/re-enable schedule. | State persists; disabled schedule does not execute. |
| EML-09 | Inspect worker/queue status. | Worker heartbeat and pending/failed counts reflect worker state. |

**Live-provider boundary:** Brevo/Resend adapters are implemented and deterministically tested, but real account credentials and a verified sender domain were not available. Do not use fake keys for live verification. Sending, SPF/DKIM/DMARC, inbox placement and quotas remain BLOCKED until a real provider and approved test recipient are configured securely.

## 11. Part H — Customer onboarding readiness (MVP 3.5)

Open /organisations/{organisationId}/onboarding as owner.

Required steps: workspace profile, team and ownership, initial service, monitoring source and email delivery. Integrations and scheduled reports are recommended.

| ID | Action | Expected result |
|---|---|---|
| ONB-01 | Open onboarding before setup. | Accurate In progress state and incomplete steps. |
| ONB-02 | Follow each step link. | Correct configuration page opens and navigation back works. |
| ONB-03 | Configure required prerequisites in disposable tenant. | State becomes Ready to complete. |
| ONB-04 | Mark complete as owner. | Completion persisted with member and timestamp. |
| ONB-05 | Refresh page. | Complete state remains. |
| ONB-06 | Revoke/disable required configuration after completion. | Needs attention; completion history retained. |
| ONB-07 | Reopen onboarding. | Returns to In progress and is audited. |
| ONB-08 | Attempt completion/reopen as member or viewer. | Mutation unavailable or server-denied. |
| ONB-09 | Repeat no-op completion/reopen. | Idempotent response; no duplicate audit transition. |

Email readiness requires a genuinely verified provider or valid platform configuration. Configured does not mean verified.

## 12. Part I — Audit, security and operational controls

| ID | Action | Expected result |
|---|---|---|
| SEC-01 | Review Audit trail after inventory/service/incident/integration/onboarding changes. | Each mutation has actor/action/resource/time record. |
| SEC-02 | Change URL to another organisation. | Denied without data leakage. |
| SEC-03 | Try unsafe API mutation without CSRF/Origin if safe client available. | Rejected; state unchanged. Otherwise BLOCKED. |
| SEC-04 | Use ingestion token against another service ID. | Rejected; no event written. |
| SEC-05 | Revoke monitoring token and retry. | 401; no event written. |
| SEC-06 | Inspect browser responses and logs. | No plaintext session, ingestion, integration or provider secrets. |
| OPS-01 | Review worker health and queue while worker runs. | Fresh heartbeat; queued work processed or explicitly failed. |
| OPS-02 | Review logs for test event/incident. | Correlation context present; secrets redacted. |
| OPS-03 | Review backup/restore runbook and existing drill. | Operator can identify procedure and validation; do not restore over persistent demo DB. |
| UX-01 | Repeat key pages at 390×844. | No horizontal overflow; actions remain usable. |
| UX-02 | Navigate key pages by keyboard. | Visible focus and usable labels. |

## 13. Known boundaries — do not score these as product failures

- Native Prometheus/Zabbix polling adapters are not implemented yet. Current monitoring accepts authenticated events; a collector/bridge must poll and send them.
- Automatic production remediation, arbitrary shell and unrestricted remote administration are out of scope.
- Live Brevo/Resend delivery and sender-domain authentication are unverified.
- Production hosting, production identity-provider setup, long-duration worker soak, independent security review and formal release approval remain separate gates.
- The existing persistent demo stack is older than the tagged application code. Use the disposable E2E stack above.

## 14. Final results sheet

| Area | Result | Defect IDs / notes |
|---|---|---|
| Identity and tenant isolation | | |
| Inventory and transfers | | |
| Service registry | | |
| Monitoring ingestion and health | | |
| Incident lifecycle | | |
| Notifications and reports | | |
| Integrations and automation | | |
| Email administration | | |
| Onboarding readiness | | |
| Audit and security | | |
| Worker/operations | | |
| Responsive/accessibility | | |

**Overall decision:** PASS / FAIL / BLOCKED

Reviewer: ____________________  Date: __________  Tag: **v0.4.0-mvp3-internal.1**

A manual pass is not production approval. Record defects and retest after the relevant fix.
