# RUNBOOK-004 — Background worker

**Status:** Implemented and covered by automated tests. Production operating thresholds and alerting still need deployment-specific validation.

## What it does

The worker runs independently of FastAPI request handling. It discovers active tenants and processes due outbound integration deliveries and supported email/report jobs through the existing outbox pipeline. The manual process-due API path uses the same claim mechanism.

## Start and stop

With the demo Compose profile:

```powershell
docker compose --profile demo up -d worker
docker compose --profile demo ps worker
docker compose --profile demo logs --tail 100 worker
docker compose --profile demo stop worker
```

Run directly from the API project environment:

```powershell
python -m opspilot_api.worker
python -m opspilot_api.worker --once
```

The first command polls continuously. `--once` runs a single cycle and exits. Use the same validated environment configuration and tenant credentials as the API.

## Configuration

| Variable | Purpose |
|---|---|
| `WORKER_POLL_INTERVAL_SECONDS` | Delay between polling cycles |
| `WORKER_BATCH_SIZE` | Maximum due work claimed per tenant per cycle |
| `WORKER_CONCURRENCY` | Bounded parallel delivery count |
| `WORKER_LEASE_SECONDS` | Claim lease duration |
| `WORKER_SHUTDOWN_TIMEOUT_SECONDS` | Graceful shutdown allowance |
| `WORKER_HEALTH_FILE` | Optional JSON health/status file |

Per-tenant mode also needs the control database connection and the per-tenant database credentials required by the API. Do not copy secrets into command history or support tickets.

## Delivery lifecycle

1. Discover active tenant identifiers from the control plane.
2. Claim due work in a short transaction using row locks and `SKIP LOCKED`.
3. Assign a claim token and lease; increment the attempt counter.
4. Perform network delivery outside the database transaction.
5. Complete the record only if the claim token still belongs to this worker.
6. Retry temporary failures with bounded backoff; dead-letter permanent or exhausted failures.

Delivery is at-least-once. If a receiver accepts a request and the worker stops before recording success, work may be sent again after the lease expires. Receivers should deduplicate using the delivery identifier.

## Health and troubleshooting

The worker reports running state, last poll, last successful poll, counters, tenant/discovery failures and in-flight work. A stale health file or old successful-poll timestamp means the worker should not be treated as healthy.

| Symptom | First checks |
|---|---|
| No work is processed | Confirm due work exists, tenant discovery succeeds and worker is running |
| Tenant failures | Check tenant DB reachability and configured credentials; do not print connection strings |
| Repeated retries | Inspect redacted error codes, provider availability, destination policy and retry state |
| Lease repeatedly expires | Check worker resource pressure, network timeouts and lease duration |
| Email is queued/skipped | Check provider verification, routing category, fallback policy and worker logs |
| Worker reports stale | Check process state, last successful poll and database access |

Do not edit delivery rows manually to force progress unless a reviewed recovery procedure explicitly requires it.

## Security and limitations

- Secrets, message bodies, payloads, destination URLs and connection strings must not appear in logs.
- Webhook destination checks include SSRF safeguards; DNS rebinding remains a documented residual risk.
- A lease prevents stale workers from overwriting a newer claim; it does not provide exactly-once network delivery.
- The health file is local process health, not a central metrics or alerting service.
- Production concurrency, resource limits, monitoring and escalation remain to be set for the chosen hosting environment.
