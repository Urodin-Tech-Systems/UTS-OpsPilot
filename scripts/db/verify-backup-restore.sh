#!/usr/bin/env sh
#
# Run a disposable logical backup/restore drill against the database selected by
# the standard libpq environment variables (PGHOST/PGPORT/PGUSER/PGPASSWORD/
# PGDATABASE).
#
# It creates a scratch database whose name must start with
# "opspilot_restore_drill", dumps the source database with pg_dump, restores it
# with pg_restore --exit-on-error, compares the migration ledger and key tables,
# and removes the scratch database. It never writes to the source database.
#
# This proves that the schema and data restore into a clean database in the
# same cluster. It is not an off-site backup, point-in-time recovery or RPO/RTO
# exercise; those remain owner decisions (see RUNBOOK-003).

set -eu

SOURCE_DB=${PGDATABASE:?PGDATABASE must name the source database}
SCRATCH_DB=${RESTORE_DRILL_DB:-opspilot_restore_drill}
PG_DUMP=${PG_DUMP:-pg_dump}
PG_RESTORE=${PG_RESTORE:-pg_restore}
CREATEDB=${CREATEDB:-createdb}
DROPDB=${DROPDB:-dropdb}
PSQL=${PSQL:-psql}

case "$SCRATCH_DB" in
  opspilot_restore_drill*) ;;
  *)
    printf 'refusing unsafe scratch database name: %s\n' "$SCRATCH_DB" >&2
    exit 2
    ;;
esac

if [ "$SCRATCH_DB" = "$SOURCE_DB" ]; then
  printf 'scratch database must differ from the source database\n' >&2
  exit 2
fi

fail() {
  printf 'restore drill error: %s\n' "$*" >&2
  exit 1
}

# A dump produced by a newer client major can carry settings the server rejects
# (for example PostgreSQL 17+ writes `SET transaction_timeout = 0`, which a 16
# server refuses). Require the client major to match the server major so the
# drill fails with an actionable message instead of a cryptic restore error.
tool_major() {
  "$1" --version | sed -n 's/.*PostgreSQL[^0-9]*\([0-9][0-9]*\).*/\1/p'
}

server_major=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SOURCE_DB" \
    -c "SELECT current_setting('server_version_num')::int / 10000"
)
dump_major=$(tool_major "$PG_DUMP")
restore_major=$(tool_major "$PG_RESTORE")

if [ -z "$server_major" ] || [ -z "$dump_major" ] || [ -z "$restore_major" ]; then
  fail "cannot determine PostgreSQL client/server major versions"
fi

if [ "$dump_major" != "$server_major" ] || [ "$restore_major" != "$server_major" ]; then
  fail "pg_dump major $dump_major and pg_restore major $restore_major must both match server major $server_major; run this drill from a client image that matches the server (for example postgres:$server_major-alpine)"
fi

printf 'client/server major: %s\n' "$server_major"

work_dir=$(mktemp -d "${TMPDIR:-/tmp}/opspilot-restore.XXXXXX") \
  || fail "cannot create a temporary directory"
dump_file="$work_dir/source.dump"

cleanup() {
  status=$?
  trap - EXIT INT TERM
  "$DROPDB" --if-exists "$SCRATCH_DB" >/dev/null 2>&1 || true
  rm -rf "$work_dir"
  exit "$status"
}
trap cleanup EXIT INT TERM

printf 'dumping: %s\n' "$SOURCE_DB"
"$PG_DUMP" --format=custom --no-password --file="$dump_file" "$SOURCE_DB"

printf 'recreating scratch database: %s\n' "$SCRATCH_DB"
"$DROPDB" --if-exists "$SCRATCH_DB" >/dev/null
"$CREATEDB" "$SCRATCH_DB"

printf 'restoring: %s\n' "$SCRATCH_DB"
"$PG_RESTORE" --exit-on-error --no-password --dbname="$SCRATCH_DB" "$dump_file"

source_versions=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SOURCE_DB" \
    -c "SELECT string_agg(version, ',' ORDER BY version) FROM public.schema_migrations"
)
restored_versions=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SCRATCH_DB" \
    -c "SELECT string_agg(version, ',' ORDER BY version) FROM public.schema_migrations"
)
[ "$source_versions" = "$restored_versions" ] \
  || fail "migration ledger mismatch: source=($source_versions) restored=($restored_versions)"

