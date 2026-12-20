# OpsPilot documentation

This documentation is written for people evaluating the engineering work, developers contributing to the product, and operators who need to understand how the current system behaves. It separates what is in the code from what remains a design decision.

**Current baseline:** MVP 1, MVP 2 and MVP 3 are merged into `main`. The baseline is the merge of PR #14, commit `0fc05b7` (20 December 2026), tagged `v0.4.0-mvp3-internal.2`. MVP 4 is the next development milestone. OpsPilot is not deployed as a production service.

## Start here

| If you are… | Read this |
|---|---|
| A recruiter, technical reviewer or collaborator | [Root README](../README.md), then [MVP 3 acceptance evidence](quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md) |
| New to the product | [Product scope](product/MVP-SCOPE.md) and [guided demo](demo/GUIDED-DEMO.md) |
| Setting up the project | [Local setup](setup/README.md) and [database guide](../infra/db/README.md) |
| Working on architecture | [Architecture overview](architecture/README.md) and the numbered ADRs |
| Operating the worker or email | [Operations index](operations/README.md) |
| Reviewing security | [Security index](security/README.md) |
| Checking tests and release evidence | [Quality index](quality/README.md) |

## Current status

MVP 3 completed the product foundation and operational workflows needed to begin MVP 4 development. The [MVP 4 implementation brief](product/MVP4-IMPLEMENTATION-BRIEF.md) records the recommended collector model, technical boundaries, work packages and acceptance gates. MVP 3 delivered: tenant-scoped inventory, service registry, monitoring event intake, incident workflows, notifications, reporting, integrations, bounded automation, a separate worker, email administration and customer onboarding readiness.

The recorded acceptance work includes automated tests, a real Keycloak login and service-discovery exercise, and a controlled live SMTP adapter test with inbox receipt confirmed. The full totals and limits are in the [MVP 3 acceptance report](quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md). Do not use historical test counts in older milestone documents as current totals.

## Documentation structure

- [Architecture](architecture/README.md) — implemented system boundaries, decisions and proposals.
- [Product](product/MVP-SCOPE.md) — product scope, current modules and MVP 4 direction.
- [Operations](operations/README.md) — local operation, worker, email, migrations and runbooks.
- [Security](security/README.md) — tenant isolation, identity/session controls and residual risks.
- [Quality](quality/README.md) — test strategy, acceptance evidence and historical review packages.
- [Setup](setup/README.md) — developer workstation setup and commands.
- [Demo](demo/GUIDED-DEMO.md) — demonstration workflow and environment notes.
- [Deployment](deployment/DEPLOYMENT-ARCHITECTURE.md) — deployment direction; not production approval.
- [Release history](release/OPEN-DECISIONS-AND-RESOLUTIONS.md) — decisions and milestone records.

## How to read status

- **Implemented** — code or configuration exists.
- **Verified** — a named test or operational check passed in the stated environment.
- **Not verified** — no suitable evidence has been run.
- **Proposed** — a direction or design, not a delivered capability.
- **Blocked** — a known dependency prevents verification or use.
- **Historical** — accurate for the milestone/date recorded, but not the current baseline.

A passing unit test does not prove an end-to-end workflow. A passing CI run does not approve production deployment. A design document does not prove implementation.

## Documentation maintenance

When a code change affects an API, database schema, role, permission, environment variable, integration, deployment or operator workflow, update the relevant document in the same change. Keep one current source of truth for each subject. Retain older plans and review packages where they explain decisions or evidence, but label them historical when superseded.

Never add credentials, access tokens, private keys, customer records or unredacted operational logs. Use synthetic examples.
