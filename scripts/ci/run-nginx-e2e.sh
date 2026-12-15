#!/usr/bin/env bash
#
# Run the Nginx reverse-proxy integration gate (E2E-PROXY-002) against a
# disposable local stack.
#
# The script is intentionally self-contained so GitHub Actions and a Linux
# shell use the same path. It does not start, stop or modify any pre-existing
# container: every container it creates has an opspilot-nginx-e2e* name and is
# removed on exit. The local image and gitignored certificate are left in place
# for reuse.
#
# Prerequisites:
#   - Docker daemon
#   - Node.js/npm and the frontend dependencies (`npm ci` in apps/web)
#   - Python dependencies (`uv sync --locked --extra dev`)
#   - Playwright Chromium (`npx playwright install --with-deps chromium`)
#
# It performs a real authenticated write through Nginx, so it only ever points
# at the disposable database created here.

set -euo pipefail

# Git Bash on some Windows installations converts container paths such as
# /etc/nginx/certs. Do not disable conversion globally: it also stops Git Bash
# from mapping /dev/null for native curl, which breaks `curl -o /dev/null`.
# The one command that needs bare container paths (the migration runner) sets
# MSYS_NO_PATHCONV=1 inline below.
if [ "${OSTYPE:-}" = "msys" ]; then
  export MSYS_NO_PATHCONV=1
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

DB_CONTAINER="${E2E_DB_CONTAINER:-opspilot-nginx-e2e-db}"
NGINX_CONTAINER="${E2E_NGINX_CONTAINER:-opspilot-nginx-e2e}"
MISSING_NGINX_CONTAINER="${E2E_NGINX_MISSING_CONTAINER:-opspilot-nginx-e2e-missing}"
INVALID_NGINX_CONTAINER="${E2E_NGINX_INVALID_CONTAINER:-opspilot-nginx-e2e-invalid}"
RATE_LIMIT_NGINX_CONTAINER="${E2E_NGINX_RATE_LIMIT_CONTAINER:-opspilot-nginx-e2e-ratelimit}"
NGINX_IMAGE="${E2E_NGINX_IMAGE:-opspilot-nginx-e2e:local}"

DB_PORT="${E2E_NGINX_DB_PORT:-55434}"
API_PORT="${E2E_NGINX_API_PORT:-8011}"
STUB_PORT="${E2E_NGINX_STUB_PORT:-9000}"
WEB_PORT="${E2E_NGINX_WEB_PORT:-3011}"
MISSING_WEB_PORT="${E2E_NGINX_MISSING_WEB_PORT:-3012}"
INVALID_WEB_PORT="${E2E_NGINX_INVALID_WEB_PORT:-3013}"
HTTP_PORT="${E2E_NGINX_HTTP_PORT:-8080}"
HTTPS_PORT="${E2E_NGINX_HTTPS_PORT:-8443}"
MISSING_HTTPS_PORT="${E2E_NGINX_MISSING_HTTPS_PORT:-8444}"
INVALID_HTTPS_PORT="${E2E_NGINX_INVALID_HTTPS_PORT:-8445}"
RATE_LIMIT_HTTPS_PORT="${E2E_NGINX_RATE_LIMIT_HTTPS_PORT:-8446}"

PUBLIC_ORIGIN="https://localhost:${HTTPS_PORT}"

APP_DB_PASSWORD="e2e-app-password-2026"
AUTH_DB_PASSWORD="e2e-auth-password-2026"
CONTROL_DB_PASSWORD="e2e-control-password-2026"
POSTGRES_ADMIN_PASSWORD="e2e-postgres-admin-2026"
CLIENT_ID="opspilot-e2e"
CLIENT_SECRET="e2e-client-secret-2026"
OIDC_STATE_SECRET="e2e-oidc-state-secret-0123456789abcdef"
SESSION_CSRF_SECRET="e2e-session-csrf-secret-0123456789abcdef"

LOG_DIR="${TMPDIR:-/tmp}/opspilot-nginx-e2e"
mkdir -p "$LOG_DIR"

if [ -x "$ROOT/.venv/bin/python" ]; then
  PYTHON_BIN="${PYTHON_BIN:-$ROOT/.venv/bin/python}"
