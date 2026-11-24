# OpsPilot web

Next.js and TypeScript application shell for OpsPilot.

## Run locally

```sh
npm install
npm run dev
```

The API readiness card polls `GET /api/v1/health/ready` on the web app. That route forwards the request to the FastAPI service, avoiding browser cross-origin restrictions. The server uses `http://localhost:8000` by default; set `OPSPILOT_API_BASE_URL` to the FastAPI origin when it runs elsewhere. A reachable API with an unavailable database, an unreachable API, and an unexpected response are presented as distinct states.

## Checks

```sh
npm run lint
npm run typecheck
npm run build
```
