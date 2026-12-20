# Continuous integration

**Current workflow:** [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)
**Current status:** The final MVP 3 acceptance run passed all four jobs.

## What CI checks

The workflow runs the repository's automated verification in disposable GitHub-hosted environments. The current jobs are:

1. **Backend checks** — Python dependency/quality checks, backend tests, database migration/integration and backup/restore-related verification.
2. **Frontend checks** — dependency installation, lint, TypeScript checks and frontend unit tests/build checks.
3. **Browser E2E checks** — Playwright browser workflows against an isolated test environment.
4. **Nginx E2E checks** — reverse-proxy and ingress behaviour, including relevant security/header checks.

CI is a verification pipeline. It does not deploy the application, migrate a persistent customer database or approve a production release.

## Latest recorded result

The final MVP 3 acceptance workflow is [run #50511006992](https://github.com/Urodin-Tech-Systems/UTS-OpsPilot/actions/runs/50511006992). All four jobs completed successfully:

| Job | Result |
|---|---|
| Backend checks | Success |
| Frontend checks | Success |
| Browser E2E checks | Success |
| Nginx E2E checks | Success |

The associated acceptance evidence and local suite totals are in the [MVP 3 report](../quality/MVP3-FINAL-AUTOMATED-ACCEPTANCE-2026-12-19.md).

## Local checks

Run commands from the repository root unless the command says otherwise. The exact scripts and dependency versions are defined by the repository manifests and workflow.

Typical checks:

```powershell
uv run ruff check apps/api tests
uv run pytest -q
Set-Location apps/web
npm ci
npm run lint
npm run typecheck
npm run test:unit
npm run build
```

PostgreSQL integration suites and browser E2E need the isolated database/services described in the workflow and local setup documentation. Do not point them at the persistent demo database.

## Release discipline

- A green CI run is required evidence, not a production approval.
- Review the exact commit SHA and all job conclusions.
- Do not ignore skipped tests; record why they are skipped.
- Use disposable databases and synthetic identities.
- Do not store secrets in workflow logs or repository files.
- Keep deployment separate from verification. This workflow has no production deployment step.
