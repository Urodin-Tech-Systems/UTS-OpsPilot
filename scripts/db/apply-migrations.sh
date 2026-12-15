#!/usr/bin/env sh
#
# Apply the reviewed SQL migrations in ascending order and verify the ledger.
#
# This is deliberately a small, forward-only runner, not a migration framework:
#   * it never edits, skips or re-runs a recorded migration;
#   * it applies every checked-in file whose version is missing from
#     public.schema_migrations;
#   * it fails if a previously recorded version has no checked-in file, so a
#     release cannot silently drift from the ledger;
#   * it never deletes a database or rolls a migration back.
#
# Connection settings use the standard libpq environment variables
# (PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE). Run `--check` to verify the
# ledger without applying anything.
#
# The script is POSIX sh so it also runs inside postgres:16-alpine:
#
#   docker exec -e PGUSER=postgres -e PGDATABASE=opspilot \
#     -e MIGRATIONS_DIR=/migrations <container> sh /scripts/db/apply-migrations.sh
#
# It must not be run against production without the approved change record and
# a verified backup; see docs/operations/RUNBOOK-003-database-migration-and-restore-drill.md.

set -eu

MODE="apply"
case "${1:-}" in
  "")
    ;;
  "--check")
    MODE="check"
    ;;
  *)
    printf 'usage: %s [--check]\n' "$0" >&2
    exit 2
    ;;
esac

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)
MIGRATIONS_DIR=${MIGRATIONS_DIR:-"$ROOT_DIR/infra/db/migrations"}
PSQL=${PSQL:-psql}

fail() {
  printf 'migration error: %s\n' "$*" >&2
  exit 1
}

[ -d "$MIGRATIONS_DIR" ] || fail "migrations directory not found: $MIGRATIONS_DIR"

if ! "$PSQL" -v ON_ERROR_STOP=1 -tA -c 'SELECT 1' >/dev/null 2>&1; then
  fail "cannot connect to PostgreSQL; check PG* settings"
fi

working_dir=$(mktemp -d "${TMPDIR:-/tmp}/opspilot-migrations.XXXXXX") \
  || fail "cannot create a temporary directory"
applied_file="$working_dir/applied"
: > "$applied_file"
trap 'rm -rf "$working_dir"' EXIT INT TERM

ledger_exists=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA \
    -c "SELECT to_regclass('public.schema_migrations') IS NOT NULL"
)
if [ "$ledger_exists" = "t" ]; then
  "$PSQL" -v ON_ERROR_STOP=1 -tA \
    -c "SELECT version FROM public.schema_migrations ORDER BY version" > "$applied_file"
fi

summary_applied=0
summary_recorded=0
pending=0

for file in "$MIGRATIONS_DIR"/*.sql; do
  [ -e "$file" ] || fail "no migration files found in $MIGRATIONS_DIR"
  version=$(basename "$file" .sql)

  # The version is interpolated into SQL below; accept only the checked-in
  # naming shape (four digits, underscore, lowercase name) so a stray or
  # hostile filename can never reach the ledger queries (DB-CL-12).
  case "$version" in
    [0-9][0-9][0-9][0-9]_[a-z0-9_]*)
      ;;
    *)
      fail "migration filename does not match the expected version pattern: $file"
      ;;
  esac

  if grep -Fxq "$version" "$applied_file"; then
    summary_recorded=$((summary_recorded + 1))
    continue
  fi

  pending=$((pending + 1))
  if [ "$MODE" = "check" ]; then
    printf 'pending: %s\n' "$version" >&2
    continue
  fi

  printf 'applying: %s\n' "$version"
  "$PSQL" -v ON_ERROR_STOP=1 -q -f "$file"

  recorded=$(
    "$PSQL" -v ON_ERROR_STOP=1 -tA \
      -c "SELECT 1 FROM public.schema_migrations WHERE version = '$version'"
  )
  [ "$recorded" = "1" ] || fail "$version did not record itself in schema_migrations"
  printf '%s\n' "$version" >> "$applied_file"
  summary_applied=$((summary_applied + 1))
done

while IFS= read -r version; do
  [ -n "$version" ] || continue
  [ -f "$MIGRATIONS_DIR/$version.sql" ] \
    || fail "schema_migrations records '$version' but no matching migration file exists"
done < "$applied_file"

if [ "$MODE" = "check" ]; then
  if [ "$pending" -ne 0 ]; then
    fail "$pending migration(s) are not applied"
  fi
  printf 'ok: all %s recorded migration(s) are applied and present\n' "$summary_recorded"
  exit 0
fi

printf 'ok: %s already recorded, %s applied, ledger verified\n' \
  "$summary_recorded" "$summary_applied"
