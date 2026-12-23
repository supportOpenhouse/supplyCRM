-- Supply CRM: one row per portal record Supply CRM has just written. Run on the Direct Inventory app DB (DATABASE_URL).
-- Every worker re-reads only these records (api/units.py) instead of waiting for its next full portal read.
-- Every Supply CRM table is named supplycrm_*; nothing of Direct's is altered.
-- Safe to re-run.
CREATE TABLE IF NOT EXISTS supplycrm_changes (
  id    BIGSERIAL PRIMARY KEY,
  kind  CHAR(1) NOT NULL CHECK (kind IN ('D', 'C', 'F')),   -- D Direct inventory, C CP submission, F Forms properties
  ref   TEXT NOT NULL,                                       -- OH-ID, CP public_id (or 'S' + id) or Forms uid
  at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