elif [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
  PYTHON_BIN="${PYTHON_BIN:-$ROOT/.venv/Scripts/python.exe}"
else
  PYTHON_BIN="${PYTHON_BIN:-python3}"
fi

if command -v cygpath >/dev/null 2>&1; then
  HOST_ROOT="$(cygpath -m "$ROOT")"
else
  HOST_ROOT="$ROOT"
fi

WEB_PID=""
API_PID=""
STUB_PID=""
MISSING_WEB_PID=""
INVALID_WEB_PID=""

say() {
  printf '\n==> %s\n' "$*"
}

fail() {
  printf '::error::%s\n' "$*" >&2
  exit 1
}

stop_process() {
  local pid="${1:-}"
  [ -n "$pid" ] || return 0
  # `kill` works for both native Linux processes and the Windows processes
  # Git Bash spawns. `taskkill` is only a last resort: a Cygwin/MSYS PID is not
  # always a Windows PID, and `wait` on a surviving process blocks forever.
  kill "$pid" >/dev/null 2>&1 || true
  for _ in 1 2 3 4 5; do
    kill -0 "$pid" >/dev/null 2>&1 || break
    sleep 1
  done
  if kill -0 "$pid" >/dev/null 2>&1 && command -v taskkill >/dev/null 2>&1; then
    taskkill /F /T /PID "$pid" >/dev/null 2>&1 || true
  fi
  wait "$pid" >/dev/null 2>&1 || true
}

show_diagnostics() {
  say "Diagnostics"
  for container in "$DB_CONTAINER" "$NGINX_CONTAINER" "$MISSING_NGINX_CONTAINER" "$INVALID_NGINX_CONTAINER" "$RATE_LIMIT_NGINX_CONTAINER"; do
    if docker inspect "$container" >/dev/null 2>&1; then
      printf -- '--- docker logs %s (last 80 lines) ---\n' "$container"
      docker logs --tail 80 "$container" 2>&1 || true
    fi
  done
  for log in "$LOG_DIR"/*.log; do
    [ -f "$log" ] || continue
    printf -- '--- %s (last 80 lines) ---\n' "$log"
    tail -n 80 "$log" || true
  done
}

cleanup() {
  local status=$?
  trap - EXIT INT TERM
  set +e
  if [ "$status" -ne 0 ]; then
    show_diagnostics
  fi
  stop_process "$MISSING_WEB_PID"
  stop_process "$INVALID_WEB_PID"
  stop_process "$WEB_PID"
  stop_process "$API_PID"
  stop_process "$STUB_PID"
  for container in "$NGINX_CONTAINER" "$MISSING_NGINX_CONTAINER" "$INVALID_NGINX_CONTAINER" "$RATE_LIMIT_NGINX_CONTAINER" "$DB_CONTAINER"; do
    docker rm -f "$container" >/dev/null 2>&1 || true
  done
  exit "$status"
}
trap cleanup EXIT INT TERM

wait_http() {
  local url="$1"
  local timeout="${2:-120}"
  local insecure="${3:-}"
  local deadline=$((SECONDS + timeout))
  local curl_args=(-fsS --max-time 5)
  if [ "$insecure" = "insecure" ]; then
    curl_args+=(-k)
  fi
  while [ "$SECONDS" -lt "$deadline" ]; do
    if curl "${curl_args[@]}" "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  fail "Timed out waiting for $url"
}

wait_db() {
  local deadline=$((SECONDS + 120))
  while [ "$SECONDS" -lt "$deadline" ]; do
    if docker exec "$DB_CONTAINER" pg_isready -U postgres -d opspilot >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  fail "PostgreSQL did not become ready"
}

expect_status() {
  local expected="$1"
  local actual="$2"
  local description="$3"
  if [ "$actual" != "$expected" ]; then
    fail "$description: expected HTTP $expected, got $actual"
  fi
  printf 'ok: %s (HTTP %s)\n' "$description" "$actual"
}

say "Checking prerequisites"
for tool in docker curl npm npx; do
  command -v "$tool" >/dev/null 2>&1 || fail "$tool is required but was not found on PATH"
done
docker info >/dev/null 2>&1 || fail "Docker daemon is not available"
"$PYTHON_BIN" -c 'import uvicorn, cryptography, psycopg' \
  || fail "Python environment is missing required dependencies"
say "Using Python: $PYTHON_BIN"

say "Removing only stale opspilot-nginx-e2e resources"
for container in "$NGINX_CONTAINER" "$MISSING_NGINX_CONTAINER" "$INVALID_NGINX_CONTAINER" "$RATE_LIMIT_NGINX_CONTAINER" "$DB_CONTAINER"; do
  docker rm -f "$container" >/dev/null 2>&1 || true
done

say "Starting disposable PostgreSQL on 127.0.0.1:${DB_PORT}"
docker run -d --name "$DB_CONTAINER" \
  -e POSTGRES_DB=opspilot \
  -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD="$POSTGRES_ADMIN_PASSWORD" \
  -p "127.0.0.1:${DB_PORT}:5432" \
  -v "${HOST_ROOT}/infra/db/migrations:/migrations:ro" \
  -v "${HOST_ROOT}/scripts:/scripts:ro" \
  postgres:16-alpine >/dev/null
wait_db

say "Provisioning roles and applying all discovered migrations"
docker exec -i \
  -e APP_DB_PASSWORD="$APP_DB_PASSWORD" \
  -e AUTH_DB_PASSWORD="$AUTH_DB_PASSWORD" \
  -e CONTROL_DB_PASSWORD="$CONTROL_DB_PASSWORD" \
  -e POSTGRES_DB=opspilot \
  "$DB_CONTAINER" psql -U postgres -d opspilot -v ON_ERROR_STOP=1 -q -f - \
  < infra/db/provision/10_provision_roles.sql

# MSYS/Git Bash rewrites `/migrations` and `/scripts/...` into Windows paths
# before docker sees them, so disable that conversion for this call only.
MSYS_NO_PATHCONV=1 docker exec \
  -e PGUSER=postgres \
  -e PGDATABASE=opspilot \
  -e MIGRATIONS_DIR=/migrations \
  "$DB_CONTAINER" \
  sh -c 'exec sh /scripts/db/apply-migrations.sh'

say "Seeding synthetic fixtures"
docker exec -i "$DB_CONTAINER" psql -U postgres -d opspilot \
  -v ON_ERROR_STOP=1 -q -f - < tests/e2e/fixtures.sql

say "Starting deterministic OIDC stub and FastAPI"
OIDC_STUB_HOST=0.0.0.0 \
OIDC_STUB_PORT="$STUB_PORT" \
OIDC_STUB_ISSUER="http://localhost:${STUB_PORT}" \
OIDC_STUB_CLIENT_ID="$CLIENT_ID" \
OIDC_STUB_CLIENT_SECRET="$CLIENT_SECRET" \
  "$PYTHON_BIN" tests/e2e/oidc_stub.py > "$LOG_DIR/oidc-stub.log" 2>&1 &
STUB_PID=$!

DATABASE_URL="postgresql+psycopg://opspilot_app:${APP_DB_PASSWORD}@127.0.0.1:${DB_PORT}/opspilot" \
AUTH_DATABASE_URL="postgresql+psycopg://opspilot_auth_login:${AUTH_DB_PASSWORD}@127.0.0.1:${DB_PORT}/opspilot" \
APP_ENV=development \
OIDC_ISSUER="http://localhost:${STUB_PORT}" \
OIDC_CLIENT_ID="$CLIENT_ID" \
OIDC_CLIENT_SECRET="$CLIENT_SECRET" \
OIDC_CALLBACK_URL="${PUBLIC_ORIGIN}/api/v1/auth/oidc/callback" \
OIDC_STATE_SECRET="$OIDC_STATE_SECRET" \
SESSION_CSRF_SECRET="$SESSION_CSRF_SECRET" \
SESSION_COOKIE_SECURE=true \
PUBLIC_WEB_ORIGIN="$PUBLIC_ORIGIN" \
TRUSTED_ORIGINS="$PUBLIC_ORIGIN" \
OIDC_TOKEN_AUTH_METHOD=client_secret_basic \
  "$PYTHON_BIN" -m uvicorn opspilot_api.main:app \
    --app-dir apps/api --host 0.0.0.0 --port "$API_PORT" \
    > "$LOG_DIR/api.log" 2>&1 &
API_PID=$!

wait_http "http://127.0.0.1:${STUB_PORT}/health" 120
wait_http "http://127.0.0.1:${API_PORT}/api/v1/health/live" 180
wait_http "http://127.0.0.1:${API_PORT}/api/v1/health/ready" 120

say "Building the frontend for a production web server"
(
  cd apps/web
  NEXT_TELEMETRY_DISABLED=1 npm run build
)

say "Starting the production Next.js server on 0.0.0.0:${WEB_PORT}"
(
  cd apps/web
  OPSPILOT_PUBLIC_ORIGIN="$PUBLIC_ORIGIN" \
  OPSPILOT_API_BASE_URL="http://127.0.0.1:${API_PORT}" \
  OPSPILOT_OIDC_ISSUER="http://localhost:${STUB_PORT}" \
  NEXT_TELEMETRY_DISABLED=1 \
    exec node ./node_modules/next/dist/bin/next start \
      --hostname 0.0.0.0 --port "$WEB_PORT"
) > "$LOG_DIR/web.log" 2>&1 &
WEB_PID=$!
wait_http "http://127.0.0.1:${WEB_PORT}/api/v1/health/ready" 180

say "Generating the local-only certificate and building the Nginx image"
"$PYTHON_BIN" scripts/proxy/generate-dev-cert.py \
  --output-dir infra/nginx/certs --cert-name dev.crt --key-name dev.key
docker build -t "$NGINX_IMAGE" infra/nginx

NGINX_COMMON=(
  --add-host host.docker.internal:host-gateway
  -e SERVER_NAME=localhost
  -e TLS_CERT_NAME=dev.crt
  -e TLS_KEY_NAME=dev.key
  -v "${HOST_ROOT}/infra/nginx/certs:/etc/nginx/certs:ro"
)

say "Validating the intended Nginx configuration"
docker run --rm "${NGINX_COMMON[@]}" \
  -e WEB_UPSTREAM="host.docker.internal:${WEB_PORT}" \
  -e API_UPSTREAM="host.docker.internal:${API_PORT}" \
  "$NGINX_IMAGE" nginx -t

say "Confirming an invalid required configuration fails visibly"
if docker run --rm "${NGINX_COMMON[@]}" \
  -e WEB_UPSTREAM="host.docker.internal:${WEB_PORT}" \
  -e API_UPSTREAM="host.docker.internal:${API_PORT}" \
  -e TLS_CERT_NAME=missing.crt \
  "$NGINX_IMAGE" nginx -t > "$LOG_DIR/nginx-invalid-config.log" 2>&1; then
  fail "nginx -t accepted a missing certificate"
fi
grep -Eqi "cannot load certificate|No such file|failed" "$LOG_DIR/nginx-invalid-config.log" \
  || { cat "$LOG_DIR/nginx-invalid-config.log"; fail "Invalid Nginx configuration did not fail visibly"; }
printf 'ok: nginx -t rejected a missing certificate\n'

say "Starting Nginx on 127.0.0.1:${HTTP_PORT}/${HTTPS_PORT}"
docker run -d --name "$NGINX_CONTAINER" \
  -p "127.0.0.1:${HTTP_PORT}:80" \
  -p "127.0.0.1:${HTTPS_PORT}:443" \
  "${NGINX_COMMON[@]}" \
  -e WEB_UPSTREAM="host.docker.internal:${WEB_PORT}" \
  -e API_UPSTREAM="host.docker.internal:${API_PORT}" \
  "$NGINX_IMAGE" >/dev/null
wait_http "https://127.0.0.1:${HTTPS_PORT}/nginx-health" 90 insecure

say "Checking Nginx routing, TLS and security headers"
expect_status 200 \
  "$(curl -sS -o /dev/null -w '%{http_code}' "http://127.0.0.1:${HTTP_PORT}/nginx-health")" \
  "HTTP health endpoint"

redirect_status="$(curl -sS -o /dev/null -w '%{http_code}' "http://127.0.0.1:${HTTP_PORT}/")"
redirect_target="$(curl -sS -o /dev/null -w '%{redirect_url}' "http://127.0.0.1:${HTTP_PORT}/")"
expect_status 308 "$redirect_status" "HTTP to HTTPS redirect"
case "$redirect_target" in
  https://*) printf 'ok: redirect target is HTTPS (%s)\n' "$redirect_target" ;;
  *) fail "HTTP redirect target is not HTTPS: $redirect_target" ;;
esac

readiness="$(curl -fsSk "https://localhost:${HTTPS_PORT}/api/v1/health/ready")"
case "$readiness" in
  *'"status":"ready"'*'"database":"available"'*)
    printf 'ok: API readiness through Nginx (%s)\n' "$readiness" ;;
  *) fail "Unexpected readiness payload through Nginx: $readiness" ;;
esac

home_headers="$(curl -sSk -D - -o /dev/null "https://localhost:${HTTPS_PORT}/" | tr -d '\r')"
for header in \
  "x-content-type-options: nosniff" \
  "x-frame-options: DENY" \
  "referrer-policy: strict-origin-when-cross-origin" \
  "permissions-policy: camera=()" \
  "content-security-policy: default-src 'self'"; do
  printf '%s\n' "$home_headers" | grep -Fqi "$header" \
    || fail "Missing security header: $header"
done
server_header="$(printf '%s\n' "$home_headers" | awk -F': ' 'tolower($1)=="server"{print $2}')"
case "$server_header" in
  */*) fail "Server header exposes a version: $server_header" ;;
  *) printf 'ok: security headers present, Server="%s"\n' "$server_header" ;;
