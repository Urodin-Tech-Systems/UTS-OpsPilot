# MVP4.1 Linux Collector Technical Spike

## Status

The initial agent-produced files were not a valid implementation: the Python module did not compile, tests were placeholders, HTTPS delivery was absent, the service unit contained an invalid directive, and the reported feature branch/worktree did not exist. Those defects were corrected in this isolated worktree.

This is now a **working, bounded Python prototype** with real Linux collection, the existing OpsPilot ingestion contract, a bounded persistent outbox, automated unit tests, and a systemd unit that passes systemd syntax validation. It is not the production collector or a complete MVP4.1 release.

## Repository and isolation

- Base: `origin/main` at `0fc05b79fcdc27fae5896e729c451c08142bc5ab`
- Feature branch: `feat/mvp4.1-linux-collector-spike`
- Worktree: `C:\Users\fortu\UTS\Projects\UTS-OpsPilot-mvp4.1-collector-spike`
- Main worktree remains on `main` at the original baseline.
- The original untracked files in the main worktree were preserved and not modified or deleted.
- No Docker containers, images, volumes, persistent demo database, environment files or credentials were changed.

## Existing platform contract reused

The API already exposes `POST /services/{service_id}/monitoring-events`. It authenticates the `x-opspilot-ingestion-token` against a hash in the control-plane token index, resolves the tenant and source on the server, checks that the token is bound to the requested service, rejects revoked/inactive sources, and inserts idempotently on `(service_id, source_id, source_event_id)`. The event then enters the existing health and incident workflow.

The collector therefore does **not** send a tenant ID. The service UUID in the URL is not authority: the source token is the authority and is bound to one service. Existing authenticated owner/admin UI flows create, rotate and revoke monitoring-source tokens. The spike does not add a separate enrollment API, short-lived single-use enrollment exchange, or new database schema.

## Implemented prototype

- CPU utilisation from deltas in `/proc/stat`.
- Memory utilisation using `MemAvailable` from `/proc/meminfo`.
- 1/5/15-minute load averages where the platform supports them.
- Configured filesystem utilisation via `shutil.disk_usage`.
- Configured systemd unit state via a fixed-argument, read-only `systemctl show` invocation. Unit names are validated; no shell is invoked.
- Configured HTTP(S) endpoint latency and configured TCP reachability.
- Collector heartbeat.
- Existing ingestion schema mapping: `source_event_id`, `event_type`, `severity`, `occurred_at`, and `message`.
- HTTPS delivery using the standard certificate-verifying TLS context. Redirects are refused so the ingestion token is not forwarded to another host.
- Bounded SQLite outbox (1,000 events by default), idempotent local enqueue, retry scheduling, and recovery after process restart.
- Token read from a separate file; POSIX group/other permissions are rejected. The token is never included in payloads or logs.
- systemd unit runs as a dedicated unprivileged account with filesystem and capability restrictions.

## Validation evidence

### Automated tests

Executed on the Windows development environment using the repository's existing Python virtual environment:

| Check | Result |
|---|---:|
| Collector unit tests | 21 passed |
| Existing monitoring/services API tests | 13 passed |
| Full API unit suite (includes the above tests) | 460 passed, 5 warnings |
| Ruff on collector and tests | Passed |
| Python compile check | Passed |
| `git diff --check` | Passed |

The existing API tests cover monitoring source token creation/list redaction, unauthenticated ingestion rejection, valid token ingestion without a user session, malformed/oversized payload handling, and store validation mapping. They use the repository's test fixtures; they are not a live disposable-PostgreSQL collector round-trip.

### Linux collection smoke test

Executed in the existing Ubuntu WSL distribution, where systemd reports `running`. The smoke test called the collector's actual `load_config` and `collect` functions against the live WSL Linux environment. It did not read a token or send any network events to OpsPilot.

- 12 observations returned.
- CPU, memory, load, filesystem and heartbeat observations were present.
- The configured Nginx/PostgreSQL services were inactive in this WSL environment.
- The configured local HTTPS and TCP test endpoints were unavailable, and were correctly reported as critical/unreachable.
- One-shot process measurement (includes Python startup/imports): 0.45 seconds wall time, 0.12 seconds user CPU, 0.04 seconds system CPU, 29,776 KiB maximum resident set size. This is not a steady-state daemon measurement.

### systemd validation

`systemd-analyze verify` completed with exit code 0 against a temporary copy of the unit file in WSL. The temporary copy was used because the source resides on a Windows-mounted filesystem whose mount permissions are reported as world-writable/executable by systemd. No service was installed, enabled or started.

### Not verified

- No live OpsPilot API/database round-trip was run.
- No collector token was provisioned or used.
- No live revocation test was performed from the collector process.
- No full Linux systemd installation/start/stop test was performed.
- No signed package, unattended upgrade or rollback was produced.
- No production sender/domain, production environment or customer system was used.

## Deliberate limitations

