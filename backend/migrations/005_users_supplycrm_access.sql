-- Supply CRM: what each person may open and change here. Run on the PROPERTIES DB (PROPERTIES_DB_URL): `users` is Forms' own table.
-- RUN THIS BEFORE DEPLOYING THE CODE: people.who reads the column on every request.
-- Shape: {"<setting>": "read" | "full"}, settings = services/access.py SETTINGS. A missing key = hidden. NULL = never set = the
-- defaults (access.DEFAULTS). Admins (is_admin / is_super) have everything, whatever is stored. Nothing else reads the column.
-- Adding a nullable column rewrites nothing; lock_timeout = give up instead of queueing every Forms query behind us.
-- Safe to re-run.
BEGIN;
SET LOCAL lock_timeout = '5s';      -- LOCAL: through Neon's pooler a plain SET would stay on the connection for the next app
ALTER TABLE users ADD COLUMN IF NOT EXISTS supplycrm_access jsonb CHECK (jsonb_typeof(supplycrm_access) = 'object');
COMMIT;