esac

say "Checking request correlation through Nginx and FastAPI"
request_id_headers="$(curl -sSk -D - -o /dev/null \
  -H "X-Request-ID: attacker-controlled" \
  "https://localhost:${HTTPS_PORT}/api/v1/health/ready" | tr -d '\r')"
request_id="$(printf '%s\n' "$request_id_headers" | awk -F': ' 'tolower($1)=="x-request-id"{print $2}')"
case "$request_id" in
  *[!0-9a-f]*|"")
    fail "Nginx/FastAPI did not return a generated correlation ID: '$request_id'" ;;
  *)
    [ "${#request_id}" -eq 32 ] \
      || fail "Nginx correlation ID is not 32 hex characters: '$request_id'" ;;
esac
printf 'ok: client X-Request-ID was replaced with %s\n' "$request_id"

say "Checking access logs exclude OIDC query material"
# /api/v1/health/ has access_log off, so use a logged route and correlate the
# Nginx access line with the request ID the browser-facing response carries.
log_sentinel="opspilot-log-probe-sentinel"
log_probe_status="$(curl -sSk -D "$LOG_DIR/log-probe.headers" -o /dev/null \
  -w '%{http_code}' \
  "https://localhost:${HTTPS_PORT}/api/v1/auth/session?probe=${log_sentinel}")"
