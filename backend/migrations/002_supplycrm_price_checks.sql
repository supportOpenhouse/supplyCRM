-- Supply CRM: price checks. Run on the PROPERTIES DB (PROPERTIES_DB_URL), not the Direct app DB.
-- Holds only what is stored nowhere else. Everything else is read where it already lives:
--   city, society, BHK, area, seller price        properties
--   micro market                                  master_societies
--   POC name, phone, manager                      users (managed_team)
--   when the visit was completed (48h clock)      activity_logs, first 'visit_submitted'
--   who assigned / reassigned / closed and why    activity_logs, category 'price_check'
--   CP name, firm, phone, past submissions        CP portal DB, by cp_code
--   call time, length, status, recording          call_logs in the Direct DB, by event_id
-- Nothing existing is altered. Safe to re-run.

-- One per flat: who does it, and the answer.
CREATE TABLE IF NOT EXISTS supplycrm_price_checks (
  uid           TEXT PRIMARY KEY REFERENCES properties(uid) ON UPDATE CASCADE ON DELETE CASCADE,
  assigned_to   INTEGER REFERENCES users(id) ON DELETE SET NULL,   -- NULL = needs a POC
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  psf_low       INTEGER CHECK (psf_low > 0),                       -- rupees per sq ft; total = this x properties.area_sqft
  psf_high      INTEGER,
  confidence    TEXT CHECK (confidence IN ('low', 'medium', 'high')),
  submitted_at  TIMESTAMPTZ,                                       -- NULL = still open
  CHECK (psf_high >= psf_low),
  CHECK (submitted_at IS NULL OR (psf_low IS NOT NULL AND psf_high IS NOT NULL AND confidence IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS supplycrm_price_checks_open ON supplycrm_price_checks (assigned_to) WHERE submitted_at IS NULL;

-- One per call placed. The form fields stay empty when nobody answered.
CREATE TABLE IF NOT EXISTS supplycrm_price_check_calls (
  id            BIGSERIAL PRIMARY KEY,
  uid           TEXT NOT NULL REFERENCES supplycrm_price_checks(uid) ON UPDATE CASCADE ON DELETE CASCADE,
  cp_code       TEXT NOT NULL,
  event_id      TEXT NOT NULL UNIQUE,                              -- Bonvoice's id = call_logs.event_id
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  quoted_price  BIGINT CHECK (quoted_price > 0),                   -- rupees, for a flat of this size
  best_towers   TEXT,
  best_views    TEXT,
  negatives     TEXT,
  recent_deals  TEXT,
  gist          TEXT
);
CREATE INDEX IF NOT EXISTS supplycrm_price_check_calls_uid ON supplycrm_price_check_calls (uid);
CREATE INDEX IF NOT EXISTS supplycrm_price_check_calls_cp  ON supplycrm_price_check_calls (cp_code, created_at);
