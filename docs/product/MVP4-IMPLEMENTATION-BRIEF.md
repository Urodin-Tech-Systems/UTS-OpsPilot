# MVP4 Implementation Brief — Operational Intelligence and Pilot Readiness

**Status:** Approved engineering direction for implementation planning  
**Baseline:** MVP3, `v0.4.0-mvp3-internal.2`  
**Owner:** Urodin Tech Systems (UTS)  
**Release intent:** Internal engineering milestone followed by controlled pilot preparation. This document is not production launch approval.

## 1. Purpose and outcome

MVP4 moves OpsPilot from accepting monitoring events and managing the resulting incidents to reliably collecting operational signals, turning those signals into useful service-health information, and demonstrating that the platform can be operated and supported in a controlled customer environment.

The outcome is one complete, supportable monitoring path for Linux infrastructure, a more disciplined event-to-incident pipeline, dependable background processing, and a documented pilot deployment. MVP4 must strengthen the current product rather than replace the MVP1–MVP3 foundations.

## 2. Decisions for the first implementation

### 2.1 First monitoring target

Start with **Linux server and service monitoring**. It is the strongest first target for the product's infrastructure-operations use case and gives UTS a bounded environment for building and validating collection.

Initial signals:
- Host CPU, memory, load and filesystem capacity/utilisation.
- Selected systemd unit state and restart/failure observations.
- Configured HTTP(S) endpoint checks, response status and latency.
- Configured TCP reachability checks.
- Collector heartbeat, last successful collection and delivery state.

Do not include arbitrary log ingestion, packet capture, process command execution, remote shell, Windows collection or broad application tracing in the first release.

### 2.2 Collection and deployment model

Build a **small customer-hosted Linux collector**, distributed as a signed/versioned package and run as a dedicated, unprivileged systemd service. The collector initiates outbound HTTPS connections to OpsPilot. OpsPilot does not need inbound access to the monitored server, and the collector must not expose a remote administration interface.

The collector should be a narrowly scoped component, not a general-purpose remote agent. It gathers an allowlisted set of metrics and checks, normalises them into a versioned payload, and sends bounded batches to the existing authenticated monitoring ingestion boundary. It must not execute arbitrary commands supplied by the platform.

A lightweight Go implementation is recommended for a self-contained Linux binary, low operational overhead and straightforward packaging. Confirm this with a short technical spike before committing to the language or packaging approach. Reuse the existing API and monitoring domain contracts wherever possible; do not introduce a second incident pipeline.

### 2.3 Enrollment and trust

Use an explicit, administrator-initiated enrollment flow:
1. An organisation owner or authorised administrator creates a collector enrollment in OpsPilot, scoped to one tenant and (where applicable) one site or environment.
2. OpsPilot issues a short-lived, single-use enrollment token. Store only a verifier/hash server-side; show the token once.
3. The collector exchanges the token over TLS for a revocable, narrowly scoped collector credential.
4. The credential is stored with restrictive OS permissions and used only for that collector's ingestion scope.
5. Administrators can revoke, rotate and inspect collector identity, version, last-seen time and delivery health.

Never embed tenant-wide or user credentials in collector packages. Never log enrollment tokens or collector secrets. Enforce payload size, rate, timestamp and replay/idempotency controls at the API boundary. Collector credentials must not grant access to inventory, user administration, arbitrary API routes or other tenants.

### 2.4 Event model

Retain the current monitoring ingestion and service-health/incident workflow. Add a documented, versioned collector payload contract and an adapter that translates collected observations into the existing normalised event model.

Every observation should carry stable collector identity, tenant-scoped source identity, service/host identity, signal name, observation time, value/status, sequence or idempotency key, and collector version. Reject malformed, stale or out-of-scope payloads safely. Preserve the distinction between raw observation, derived service health and an incident.

Use bounded aggregation and threshold evaluation; do not create an incident for every sample. Thresholds and evaluation windows must be configurable per service with sensible defaults, explicit severity mapping, and recovery/hysteresis behaviour to avoid flapping.

## 3. MVP4 work packages and sequence

### MVP4.1 — Linux collection foundation

Deliver the collector enrollment/revocation API and UI, collector package/service, secure outbound delivery, versioned payload contract, Linux host metrics, systemd checks and HTTP/TCP probes. Include collector heartbeat and stale-collector visibility. Demonstrate collection through the existing monitoring and incident workflow.

**Exit evidence:** install from a clean Linux host; enroll; collect each supported signal; show healthy/degraded/critical/recovery transitions; revoke credentials; demonstrate offline buffering and bounded retry; prove a collector cannot access another tenant or invoke privileged actions.

### MVP4.2 — Signal evaluation and operational intelligence

Add configurable thresholds, evaluation windows, hysteresis, maintenance/suppression windows, deduplication and correlation across related observations. Keep rule evaluation deterministic and explainable. Make the reason for each health transition and incident visible in the timeline.

**Exit evidence:** replayed observations are idempotent; flapping is controlled; maintenance suppresses notifications without hiding underlying observations; correlated events produce a coherent incident history; recovery closes or resolves the correct condition without deleting evidence.

### MVP4.3 — Reliability and operability

Harden worker and delivery behaviour: queue age/depth, retry and dead-letter visibility, bounded concurrency, lease expiry/recovery, shutdown behaviour, health/metrics, structured logs and alerting on worker/collector failure. Define backup/restore and upgrade compatibility for the collector and platform. Test network interruption, process restart, database outage and replay.