expect_status 200 "$log_probe_status" "session probe with a sentinel query string"
log_request_id="$(tr -d '\r' < "$LOG_DIR/log-probe.headers" \
  | awk -F': ' 'tolower($1)=="x-request-id"{print $2}')"
case "$log_request_id" in
  *[!0-9a-f]*|"")
    fail "Logged probe did not return a correlation ID: '$log_request_id'" ;;
  *)
    [ "${#log_request_id}" -eq 32 ] \
      || fail "Logged probe correlation ID is not 32 hex characters" ;;
esac
sleep 1
nginx_logs="$(docker logs "$NGINX_CONTAINER" 2>&1)"
if printf '%s\n' "$nginx_logs" | grep -Fq "$log_sentinel"; then
  fail "Nginx access log contains the request query string"
fi
printf '%s\n' "$nginx_logs" | grep -Fq "request_id=${log_request_id}" \
  || fail "Nginx access log does not carry the probe's request ID"
if grep -Fq "$log_sentinel" "$LOG_DIR/api.log"; then
  fail "FastAPI log contains the request query string"
fi
grep -Fq '"path": "/api/v1/auth/session"' "$LOG_DIR/api.log" \
  || fail "FastAPI log does not contain the path-only access record"
printf 'ok: Nginx and FastAPI logs exclude query strings and remain correlated\n'

