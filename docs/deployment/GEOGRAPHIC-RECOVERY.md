# Geographic recovery and failback design

> **Recovery design only.** No geographic failover/failback service or production RPO/RTO has been implemented or approved.

- **Status:** `DESIGN ONLY`; no multi-region infrastructure, replication,
  automatic failover or failback is implemented.
- **Date:** 2026-12-02.
- **Related:** [ADR-008](../architecture/ADR-008-central-hosting-and-geographic-resilience.md),
  [Deployment architecture](DEPLOYMENT-ARCHITECTURE.md),
  [Operational readiness](../operations/OPERATIONAL-READINESS.md).

## Purpose

Define how OpsPilot can grow from a single pilot environment into a primary site
plus a geographically separate secondary recovery site, without claiming that
the capability already exists.

This document distinguishes four different controls that are often conflated:

| Control | Solves | Does not solve |
|---|---|---|
| Backup | Deletion, corruption, ransomware, point-in-time recovery | Continuous availability |
| Replication | Faster recovery at a second site | Backup restoreability or logical corruption |
| High availability | Local instance/process/node failure | Geographic disaster recovery |
| Failover/failback | Controlled site switch | Automatic correctness without verification |

## Target topology

```text
Primary site (active)                         Secondary site (standby)
+------------------------------+              +------------------------------+
| Nginx                        |              | Nginx                        |
| web/API/worker instances     |              | web/API/worker instances     |
| PostgreSQL primary (writes)  | --WAL/repl-->| PostgreSQL standby (no writes)|
+--------------+---------------+              +--------------+---------------+
               |                                             |
        independent off-site backups                 independent off-site backups
               |                                             |
        central monitoring, alerting, audit export, key management
```

Object storage and secrets must be reachable from both sites. Application
instances are stateless and do not depend on local disk.

## Recovery objectives (decision required)

No RTO/RPO value is invented in this document. The MD must approve:

- **RPO:** maximum acceptable committed-data loss.
- **RTO:** maximum acceptable service interruption.
- **Backup retention:** how long independent backups are kept.
- **Drill cadence:** how often restore/failover/failback is rehearsed.
- **Tenant communication:** how customers are informed during a regional event.

Until approved, no status may claim a specific objective is met.

## Controlled failover lifecycle

1. **Detect:** monitoring confirms a primary-site failure beyond a defined
   threshold; do not act on a single transient alert.
2. **Declare:** incident commander records the decision and notifies approvers.
3. **Freeze writes:** fence or isolate the old primary so it cannot accept
   writes.
4. **Verify standby:** check replication health, lag and integrity against the
   approved RPO.
5. **Promote:** promote the secondary database and switch application write
   routing under a controlled procedure.
6. **Validate:** readiness includes database role, migration ledger, tenant
   isolation smoke checks and authentication.
7. **Resume:** reopen customer operations; increase monitoring.
8. **Record:** capture timestamps, evidence, lag, data-loss estimate and
   decisions.

## Required failback lifecycle

The intended sequence is mandatory:

1. Primary site fails.
2. Secondary is promoted and resumes customer operations.
3. Primary is restored but **does not accept writes**.
4. Changes made while the secondary was active are synchronised back.
5. Replication health, data consistency and application readiness are verified.
6. Controlled failback returns operations to the primary.
7. Secondary returns to standby and resumes receiving updates.

Failback is not a simple DNS switch. It requires reconciliation of writes made
during the secondary-active period.

## Split-brain and conflict prevention

- Exactly one write leader per database is permitted at any time.
- Fencing must prevent the old primary from serving writes after promotion.
- Application instances must fail closed if they cannot confirm the write role.
- Tenant writes must not be accepted by both sites "temporarily".
- If divergence is detected, stop and reconcile; do not guess a winner.
- Network partitions must never be resolved by both sides self-promoting.

## Verification and evidence

A future promotion must capture:

- replication lag at the decision point;
- last confirmed durable transaction / LSN;
- independent backup availability and restore test result;
- database role and fencing state;
- application readiness and an authenticated smoke test;
- tenant isolation/RLS smoke checks;
- audit continuity and clock/timezone consistency.

## Backup design requirements

- Backups are independent of the primary and secondary sites.
- Encryption keys and backup credentials are managed separately from the data.
- Restore is tested on a schedule, not assumed.
- Point-in-time recovery is tested for a representative window.
- Backup failure alerts before retention windows are at risk.
- A restore does not silently overwrite a healthier database.

## Acceptance criteria

| Criterion | Status |
|---|---|
| MD-approved RTO/RPO/retention/drill cadence | `DECISION REQUIRED` |
| Secondary site and replication provisioned | `NOT IMPLEMENTED` |
| Fencing verified against split-brain | `NOT IMPLEMENTED` |
| Failover drill meets approved RTO | `NOT IMPLEMENTED` |
| Failback drill proves no divergence | `NOT IMPLEMENTED` |
| Independent backup restore verified | `NOT IMPLEMENTED` |
| Central monitoring and alerting | `NOT IMPLEMENTED` |
| Independent Security/Database/Operations review | `NOT IMPLEMENTED` |

## Non-claims

This document is a design baseline. It does **not** claim that automatic
failover, automatic failback, multi-region replication, zero data loss or a
tested RTO/RPO exists. Those claims require approved objectives, implemented
infrastructure, executed drills and independent review.
