# ADR-008: Central hosting and geographic recovery direction

- **Status:** `ACCEPTED DIRECTION`; implementation `NOT IMPLEMENTED`.
- **Date:** 2026-12-02.
- **Decision owner:** Managing Director (commercial hosting model), engineering
  (architecture).
- **Related:** [Deployment architecture](../deployment/DEPLOYMENT-ARCHITECTURE.md),
  [Geographic recovery design](../deployment/GEOGRAPHIC-RECOVERY.md),
  [ADR-001](ADR-001-modular-monolith.md), [ADR-003](ADR-003-postgresql-and-migrations.md),
  [ADR-009](ADR-009-customer-hosted-and-managed-support.md).

## Context

UTS OpsPilot is a centrally hosted, multi-tenant commercial SaaS platform. The
default operating model is one centrally managed application environment
serving multiple customer organisations. Separate per-customer installations are
not the normal deployment model; they are an exception option covered by ADR-009.

The platform must be able to grow from a low-cost pilot into a resilient,
centrally hosted service without a fundamental application redesign. The long-term
target includes a primary site, a geographically separate secondary recovery
site, off-site backups, central monitoring and a controlled failover/failback
process.

## Decision

Adopt a **single centrally hosted primary site** as the default, with an
architecturally compatible path to a **geographically separate secondary
recovery site**.

- The application remains a modular monolith with stateless web/API instances.
- PostgreSQL remains the system of record. Session state remains server-side in
  PostgreSQL; Redis is not introduced merely for resilience theatre.
- Tenant isolation remains enforced by FastAPI plus PostgreSQL RLS in every
  deployment mode.
- Backups, replication and high availability are treated as separate controls
  that solve different problems.
- Failover and failback are **controlled, human-approved operations**, not
  automatic multi-region writes.
- This ADR establishes boundaries, prerequisites and acceptance criteria only.
  It does not claim that any replication, failover, failback or cross-region
  deployment is implemented.

## Target topology

```text
                    +---------------------------+
   Customers ------> |  Primary site (active)    |
                    |  Nginx -> web/API/worker  |
                    |  PostgreSQL primary       |
                    +-------------+-------------+
                                  |
                     asynchronous replication / WAL
                                  |
                    +-------------v-------------+
                    | Secondary site (standby)  |
                    |  Nginx -> web/API/worker  |
                    |  PostgreSQL standby       |
                    +---------------------------+
                                  |
                    +-------------v-------------+
                    | Independent off-site       |
                    | backups + monitoring       |
                    +---------------------------+
```

Object storage for uploads, reports and generated files must be reachable from
both sites. Application instances must not depend on one server's local disk.

## Recovery objectives

RTO and RPO are **business decisions** and are not invented here. The intended
long-term modes are:

| Objective | Meaning | Status |
|---|---|---|
| RPO (recovery point) | Maximum acceptable committed-data loss | `DECISION REQUIRED` |
| RTO (recovery time) | Maximum acceptable service interruption | `DECISION REQUIRED` |
| Backup retention | How long independent backups are retained | `DECISION REQUIRED` |
| Test cadence | How often restoration/failover is rehearsed | `DECISION REQUIRED` |

Until the MD records values, no document may claim a specific RTO/RPO is met.

## Required primary/secondary lifecycle

1. Primary site fails.
2. Secondary is promoted through a controlled, approved failover process and
   resumes customer operations.
3. Primary is restored but must **not** immediately accept writes.
4. Changes made while the secondary was active are synchronised back to the
   primary.
5. Replication health, data consistency and application readiness are verified.
6. Controlled failback returns operations to the primary.
7. Secondary returns to standby and resumes receiving updates.

Design must prevent or detect:

- **split-brain:** two sites accepting writes for the same tenant;
- **conflicting writes:** divergent rows after failover;
- **replication lag:** promoting a standby that is behind;
- **data loss:** silent loss of committed transactions beyond the approved RPO;
- **unsafe failback:** returning to a primary that is stale or has not been
  verified.

## Mandatory controls (design requirements)

- A single authoritative write leader per database at any time.
- Fencing or an equivalent mechanism so an old primary cannot serve writes after
  promotion.
- Health and lag monitoring with alerting before promotion.
- Point-in-time recovery and independent off-site backups with tested restore.
- Recorded promotion/failback runbooks with named approvers and evidence.
- Post-failover data reconciliation before failback.
- Application readiness checks that include database role and replication state.
- No automatic split-brain resolution based on network guesses.

## Backups vs replication vs high availability

| Control | Problem it solves | It does **not** prove |
|---|---|---|
| Backup | Accidental deletion, corruption, ransomware, point-in-time recovery | Continuous availability or zero data loss |
| Replication | Faster recovery at a second site | Restoreability of backups or protection from logical corruption |
| High availability | Local instance/process failure | Geographic disaster recovery or safe failover |

A backup is not a replica; a replica is not a backup; neither is automatic
failover.

## Acceptance criteria for future implementation

- RTO/RPO approved by the MD and mapped to measurable checks.
- Replication and fencing verified in a non-production drill.
- Backup restoration verified independently of the production database.
- A recorded failover drill meets the approved RTO.
- A recorded failback drill proves no data divergence and no split-brain.
- Monitoring alerts on replication lag, failed backups and unhealthy readiness.
- Independent Security, Database and Operations review of the plan and drills.

These criteria are `NOT IMPLEMENTED`. They are the gate for claiming geographic
resilience.

## Consequences

Positive:

- The prototype architecture does not need a redesign to add a second site.
- Stateless instances, server-side sessions and storage abstraction keep the
  recovery path viable.
- Backups are treated as a separate, testable control.

Trade-offs:

- Multi-region infrastructure is deliberately deferred to control cost.
- Controlled failover is slower than automatic failover but safer against
  split-brain and conflicting writes.
- Real resilience claims require drills and evidence, not configuration alone.