say "Running E2E-PROXY-002 through Nginx"
(
  cd apps/web
  E2E_NGINX_PROXY=1 \
  E2E_BASE_URL="$PUBLIC_ORIGIN" \
  E2E_IGNORE_HTTPS_ERRORS=1 \
  E2E_DB_CONTAINER="$DB_CONTAINER" \
  E2E_REUSE_SERVER=0 \
  OPSPILOT_API_BASE_URL="http://localhost:${API_PORT}" \
  OPSPILOT_OIDC_ISSUER="http://localhost:${STUB_PORT}" \
    npx playwright test e2e/nginx-proxy.spec.ts
)

say "Asserting E2E-PROXY-002 executed and passed (not skipped)"
(
  cd apps/web
  "$PYTHON_BIN" - test-results/results.json <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    stats = json.load(handle).get("stats", {})

expected = stats.get("expected", 0)
skipped = stats.get("skipped", 0)
unexpected = stats.get("unexpected", 0)
if (expected, skipped, unexpected) != (1, 0, 0):
    raise SystemExit(
        "expected exactly one passed test, got "
        f"expected={expected} skipped={skipped} unexpected={unexpected}"
    )
print("ok: E2E-PROXY-002 passed and was not skipped")
PY
)

say "Verifying the dedicated OIDC-start rate limit (configurable, isolated)"
docker run -d --name "$RATE_LIMIT_NGINX_CONTAINER" \
  -p "127.0.0.1:${RATE_LIMIT_HTTPS_PORT}:443" \
  "${NGINX_COMMON[@]}" \
  -e WEB_UPSTREAM="host.docker.internal:${WEB_PORT}" \
  -e API_UPSTREAM="host.docker.internal:${API_PORT}" \
  -e OIDC_START_RATE=1r/m \
  -e OIDC_START_BURST=2 \
  "$NGINX_IMAGE" >/dev/null
