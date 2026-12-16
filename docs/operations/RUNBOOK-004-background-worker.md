# RUNBOOK-004 — Background worker (MVP 3.1)

## Purpose

The worker (`python -m opspilot_api.worker`) independently processes due outbound integration deliveries across all active tenants. It replaces reliance on a user clicking "process due deliveries" in the UI; that endpoint still works and uses the same atomic claim path, so the two can never double-claim a row.

## Run

- Compose (demo profile): `docker compose --profile demo up -d worker` (or the whole demo stack). The service uses the API image, shares the API credentials, is health-checked from its JSON health file, and has a 40s stop grace period.
- Directly: `python -m opspilot_api.worker` (polls forever); `--once` runs a single poll cycle (exit 1 only if tenant discovery failed).
- Configuration (env, validated at startup): `WORKER_POLL_INTERVAL_SECONDS` (5), `WORKER_BATCH_SIZE` (20 per tenant), `WORKER_CONCURRENCY` (4), `WORKER_LEASE_SECONDS` (60), `WORKER_SHUTDOWN_TIMEOUT_SECONDS` (30), `WORKER_HEALTH_FILE` (optional JSON status for orchestrator probes). Per-tenant mode additionally requires `CONTROL_DATABASE_URL` and the per-tenant `TENANT_DB_<suffix>_PASSWORD` variables in the process environment, exactly as the API requires them.

## How delivery works

1. Discovery: active tenants from `control.tenants` (per-tenant mode) or `active_organisation_ids()` (shared mode, 0018). IDs only.
2. Claim (per tenant, one short transaction): `SELECT ... FOR UPDATE SKIP LOCKED` over due rows — including `processing` rows whose lease has expired. Each claimed row gets `status='processing'`, a per-claim fencing token (`claim_token`), `lease_expires_at`, and `attempts += 1` at claim time. Expired leases whose attempt budget is spent are dead-lettered first.
3. Delivery happens outside any transaction, with bounded concurrency: the existing SSRF re-validation, Fernet signing secret, signed body and no-redirect transport from MVP 2D are preserved.
4. Finish is a short transaction guarded by the fencing token. Only the current holder can update the row or the integration's last-success/failure fields; a stale holder gets `lost_lease`.
5. Outcomes: 2xx delivered; redirects and non-retryable 4xx are permanent (dead); 408/425/429/5xx and transport errors retry with bounded exponential backoff (`30 * 2^(n-1)`s + up to 20% jitter, capped at 3600s) until `max_attempts`, then dead. Unsafe destinations dead-letter immediately. Disabled integrations defer without consuming an attempt.

Delivery is at-least-once (unchanged from MVP 2D semantics): if a worker crashes after the receiver accepted the body but before finishing, the lease expires and the row is redelivered. Receivers deduplicate on `X-OpsPilot-Delivery-Id` / their own idempotency keys. The `claim_token` fencing prevents a stale worker from overwriting a new owner's state or double-finishing.

## Failure behaviour

- One tenant's database unavailable / claim error: logged (`worker_tenant_unavailable`, exception type only), other tenants continue in the same poll.
- Discovery failure: poll counted as failed, loop continues, health file goes stale (probe fails) rather than reporting healthy.
- SIGTERM/SIGINT: no new claims; queued tasks release claims uncounted; in-flight attempts finish (transport timeout is 5s); engines disposed; exit.
- Logs never contain payloads, URLs, signing secrets, tenant credentials or connection strings.

## Health

- `BackgroundWorker.status()` and the optional health file expose: running state, last poll / last successful poll, poll counters (claimed/delivered/failed/dead/lost_lease/released), tenant and discovery failure counts, and in-flight count. `healthy` is true only while running, not stopping, and the last successful poll is fresher than `max(3 * poll_interval, 30s)`.
- Compose healthcheck evaluates the health file (healthy + written within 120s).

## Database changes

- `0018_outbound_delivery_leases.sql` (shared) and `tenant_schema_0006_worker_leases.sql` (per-tenant): `claimed_by`, `claim_token`, `lease_expires_at` columns, `processing` status, coherence checks, a partial claimable index, and (shared only) the `active_organisation_ids()` discovery function.
- Apply 0018 with the normal migration runner; per-tenant databases gain 0006 through `tenant_provisioning.py` (idempotent upgrade path, verified by `verify_tenant`).

## Known limitations

- Outbound deliveries only. Notification email outbox and scheduled reports are future worker jobs, deliberately not added here.
- No metrics exporter; status is log/health-file based.
- DNS is validated then re-resolved by the HTTP client (pre-existing documented rebinding TOCTOU from MVP 2D, unchanged).
- A very slow DNS resolution inside validation can outlive the lease; fencing prevents state corruption and redelivery is at-least-once.
- Passing these tests is not a production-readiness claim.
