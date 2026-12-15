# OpsPilot Demonstration Environment

> **Local demonstration only.** This stack uses synthetic data, self-signed
> TLS and published demonstration credentials. Never use it with real tenant
> data, never expose it beyond your own machine, and never reuse its secrets
> anywhere else. It is not a production deployment path.

## What it is

A one-command, reproducible full stack for showing OpsPilot to customers,
partners and reviewers:

| Service | Image / build | Reachable from |
|---|---|---|
| `db` | `postgres:16-alpine` (existing service, loopback only) | host loopback + demo network |
| `keycloak` | `quay.io/keycloak/keycloak:26.3.2`, realm `opspilot-demo` imported from `infra/keycloak/realm-opspilot-demo.json` | host loopback (`KEYCLOAK_PORT`, default 8081) |
| `api` | `apps/api/Dockerfile` (FastAPI/uvicorn) | demo network only (not published) |
| `web` | `apps/web/Dockerfile` (Next.js standalone) | demo network only (not published) |
| `nginx` | existing `infra/nginx/Dockerfile` | host loopback HTTP 8080 → HTTPS 8443 (self-signed) |

All demo services run under the Compose `demo` profile, so the default
`docker compose up` (PostgreSQL only, used by CI/development) is unchanged.
The demo project name is `opspilot-demo`, isolating its containers/volumes
from other OpsPilot work.

Browser traffic flows: browser → Nginx (TLS) → Next.js same-origin API proxy
→ FastAPI → PostgreSQL (RLS). Login redirects the browser to the Keycloak
issuer at `http://localhost:8081/realms/opspilot-demo`; the API validates the
ID token (signature, issuer, audience, nonce) and PKCE exactly as in the
Release 0.2A configuration — there is no demo login bypass. Inside the demo
network the API resolves that same `localhost` issuer via
`extra_hosts: localhost:host-gateway`, so discovery, token and JWKS requests
reach the loopback-published Keycloak while the issuer string the browser
sees stays identical.

## Prerequisites

- Docker Engine/Desktop with Compose v2.
- ~1 GB free disk for images on first build.
- Ports 8080, 8081, 8443 and 55432 free on loopback (configurable in
  `.env.demo`; **keep Keycloak on 8081 and Nginx HTTPS on 8443** unless you
  also edit the redirect URI in `infra/keycloak/realm-opspilot-demo.json`
  and the demo issuer in `scripts/demo/seed-demo.sql`).

## Startup (one command)

From Git Bash on Windows, or any POSIX shell on Linux/macOS:

```sh
bash scripts/demo/demo.sh up
```

This creates `.env.demo` from `.env.demo.example` if missing, generates a
local self-signed certificate if needed, builds and starts every service,
provisions database roles, applies migrations 0001–0011, seeds the demo data
and waits for health checks. PowerShell users can run the equivalent
`docker compose --env-file .env.demo --profile demo up -d --build` followed
by the `migrate` and `seed` script commands from Git Bash.

Then open **https://localhost:8443** and accept the self-signed certificate
warning (local demo only).

For a connected, narrated tour of the whole product — sign-in, inventory,
member administration, an asset transfer, the audit dashboard and CSV
export — follow the [guided demo walkthrough](GUIDED-DEMO.md).

## Demonstration login

| Username | Password | Demo organisation role |
|---|---|---|
| `demo.admin` | `demo-admin-password` | owner |
| `demo.user` | `demo-user-password` | member |
| `demo.viewer` | `demo-viewer-password` | viewer (read-only) |

These are synthetic identities in the imported Keycloak realm. The seed
(`scripts/demo/seed-demo.sql`) pre-provisions the matching accounts using the
same fixed user IDs, so normal OIDC session and membership resolution applies.
Do not change these passwords in the realm file without also updating the
seed's external-identity subjects.

Signing out terminates both sessions: OpsPilot revokes its server-side
session and redirects the browser to Keycloak's end-session endpoint
with the signed-in ID token as `id_token_hint` and
`post_logout_redirect_uri=https://localhost:8443/` (registered on the demo
client as `https://localhost:8443/*`), so the next sign-in in the same
browser presents a fresh Keycloak login instead of silently resuming the
previous identity. Account switching between `demo.admin`, `demo.user`
and `demo.viewer` therefore works in one browser window without clearing
cookies manually. The API configures this with `OIDC_POST_LOGOUT_URL`
(see `compose.yaml`); the ID token itself is stored only as server-side
ciphertext on the session row (migration `0012_oidc_logout_hint`) and is
cleared on revocation.

## Seeded demonstration data

One organisation (`UTS Demo Organisation`, slug `demo-org`) with:

- 3 sites: Demo HQ, Lilongwe Office, Primary Data Centre.
- 25 synthetic assets across server/network/storage/endpoint/other types and
  active/maintenance/archived statuses.

Re-running `bash scripts/demo/demo.sh seed` is safe and idempotent — stable
UUIDs plus `ON CONFLICT DO NOTHING` mean no duplicates.

## Day-to-day commands

```sh
bash scripts/demo/demo.sh status  # container status
bash scripts/demo/demo.sh health   # endpoint health summary
bash scripts/demo/demo.sh seed     # re-seed (idempotent)
bash scripts/demo/demo.sh migrate  # provision roles + pending migrations
bash scripts/demo/demo.sh down     # stop stack, keep demo data volumes
docker compose --env-file .env.demo --profile demo logs -f api web
```

## Browser acceptance test (optional, opt-in)

With the demo stack running, the real Keycloak OIDC login and inventory
workflow can be exercised end-to-end (it is skipped unless `E2E_DEMO=1`,
because CI runs against the OIDC stub instead):

```sh
cd apps/web
E2E_DEMO=1 E2E_NGINX_PROXY=1 E2E_BASE_URL=https://localhost:8443 \
  E2E_IGNORE_HTTPS_ERRORS=1 npx playwright test e2e/demo.spec.ts
```

On Windows PowerShell set the same variables with `$env:E2E_DEMO="1"` etc.
The test signs in as `demo.admin`, selects the demo organisation, verifies
the three sites, pages through all 25 seeded assets (20 + 5), and opens an
asset's details.

## Reset (destructive — destroys demo data)

Ordinary startup/shutdown never deletes data. To wipe the demonstration
database and Keycloak data volumes you must deliberately confirm:

```sh
DEMO_CONFIRM_RESET=destroy-demo-data bash scripts/demo/demo.sh reset
```

This runs `docker compose down -v` for the `opspilot-demo` project only.
Run `up` afterwards for a fresh environment.

## Configuration

`.env.demo` (gitignored, created from `.env.demo.example`) holds every demo
secret. Values there are synthetic placeholders for local use only. The
database passwords must be at least 16 characters (enforced by the existing
provisioning script); the OIDC state and session CSRF secrets must be at
least 32 bytes and different from each other.

## Limitations

- Self-signed TLS certificate (browser warning expected).
- Keycloak runs in `start-dev` mode with a file database — demo recovery
  only, not a reference IdP deployment.
- Fixed demo ports/issuer in the realm import and seed (see Prerequisites).
- Synthetic data only; no production data path exists in this stack.
- Restart recovery (`down` then `up`, volumes preserved) is verified.
  A pristine empty-volume bootstrap has not been separately verified;
  run the destructive `reset` only on a disposable local demo to test it.
