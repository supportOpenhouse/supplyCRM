#!/usr/bin/env bash
# Local staging: the backend on :5070 (or PORT=5071 bash backend/scripts/staging.sh) against the throwaway Postgres on :5433 ONLY.
# Every key in backend/.env is blanked first (config never overrides a variable that is already set),
# so no production database, Bonvoice, Interakt, Kaleyra, Gmail, TMD or Cloudinary can be reached.
# Needs: bash backend/scripts/throwaway_db.sh (schemas) then .venv/bin/python -m backend.scripts.seed_staging (fake data).
set -euo pipefail
cd "$(dirname "$0")/../.."

for k in $(grep -oE '^[A-Za-z_][A-Za-z0-9_]*=' backend/.env | tr -d =); do [ "$k" = PORT ] || export "$k="; done   # PORT is the caller's, see below

L="postgresql://postgres@localhost:5433"
export DATABASE_URL="$L/scrm_direct" PROPERTIES_DB_URL="$L/scrm_props" CP_DB_URL="$L/scrm_cp" CP_WRITE_DB_URL="$L/scrm_cp"
export JWT_SECRET="local-staging-only" DEV_LOGIN_EMAIL="staging.admin@openhouse.in" ALLOWED_EMAIL_DOMAIN="openhouse.in"
export FRONTEND_ORIGIN="http://localhost:5174" FLASK_ENV="development" LOG_LEVEL="INFO"
export LEGACY_SHEET_URL="" GOOGLE_SERVICE_ACCOUNT_JSON="" TMD_API_URL="" TMD_SUPPLY_KEY="" INTERAKT_API_KEY="" SUPPLY_CRM_KEY=""
# int(os.getenv(NAME, default)) in CP's copied config and app.py's PORT: a blanked "" would crash them, so give their defaults
export FORMS_APP_TIMEOUT_SECONDS=10 OTP_EXPIRY_MINUTES=5 OTP_MAX_ATTEMPTS=5 OTP_SEND_RATE_LIMIT=3 PORT="${PORT:-5070}"

# ponytail: refuse anything but localhost for every *_URL that is set
for k in $(env | grep -oE '^[A-Z_]*_URL=' | tr -d =); do
  v="${!k}"; [ -z "$v" ] && continue
  case "$v" in *@localhost:5433/*|http://localhost:*) ;; *) echo "refusing: $k is not local" >&2; exit 1 ;; esac
done

exec .venv/bin/python -m backend.app
