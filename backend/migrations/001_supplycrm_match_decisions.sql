-- Supply CRM: Match review answers. Run on the Direct Inventory app DB (DATABASE_URL).
-- Every Supply CRM table is named supplycrm_*; nothing of Direct's is altered.
-- Safe to re-run.
CREATE TABLE IF NOT EXISTS supplycrm_match_decisions (
  id          BIGSERIAL PRIMARY KEY,
  ref_a       TEXT NOT NULL,                 -- OH-ID, CP submission ID or Forms UID; ref_a < ref_b
  ref_b       TEXT NOT NULL,
  verdict     TEXT NOT NULL CHECK (verdict IN ('same', 'different')),
  alias       JSONB,                         -- {city, society, from, to}: tower spelling learned from a 'same' answer
  snapshot    JSONB NOT NULL,                -- what the two flats looked like when decided, for the history list
  decided_by  TEXT NOT NULL,
  decided_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  undone_by   TEXT,
  undone_at   TIMESTAMPTZ,
  CHECK (ref_a < ref_b)
);
-- One standing answer per pair; an undone one stays as history.
CREATE UNIQUE INDEX IF NOT EXISTS supplycrm_match_decisions_pair ON supplycrm_match_decisions (ref_a, ref_b) WHERE undone_at IS NULL;
