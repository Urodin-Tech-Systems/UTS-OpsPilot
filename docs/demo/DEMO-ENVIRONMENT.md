# OpsPilot demonstration environment

> **Local demonstration only.** This stack uses synthetic data, self-signed TLS and published demonstration credentials. Never use it with real tenant data or expose it beyond a controlled local machine. It is not a production deployment path.
>
> **Current environment note (19 December 2026):** the persistent local demo stack is a legacy environment and its database predates the current email-provider schema. A repeat read-only smoke test authenticated but exposed an inventory pagination issue on the legacy stack. Do not treat it as a clean demonstration of the current MVP 3 baseline until it has been safely refreshed and re-accepted. Do not delete its volumes or reset its database as part of this documentation work.

## What it is

A local Compose profile for demonstrating OpsPilot with synthetic organisations, identities and inventory. It includes PostgreSQL, Keycloak, FastAPI, Next.js and Nginx. The exact Compose service definitions and environment variables are in `compose.yaml`, `.env.demo.example` and `scripts/demo/demo.sh`.

## Prerequisites

- Docker Engine/Desktop with Compose v2 running.
- The required local ports available.
- Local-only environment values and synthetic data.

## Start

From Git Bash or another POSIX shell at the repository root:

```sh
bash scripts/demo/demo.sh up
bash scripts/demo/demo.sh health
```

Open `https://localhost:8443` and accept the self-signed certificate warning only for this local environment.

Before refreshing an existing demo environment, inspect its Compose project, named volumes, database migration ledger and current data. Back up any persistent data that must be retained. Use the current migration runner; do not rely on migration numbers copied from an older guide.

## Demo identities

The imported Keycloak realm contains synthetic demonstration identities:

| Username | Role |
|---|---|
| `demo.admin` | Owner |
| `demo.user` | Member |
| `demo.viewer` | Viewer |

Credentials are defined in the local demo realm/seed configuration. They are public demo-only values and must never be reused elsewhere.

## Demo boundary

Keycloak runs in development mode and the application uses local self-signed TLS. This is useful for exercising the OIDC and application workflows; it is not a production identity or TLS setup. See the [guided demo](GUIDED-DEMO.md), noting the legacy-stack caveat above.
