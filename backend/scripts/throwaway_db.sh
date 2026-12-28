#!/usr/bin/env bash
# Local throwaway Postgres (port 5433) holding the SCHEMA ONLY of the three supply DBs, for write tests.
# Prod is only read for pg_dump --schema-only; no data is ever dumped. Safe to re-run: the databases are recreated.
set -euo pipefail
PGBIN=/opt/homebrew/opt/postgresql@18/bin
DATA="${TMPDIR:-/tmp}/scrm-pg"
PORT=5433
HERE="$(cd "$(dirname "$0")/.." && pwd)"

[ -d "$DATA" ] || "$PGBIN/initdb" -D "$DATA" -U postgres --auth=trust >/dev/null
"$PGBIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1 || "$PGBIN/pg_ctl" -D "$DATA" -o "-p $PORT -c listen_addresses=localhost" -l "$DATA/server.log" -w start >/dev/null

for pair in scrm_direct:DATABASE_URL scrm_props:PROPERTIES_DB_URL scrm_cp:CP_DB_URL; do
  db=${pair%%:*}; var=${pair##*:}
  url=$("$HERE/../.venv/bin/python" -c "import sys;from dotenv import dotenv_values;print(dotenv_values(sys.argv[1])[sys.argv[2]])" "$HERE/.env" "$var")
  "$PGBIN/psql" -h localhost -p $PORT -U postgres -q -d postgres -c "DROP DATABASE IF EXISTS $db WITH (FORCE)" -c "CREATE DATABASE $db"
  "$PGBIN/pg_dump" --schema-only --no-owner --no-privileges "$url" > "$DATA/$db.sql"   # set -e: a failed dump stops the script
  # restore errors (e.g. Neon-only "pg_attver") are tolerated; an empty result is not
  "$PGBIN/psql" -h localhost -p $PORT -U postgres -q -d "$db" -f "$DATA/$db.sql" >/dev/null 2>"$DATA/restore_$db.err" || true
  rm "$DATA/$db.sql"
  # Neon sessions run in UTC (naive NOW() columns); this server runs in the machine's zone
  "$PGBIN/psql" -h localhost -p $PORT -U postgres -q -d postgres -c "ALTER DATABASE $db SET timezone TO 'UTC'"
  n=$("$PGBIN/psql" -h localhost -p $PORT -U postgres -d "$db" -Atc "select count(*) from pg_tables where schemaname='public'")
  [ "$n" -gt 0 ] || { echo "$db: restored 0 tables" >&2; exit 1; }
  echo "$db: restored, $(grep -c ERROR "$DATA/restore_$db.err" || true) errors (see $DATA/restore_$db.err)"
done
# ours, not in the prod dump yet: the changes table (migration 004) and users.supplycrm_access (005). Both idempotent.
"$PGBIN/psql" -h localhost -p $PORT -U postgres -q -d scrm_direct -v ON_ERROR_STOP=1 -f "$HERE/migrations/004_supplycrm_changes.sql" >/dev/null
"$PGBIN/psql" -h localhost -p $PORT -U postgres -q -d scrm_props -v ON_ERROR_STOP=1 -f "$HERE/migrations/005_users_supplycrm_access.sql" >/dev/null
