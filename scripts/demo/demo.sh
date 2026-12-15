#!/usr/bin/env sh
#
# OpsPilot demonstration environment operator script (LOCAL DEMO ONLY).
#
#   scripts/demo/demo.sh up       Build and start the full demo stack, then
#                                 provision roles, apply migrations and seed
#                                 deterministic synthetic data. Idempotent.
#   scripts/demo/demo.sh migrate  Provision roles + apply pending migrations.
#   scripts/demo/demo.sh seed     Re-run the idempotent demo seed only.
#   scripts/demo/demo.sh health   Poll/report endpoint health.
#   scripts/demo/demo.sh status   Show container status.
#   scripts/demo/demo.sh down     Stop the demo stack (keeps demo data).
#   scripts/demo/demo.sh reset    DESTROY all demo data, then stop. Requires
#                                 DEMO_CONFIRM_RESET=destroy-demo-data.
#
# Configuration comes from .env.demo (copied from .env.demo.example on first
# run). Every credential is synthetic and local-only. Never point this stack
# at real data or use outside a disposable local demonstration.
# On Windows, run this script from Git Bash.

set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)
cd "$ROOT_DIR"

ENV_FILE=${ENV_FILE:-.env.demo}
if [ ! -f "$ENV_FILE" ]; then
  cp .env.demo.example "$ENV_FILE"
  printf 'Created %s from .env.demo.example (synthetic local demo values).\n' "$ENV_FILE"
fi

# shellcheck disable=SC1090
set -a
. "./$ENV_FILE"
set +a

export COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME:-opspilot-demo}
KEYCLOAK_PORT=${KEYCLOAK_PORT:-8081}
NGINX_HTTPS_PORT=${NGINX_HTTPS_PORT:-8443}
NGINX_HTTP_PORT=${NGINX_HTTP_PORT:-8080}
DEMO_ISSUER="http://localhost:${KEYCLOAK_PORT}/realms/opspilot-demo"

compose() {
  docker compose --env-file "$ENV_FILE" --profile demo "$@"
}

ensure_cert() {
  cert_dir="infra/nginx/certs"
  if [ -f "$cert_dir/dev.crt" ] && [ -f "$cert_dir/dev.key" ]; then
    return 0
  fi
  mkdir -p "$cert_dir"
  if command -v openssl >/dev/null 2>&1; then
    openssl req -x509 -newkey rsa:2048 -nodes \
      -keyout "$cert_dir/dev.key" -out "$cert_dir/dev.crt" \
      -days 30 -subj "/CN=localhost" \
      -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" >/dev/null 2>&1
    printf 'Generated local-only self-signed certificate in %s\n' "$cert_dir"
  elif command -v python3 >/dev/null 2>&1; then
    python3 scripts/proxy/generate-dev-cert.py --output-dir "$cert_dir"
  elif command -v python >/dev/null 2>&1; then
    python scripts/proxy/generate-dev-cert.py --output-dir "$cert_dir"
  else
    printf 'error: no dev certificate and neither openssl nor python is available to generate one\n' >&2
    exit 1
  fi
}

provision_and_migrate() {
  printf 'Provisioning database roles (idempotent)...\n'
  compose exec -T db sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /provision/10_provision_roles.sql'
  printf 'Applying migrations...\n'
  compose exec -T db sh -c \
    'PGUSER="$POSTGRES_USER" PGDATABASE="$POSTGRES_DB" MIGRATIONS_DIR=/migrations sh /opt/opspilot-scripts/db/apply-migrations.sh'
}

seed() {
  printf 'Seeding demonstration data (idempotent)...\n'
  compose exec -T db sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 \
       -v demo_issuer="'"$DEMO_ISSUER"'" \
       -f /opt/opspilot-scripts/demo/seed-demo.sql'
  compose exec -T db sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA -c \
       "SELECT '\''organisations='\'' || count(*) FROM organisations; \
        SELECT '\''sites='\'' || count(*) FROM sites; \
        SELECT '\''assets='\'' || count(*) FROM assets;"'
}

check_url() {
  # $1 label, $2 url, $3 insecure flag (for the self-signed demo cert)
  if [ "$3" = "insecure" ]; then
    curl -fsSk --max-time 5 "$2" >/dev/null 2>&1
  else
    curl -fsS --max-time 5 "$2" >/dev/null 2>&1
  fi
  if [ $? -eq 0 ]; then
    printf '  OK   %s  %s\n' "$1" "$2"
    return 0
  fi
  printf '  FAIL %s  %s\n' "$1" "$2"
  return 1
}

health() {
  printf 'Demonstration health checks:\n'
  ok=0
  check_url "keycloak" "http://localhost:${KEYCLOAK_PORT}/realms/opspilot-demo/.well-known/openid-configuration" plain || ok=1
  check_url "nginx" "https://localhost:${NGINX_HTTPS_PORT}/nginx-health" insecure || ok=1
  check_url "api-ready(via nginx)" "https://localhost:${NGINX_HTTPS_PORT}/api/v1/health/ready" insecure || ok=1
  check_url "web" "https://localhost:${NGINX_HTTPS_PORT}/" insecure || ok=1
  return $ok
}

wait_healthy() {
  printf 'Waiting for services to become healthy...\n'
  attempts=0
  while [ $attempts -lt 60 ]; do
    if health >/dev/null 2>&1; then
      return 0
    fi
    attempts=$((attempts + 1))
    sleep 5
  done
  printf 'error: services did not become healthy in time; inspect with:\n' >&2
  printf '  docker compose --env-file %s --profile demo ps\n' "$ENV_FILE" >&2
  printf '  docker compose --env-file %s --profile demo logs\n' "$ENV_FILE" >&2
  return 1
}

case "${1:-}" in
  up)
    ensure_cert
    compose up -d --build
    provision_and_migrate
    seed
    wait_healthy
    health
    printf '\nOpsPilot demonstration is running:\n'
    printf '  Web app:   https://localhost:%s\n' "$NGINX_HTTPS_PORT"
    printf '  Keycloak:  http://localhost:%s (realm: opspilot-demo)\n' "$KEYCLOAK_PORT"
    printf '  Demo users: demo.admin / demo.user / demo.viewer (passwords in docs/demo/DEMO-ENVIRONMENT.md)\n'
    printf 'Accept the self-signed certificate warning in your browser (local demo only).\n'
    ;;
  migrate)
    provision_and_migrate
    ;;
  seed)
    seed
    ;;
  health)
    health
    ;;
  status)
    compose ps
    ;;
  down)
    compose down
    ;;
  reset)
    if [ "${DEMO_CONFIRM_RESET:-}" != "destroy-demo-data" ]; then
      printf 'Refusing to destroy demonstration data.\n' >&2
      printf 'Re-run with: DEMO_CONFIRM_RESET=destroy-demo-data %s reset\n' "$0" >&2
      exit 2
    fi
    printf 'Resetting demonstration environment: removing demo containers AND volumes (demo data destroyed)...\n'
    compose down -v
    printf 'Demo reset complete. Run "%s up" for a fresh environment.\n' "$0"
    ;;
  *)
    printf 'usage: %s [up|migrate|seed|health|status|down|reset]\n' "$0" >&2
    exit 2
    ;;
esac