**Exit evidence:** recoverable failures do not silently lose work; duplicate delivery does not duplicate business effects; health signals identify stalled workers and stale collectors; restore and upgrade procedures are rehearsed.

### MVP4.4 — Security and deployment hardening

Review tenant isolation and collector credential boundaries; harden secrets, TLS, rate limits, payload validation, audit events, dependency and image supply chain, supported configuration, database migration/rollback and least-privilege runtime. Document customer-hosted deployment and UTS-managed support boundaries.

**Exit evidence:** threat model and security review findings are recorded; no unresolved critical/high issues remain without an explicit risk acceptance; tenant-boundary tests pass; installation does not require inbound customer firewall access; upgrades and revocation are documented and tested.

### MVP4.5 — Controlled pilot readiness

Prepare a repeatable deployment package, onboarding checklist, administrator/operator runbooks, monitoring and incident workflows, support escalation process, backup/recovery instructions, email sender setup, data retention guidance and pilot acceptance script. Run a time-bounded pilot with synthetic data first, then a real non-clinical infrastructure environment with written scope and approval.

**Exit evidence:** a new pilot tenant can be provisioned, collector installed, monitored, supported, upgraded and removed using documented procedures; customer-facing claims match tested capabilities; known limitations and support responsibilities are disclosed.

## 4. Cross-cutting engineering requirements

- Preserve tenant-per-database isolation and the existing identity boundary. Keycloak remains the authentication authority when configured.
- Reuse the current event ingestion, service registry, incident lifecycle, notification, reporting, audit and worker foundations.
- All collector communication is outbound TLS; no inbound listener or remote command channel.
- No patient/clinical data, unrestricted logs, shell execution or automatic privileged infrastructure changes.
- Use explicit permissions and audit records for enrollment, revocation, configuration changes and manual operational actions.
- Keep tenant data separation, idempotency and bounded resource use testable at unit, integration and browser levels.
- Maintain backward compatibility for existing manual/webhook monitoring sources.
- Provide configuration defaults and a documented support matrix; avoid per-customer code forks.
- Do not claim production readiness from CI alone. Include operational exercises and human review.

## 5. Out of scope for MVP4

Windows endpoint agent; broad SIEM/log analytics; packet capture; full APM/distributed tracing; unrestricted remote administration; AI-initiated shell or configuration changes; automatic firewall/restart actions; multi-vendor collector catalogue; ERP/accounting; clinical systems and patient data.

These may be reconsidered only after the first Linux collection and pilot path is proven.

## 6. Implementation gates

| Gate | Required decision/evidence | Permission to proceed |
|---|---|---|
| G0 — Baseline | MVP3 tag, merged docs, clean working baseline | MVP4 design/spike |
| G1 — Collector spike | Linux packaging, resource footprint, TLS delivery, payload contract and revocation proof | MVP4.1 build |
| G2 — Collection acceptance | End-to-end signal-to-health/incident workflow and security tests | MVP4.2 build |
| G3 — Intelligence acceptance | Threshold, hysteresis, dedupe, maintenance and recovery evidence | MVP4.3 build |
| G4 — Reliability/security | Failure recovery, tenant isolation, threat review and deployment evidence | MVP4.5 pilot preparation |
| G5 — Pilot approval | Runbooks, support model, scope, rollback and human sign-off | Controlled pilot only |

A failed gate must be fixed or explicitly risk-accepted by UTS management. Do not silently waive it to preserve a schedule.

## 7. First implementation slice

The first coding task is a **time-boxed collector technical spike**, not the full agent build. It must:
1. Inspect the current monitoring API, service/source models, token handling, tenant routing, worker conventions and existing tests.
2. Propose the minimal collector enrollment and credential schema/API, identifying whether existing ingestion tokens can be safely extended or a distinct collector credential is required. Default to a distinct scoped credential unless evidence proves the existing token model is already appropriately scoped.
3. Prototype a Linux collector that reads CPU/memory/filesystem metrics and performs one HTTP probe, emits the proposed versioned payload and sends it over TLS to a local OpsPilot test environment.
4. Measure CPU/memory footprint, batch size, retry behaviour and offline recovery.
5. Demonstrate credential revocation, replay/idempotency handling and tenant-scope enforcement.
6. Return implementation findings, tests, trade-offs and a bounded MVP4.1 build breakdown.

The spike must not change production configuration, persistent demo data, existing Docker volumes or main branch. No merge, release or deployment follows automatically from the spike.

## 8. Definition of MVP4 completion

MVP4 is complete only when the first Linux collection path is dependable, operational intelligence is explainable, platform and collector failure recovery is tested, security and tenant isolation are reviewed, and a controlled pilot can be installed and supported from documented procedures. Passing automated tests is necessary but not sufficient.

## 9. Current baseline and known constraints

MVP3 includes tenant isolation, OIDC, inventory and audit, service registry and event ingestion, incidents, notifications/reporting, integrations/automation, a background worker, email provider administration/delivery and onboarding readiness. MVP3 acceptance evidence is recorded in `docs/quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md`.

The platform does not currently ship an autonomous monitoring collector. Monitoring sources can submit events through the existing ingestion boundary, but that is not equivalent to continuous host collection. Live SMTP adapter delivery was verified, but production sender-domain authentication and the full production outbox-to-worker environment remain deployment/pilot work. The persistent local demo database is legacy and must not be reset or treated as current acceptance evidence.

## 10. Approval and change control

This brief establishes the recommended MVP4 direction and implementation gates. Any change to collector trust boundaries, customer network requirements, tenant credential scope, data categories or automatic operational actions requires explicit architecture/security review before implementation.