- Python is used for the spike, not selected as the final production packaging decision. Go remains the preferred production candidate and needs a measured implementation comparison.
- The existing monitoring-source token is long-lived until an administrator rotates or revokes it. A dedicated collector enrollment exchange and credential lifecycle are not implemented.
- The existing event API stores service-level events, not a dimensional time-series metrics store. Each observation is represented as a concise monitoring event; this is a validation adapter, not a long-term metrics data model.
- The collector does not implement customer UI onboarding, automatic service discovery, signed package distribution, unattended upgrades, or Windows support.
- Queue capacity is bounded. When full, new observations are rejected rather than silently deleting older queued events.
- The local smoke test proves Linux metric collection, not live customer deployment.
- The event adapter emits observations into the existing service event stream. Production noise controls, state-transition suppression and metric retention need to be designed before broad rollout.

## Security model

- No tenant identifier is accepted from the collector.
- One existing source token is bound server-side to one service and tenant.
- Revocation and rotation use existing OpsPilot administrative controls.
- HTTPS certificate verification is enabled; redirects are refused.
- No inbound listener, remote shell, arbitrary command execution, privileged remediation, or user-controlled subprocess command is provided.
- The only subprocess is a fixed `systemctl show` call using validated unit names.
- Token and local queue file permissions are restricted on POSIX systems.
- The local SQLite outbox contains observations, not credentials.

## Files

- `apps/api/opspilot_api/collector.py` — collector, config loader, HTTPS ingestion client and bounded SQLite outbox.
- `apps/api/tests/test_collector.py` — 21 automated tests.
- `collector-config.toml` — example configuration.
- `linux-collector.service` — hardened systemd unit prototype.
- `scripts/collector_linux_smoke.py` — disposable WSL Linux collection smoke test.
- `docs/operations/LINUX-COLLECTOR-PROTOTYPE.md` — installation and operations procedure.
- `docs/quality/MVP4.1-LINUX-COLLECTOR-SPIKE.md` — this report.

## Recommended next implementation

Complete the full MVP4.1 build on top of this spike:

1. Decide the production collector language using a measured Go-vs-Python comparison; prefer Go unless evidence says otherwise.
2. Design and implement dedicated collector enrollment and narrow revocable credentials, or formally document why the existing source-token model is sufficient for first pilots.
3. Define a structured collector observation contract and map it to health/incident semantics without creating noisy duplicate incidents.
4. Run disposable Linux VM end-to-end tests against an isolated OpsPilot API and disposable PostgreSQL database.
5. Validate service account, systemd hardening, token rotation/revocation, cross-tenant rejection, offline recovery, queue capacity and resource usage.
6. Add signed release packaging, installation/upgrade/rollback and customer onboarding documentation.

## Acceptance conclusion

The corrected spike demonstrates actual Linux metric collection, a valid mapping to the existing service-bound ingestion contract, tested HTTPS client request construction, a bounded persistent retry queue, 21 passing collector tests, 13 passing monitoring API regression tests, and a systemd unit accepted by systemd's verifier.

It does **not** yet demonstrate live authenticated delivery into OpsPilot, live token revocation, or full customer installation. Those are explicit next-stage acceptance gates, not completed claims.


## Implementation hardening update — 20 December 2026

The follow-on implementation has superseded the initial test counts above. Current validation on the isolated feature worktree is:

- Collector unit tests: 28 passed; one POSIX-only symlink test is skipped on the Windows test runner.
- Full API unit suite: 467 passed, 1 skipped, 5 existing deprecation warnings.
- Existing Services/Monitoring PostgreSQL integration suite: 3 passed against a fresh PostgreSQL 16 container using tmpfs storage. All 24 shared migrations were applied; the container was removed afterwards.
- Linux WSL smoke: 12 observations collected from the live WSL host; CPU, memory, load, filesystem and heartbeat were available. Configured service and network targets that were not running were correctly reported unavailable.
- systemd unit verification: passed. Installer and uninstaller shell syntax: passed in WSL.
- Ruff, formatting, Python compilation and git diff checks: passed after the final local fixes.

Delivery behaviour now distinguishes fatal credential rejection (401/403: exit status 2, preserve queued events), permanent payload rejection (400/413/422: retain in dead-letter state), and transient delivery failure (retry with bounded backoff and Retry-After support). Existing SQLite queue files are upgraded in place. Credential files are opened without following symlinks where supported and checked for regular-file type, ownership and restrictive permissions. The systemd unit avoids automatic restart loops on exit status 2 and applies resource limits.

The Linux installer creates the dedicated service account and directories, installs the collector and unit, and preserves existing configuration and credentials. The uninstaller removes only the service unit and preserves local state. Neither script has been used to install a daemon on the developer's WSL environment.

This remains a validated Python collector implementation, not a signed production package. The Go comparison is deferred because a Go toolchain is not available in the current development/Linux environment. A dedicated short-lived enrollment-token exchange and collector inventory UI remain unimplemented; administrators provision the existing service-bound monitoring-source credential through the current OpsPilot UI. No collector-originated live HTTP request to OpsPilot was run. The PostgreSQL tests exercise the existing database-backed monitoring source and ingestion store, not the collector's HTTP client against a running API.

These gaps are explicit and must be closed before declaring MVP4.1 complete or approving a customer pilot.