source_ledger=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SOURCE_DB" \
    -c "SELECT count(*) FROM public.schema_migrations"
)
restored_ledger=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SCRATCH_DB" \
    -c "SELECT count(*) FROM public.schema_migrations"
)
[ "$source_ledger" = "$restored_ledger" ] \
  || fail "migration ledger mismatch: source=$source_ledger restored=$restored_ledger"

for table in organisations organisation_members audit_events sites assets auth.accounts auth.external_identities auth.global_audit_events auth.web_sessions auth.oidc_transactions; do
  source_count=$(
    "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SOURCE_DB" \
      -c "SELECT count(*) FROM $table"
  )
  restored_count=$(
    "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SCRATCH_DB" \
      -c "SELECT count(*) FROM $table"
  )
  [ "$source_count" = "$restored_count" ] \
    || fail "row-count mismatch for $table: source=$source_count restored=$restored_count"
  printf 'ok: %s rows=%s\n' "$table" "$restored_count"
done

for relation in public.organisation_members audit_events auth.oidc_transactions; do
  restored_oid=$(
    "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SCRATCH_DB" \
      -c "SELECT to_regclass('$relation') IS NOT NULL"
  )
  [ "$restored_oid" = "t" ] || fail "restored database is missing $relation"
done

restored_function=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SCRATCH_DB" \
    -c "SELECT to_regprocedure('auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid)') IS NOT NULL"
)
[ "$restored_function" = "t" ] || fail "restored database is missing the OIDC creation function"

# Compare the function's catalog identity (owner, SECURITY DEFINER flag,
# pinned search_path via proconfig, and the function definition prosrc)
# between source and restored databases, not only its existence (DB-CL-07).
# The SQL is held in a double-quoted shell string: the previous
# single-quoted form used ''...'' escapes, which POSIX shell reads as
# end-quote + empty string + bare text, stripping every SQL literal
# ('|', ',', '', '...') and producing malformed SQL
# ("syntax error at or near ','", run 48845344839). This SQL contains no
# $, backtick or double-quote characters, so double-quoting preserves the
# single-quoted SQL literals exactly, matching the -c "..." style above.
function_catalog="SELECT pg_get_userbyid(proowner) || '|' || prosecdef || '|' || coalesce(array_to_string(proconfig, ','), '') || '|' || prosrc FROM pg_proc WHERE oid = to_regprocedure('auth.create_oidc_transaction(bytea, bytea, text, bytea, text, uuid)')"
source_function_catalog=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SOURCE_DB" -c "$function_catalog"
)
restored_function_catalog=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SCRATCH_DB" -c "$function_catalog"
)
[ "$source_function_catalog" = "$restored_function_catalog" ] \
  || fail "restored database OIDC function catalog mismatch: source=($source_function_catalog) restored=($restored_function_catalog)"

# Same double-quoting as above: the previous ''...'' form stripped the
# ':' / 'public' / 'auth' / 'r' SQL literals.
rls_summary="SELECT count(*) || ':' || bool_and(relforcerowsecurity) FROM pg_class WHERE relnamespace IN ('public'::regnamespace, 'auth'::regnamespace) AND relkind = 'r' AND relrowsecurity"
source_rls=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SOURCE_DB" -c "$rls_summary"
)
restored_rls=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SCRATCH_DB" -c "$rls_summary"
)
[ "$source_rls" = "$restored_rls" ] \
  || fail "restored database RLS summary mismatch: source=$source_rls restored=$restored_rls"

rls_forced=$(
  "$PSQL" -v ON_ERROR_STOP=1 -tA -d "$SCRATCH_DB" \
    -c "SELECT bool_and(relforcerowsecurity) FROM pg_class WHERE oid IN ('organisation_members'::regclass, 'auth.oidc_transactions'::regclass)"
)
[ "$rls_forced" = "t" ] || fail "restored database did not preserve forced row-level security"

printf 'ok: backup/restore drill verified %s migration(s), all sampled tables, RLS summary and function catalog\n' \
  "$restored_ledger"
