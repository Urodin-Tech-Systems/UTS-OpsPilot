# OpsPilot web application

The web application is the organisation-facing workspace for OpsPilot. It is built with Next.js, React and TypeScript and communicates with FastAPI through a same-origin API proxy.

## Run locally

From the repository root, follow [Local development setup](../../docs/setup/README.md). Once the API and database are available:

```powershell
Set-Location apps/web
npm ci
npm run dev
```

Set `OPSPILOT_API_BASE_URL` when the API is not running at the default local origin. The browser calls the same-origin proxy; it does not connect directly to a separate API origin.

## Checks

```powershell
npm run lint
npm run typecheck
npm run test:unit
npm run build
```

Playwright browser tests and the required isolated services are documented in [CI](../../docs/operations/CI.md) and [local setup](../../docs/setup/README.md).