wait_http "https://127.0.0.1:${RATE_LIMIT_HTTPS_PORT}/nginx-health" 90 insecure

rate_limit_status() {
  curl -sSk -o /dev/null -w '%{http_code}' \
    "https://localhost:${RATE_LIMIT_HTTPS_PORT}/api/v1/auth/oidc/start"
}

# Nginx allows one request plus the configured burst, so `burst=2` admits three
# immediate starts before the bucket rejects. Assert both the allowance and the
# rejection so a broken/absent limit fails loudly.
start_statuses=""
for attempt in 1 2 3 4 5; do
  status="$(rate_limit_status)"
  start_statuses="$start_statuses $status"
  case "$attempt:$status" in
    1:302|2:302|3:302) ;;
    1:303|2:303|3:303) ;;
    4:429|5:429) ;;
    *)
      fail "OIDC start attempt $attempt returned HTTP $status (statuses:$start_statuses)"
      ;;
  esac
done
printf 'ok: OIDC start burst admitted 3 requests, then returned 429 (%s)\n' \
  "$start_statuses"

# The dedicated bucket must not throttle unrelated API or UI traffic on the
# same Nginx instance.
expect_status 200 \
  "$(curl -sSk -o /dev/null -w '%{http_code}' \
    "https://localhost:${RATE_LIMIT_HTTPS_PORT}/api/v1/health/ready")" \
  "API readiness is not affected by the OIDC start limit"
expect_status 200 \
  "$(curl -sSk -o /dev/null -w '%{http_code}' \
    "https://localhost:${RATE_LIMIT_HTTPS_PORT}/")" \
  "web traffic is not affected by the OIDC start limit"

say "Starting misconfigured web servers for fail-closed checks"
(
  cd apps/web
  # An empty value is treated as missing configuration.
  OPSPILOT_PUBLIC_ORIGIN= \
  OPSPILOT_API_BASE_URL="http://127.0.0.1:${API_PORT}" \
  OPSPILOT_OIDC_ISSUER="http://localhost:${STUB_PORT}" \
  NEXT_TELEMETRY_DISABLED=1 \
    exec node ./node_modules/next/dist/bin/next start \
      --hostname 0.0.0.0 --port "$MISSING_WEB_PORT"
) > "$LOG_DIR/web-missing.log" 2>&1 &
MISSING_WEB_PID=$!

