-- Supply CRM: price checks from online portals. Run on the PROPERTIES DB (PROPERTIES_DB_URL), after 002.
-- POCs no longer call channel partners from our list: they find brokers' listings on the portals, call them on
-- their own phone and write down the answers. So the calls table from 002 (never used) makes way for this one.
-- supplycrm_price_checks stays as it is. Safe to re-run.

DO $$
DECLARE used BOOLEAN;
BEGIN
  IF to_regclass('supplycrm_price_check_calls') IS NOT NULL THEN
    EXECUTE 'SELECT EXISTS (SELECT 1 FROM supplycrm_price_check_calls)' INTO used;
    IF used THEN RAISE EXCEPTION 'supplycrm_price_check_calls has rows, so it was not dropped'; END IF;
    DROP TABLE supplycrm_price_check_calls;
  END IF;
END $$;

-- One per broker spoken to. The portal is the link's own address; who typed it in is in activity_logs, category 'price_check'.
CREATE TABLE IF NOT EXISTS supplycrm_price_check_listings (
  id            BIGSERIAL PRIMARY KEY,
  uid           TEXT NOT NULL REFERENCES supplycrm_price_checks(uid) ON UPDATE CASCADE ON DELETE CASCADE,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
  url           TEXT NOT NULL,
  broker_name   TEXT NOT NULL,
  broker_phone  TEXT NOT NULL,                                     -- last 10 digits
  area_sqft     INTEGER NOT NULL CHECK (area_sqft > 0),            -- of the listed flat
  asking_price  BIGINT CHECK (asking_price > 0),                   -- rupees, on the portal; empty = price on request
  quoted_price  BIGINT NOT NULL CHECK (quoted_price > 0),          -- rupees, on the call
  best_towers   TEXT,
  best_views    TEXT,
  negatives     TEXT,
  recent_deals  TEXT,
  gist          TEXT,
  UNIQUE (uid, broker_phone),                                      -- 5 listings = 5 different brokers
  UNIQUE (uid, url)
);
CREATE INDEX IF NOT EXISTS supplycrm_price_check_listings_phone ON supplycrm_price_check_listings (broker_phone, created_at);