(
  cd apps/web
  # A value with a path is not an origin and must fail closed.
  OPSPILOT_PUBLIC_ORIGIN="https://localhost:${INVALID_HTTPS_PORT}/not-an-origin" \
  OPSPILOT_API_BASE_URL="http://127.0.0.1:${API_PORT}" \
  OPSPILOT_OIDC_ISSUER="http://localhost:${STUB_PORT}" \
  NEXT_TELEMETRY_DISABLED=1 \
    exec node ./node_modules/next/dist/bin/next start \
      --hostname 0.0.0.0 --port "$INVALID_WEB_PORT"
) > "$LOG_DIR/web-invalid.log" 2>&1 &
INVALID_WEB_PID=$!

wait_http "http://127.0.0.1:${MISSING_WEB_PORT}/api/v1/health/ready" 120
wait_http "http://127.0.0.1:${INVALID_WEB_PORT}/api/v1/health/ready" 120

docker run -d --name "$MISSING_NGINX_CONTAINER" \
  -p "127.0.0.1:${MISSING_HTTPS_PORT}:443" \
  "${NGINX_COMMON[@]}" \
  -e WEB_UPSTREAM="host.docker.internal:${MISSING_WEB_PORT}" \
  -e API_UPSTREAM="host.docker.internal:${API_PORT}" \
  "$NGINX_IMAGE" >/dev/null
docker run -d --name "$INVALID_NGINX_CONTAINER" \
  -p "127.0.0.1:${INVALID_HTTPS_PORT}:443" \
  "${NGINX_COMMON[@]}" \
  -e WEB_UPSTREAM="host.docker.internal:${INVALID_WEB_PORT}" \
  -e API_UPSTREAM="host.docker.internal:${API_PORT}" \
  "$NGINX_IMAGE" >/dev/null
wait_http "https://127.0.0.1:${MISSING_HTTPS_PORT}/nginx-health" 90 insecure
wait_http "https://127.0.0.1:${INVALID_HTTPS_PORT}/nginx-health" 90 insecure

for scenario in \
  "missing:${MISSING_HTTPS_PORT}" \
  "invalid:${INVALID_HTTPS_PORT}"; do
  name="${scenario%%:*}"
  port="${scenario##*:}"
  body_file="$LOG_DIR/origin-${name}.json"
  status="$(curl -sSk -o "$body_file" -w '%{http_code}' \
    -X POST "https://localhost:${port}/api/v1/auth/logout" \
    -H "Origin: https://localhost:${port}" \
    -H "Content-Type: application/json" \
    --data '{}')"
  expect_status 503 "$status" "${name} OPSPILOT_PUBLIC_ORIGIN fails closed"
  grep -q '"ORIGIN_NOT_CONFIGURED"' "$body_file" \
    || { cat "$body_file"; fail "${name} origin check did not return ORIGIN_NOT_CONFIGURED"; }
  printf 'ok: %s configuration returned ORIGIN_NOT_CONFIGURED\n' "$name"
done

say "Checking Nginx error log excludes OIDC callback query material (SEC-OC-03)"
# Stop the web upstream so this callback request makes Nginx itself log an
# upstream error (502). Such entries normally embed the full request line,
# including the query string; the callback location logs at crit only, so
# the sentinel code/state must appear nowhere in the Nginx logs. The
# access-log side of this contract is asserted above for successful
# requests; this probe covers the upstream-error path.
stop_process "$WEB_PID"
WEB_PID=""
callback_sentinel_code="opspilot-oc03-code-sentinel"
callback_sentinel_state="opspilot-oc03-state-sentinel"
callback_probe_status="$(curl -sSk -o /dev/null -w '%{http_code}' --max-time 15 \
  "https://localhost:${HTTPS_PORT}/api/v1/auth/oidc/callback?code=${callback_sentinel_code}&state=${callback_sentinel_state}" \
  || true)"
expect_status 502 "$callback_probe_status" \
  "callback with a dead upstream exercises the Nginx error path"
sleep 1
nginx_callback_probe_logs="$(docker logs "$NGINX_CONTAINER" 2>&1)"
if printf '%s\n' "$nginx_callback_probe_logs" | grep -Fq "$callback_sentinel_code"; then
  fail "Nginx log contains the OIDC callback code on the upstream-error path"
fi
if printf '%s\n' "$nginx_callback_probe_logs" | grep -Fq "$callback_sentinel_state"; then
  fail "Nginx log contains the OIDC callback state on the upstream-error path"
fi
printf 'ok: Nginx logs exclude callback code/state on the upstream-error path\n'

say "Nginx integration gate passed"
