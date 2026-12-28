"""Local throwaway Postgres (schema only, port 5433) for write tests. Start it with `bash backend/scripts/throwaway_db.sh`.

use()    points backend.db's getters (get_conn, get_props_conn, get_props_write_conn, get_cp_conn, get_cp_write_conn, get_cp_app_conn) at scrm_direct /
         scrm_props / scrm_cp, and re-points every already-imported backend.* module that did `from ..db import get_x`.
         Also sets config.DATABASE_URL / PROPERTIES_DB_URL / CP_DB_URL / CP_WRITE_DB_URL (and CP Config's three), and blanks every outside service's
         config (Meetings / TMD DBs, legacy sheet, TMD API, Gmail, Interakt, Cloudinary; Direct's Forms, Bonvoice and inbound
         tokens; CP's Kaleyra, Gmail, Forms, Cloudinary, relay and sync keys, partner switch off, a test-only CP JWT secret).
         Raises unless every host is localhost / 127.0.0.1.
reset()  truncates every table in the three databases.
seed(db, table, **cols) -> row dict (INSERT ... RETURNING *); one(db, sql, params) -> row dict or None; rows(db, sql, params) -> all rows.
snapshot() -> every table of the three databases as (row count, hash of all rows): equal before / after = nothing written.
bearer(email) -> the Authorization header of a signed-in email; no_http() makes every outside HTTP call fail the test.
db is "direct" | "props" | "cp". Run the self-check: python -m backend.tests.throwaway
"""
import os
import sys
import urllib.request
from urllib.parse import urlparse

import psycopg2
import requests
from psycopg2 import sql
from psycopg2.extras import Json, RealDictCursor

from backend import config, db

# THROWAWAY_SHARD=_1 uses scrm_direct_1 / scrm_props_1 / scrm_cp_1: test runs side by side, or beside staging, which shows scrm_*
LOCAL = {k: f"postgresql://postgres@localhost:5433/scrm_{k}{os.environ.get('THROWAWAY_SHARD', '')}" for k in ("direct", "props", "cp")}
_ORIGINAL = {n: getattr(db, n) for n in ("get_conn", "get_props_conn", "get_props_write_conn", "get_cp_conn", "get_cp_write_conn", "get_cp_app_conn",
                                         "get_meetings_conn", "get_tmd_conn")}
_urls = dict(LOCAL)


def _connect(key, readonly=False):
    conn = psycopg2.connect(_urls[key], cursor_factory=RealDictCursor)
    if readonly:
        conn.set_session(readonly=True)
    return conn


def _no_external(name):
    def fake():
        raise RuntimeError(f"throwaway: no Meetings/TMD in tests ({name})")
    return fake


def use(**urls):
    """urls overrides LOCAL (keys direct / props / cp); any non-local host raises before anything is patched."""
    new = {**LOCAL, **urls}
    for key, url in new.items():
        if urlparse(url).hostname not in ("localhost", "127.0.0.1"):
            raise RuntimeError(f"throwaway refuses {key}: host is not localhost")
    _urls.update(new)
    config.DATABASE_URL, config.PROPERTIES_DB_URL, config.CP_DB_URL = _urls["direct"], _urls["props"], _urls["cp"]
    config.CP_WRITE_DB_URL = _urls["cp"]
    config.MEETINGS_DATABASE_URL = config.TMD_DATABASE_URL = ""
    # no test reaches a real service: a test that needs one of these sets its own (fake) value after use()
    config.LEGACY_SHEET_URL = config.TMD_API_URL = config.TMD_SUPPLY_KEY = config.GOOGLE_SERVICE_ACCOUNT_JSON = config.INTERAKT_API_KEY = ""
    config.CLOUDINARY_CLOUD_NAME = config.CLOUDINARY_UPLOAD_PRESET = ""
    config.GOOGLE_OAUTH_CLIENT_ID = config.FORMS_GOOGLE_CLIENT_SECRET = config.GOOGLE_VISION_API_KEY = config.OPENHOUSE_TMD_SELLER_KYC_JSON = ""
    config.FORMS_EXTERNAL_KEY, config.FORMS_OPEN = "", False       # a test of the forms sets FORMS_OPEN = True after use()
    # Direct's own settings (backend/direct/config.py reads every other name from ours, so those are done above)
    from backend.direct import config as direct_config
    direct_config.FORMS_APP_URL = direct_config.INTERNAL_API_KEY = direct_config.SYNC_TOKEN = direct_config.AI_CALLS_TOKEN = ""
    direct_config.BONVOICE_USERNAME = direct_config.BONVOICE_PASSWORD = direct_config.BONVOICE_TOKEN = ""
    direct_config.BONVOICE_DID = direct_config.BONVOICE_WEBHOOK_SECRET = ""
    # CP's own settings (its Config class: values read once, at import)
    from backend.cp.config import Config as cp_config
    for name in ("KALEYRA_API_KEY", "GMAIL_FROM_ADDRESS", "GMAIL_APP_PASSWORD", "FORMS_APP_URL", "INTERNAL_API_KEY", "CLOUDINARY_CLOUD_NAME",
                 "CLOUDINARY_UPLOAD_PRESET", "RELAY_API_KEY", "SYNC_SECRET_TOKEN"):
        setattr(cp_config, name, None)
    cp_config.CP_PARTNER_API = False
    cp_config.JWT_SECRET = "throwaway-cp-jwt-secret"
    cp_config.DATABASE_URL, cp_config.INVENTORY_DATABASE_URL, cp_config.PROPERTIES_DATABASE_URL = _urls["cp"], _urls["direct"], _urls["props"]
    fakes = {"get_conn": lambda: _connect("direct"),
             "get_props_conn": lambda: _connect("props", readonly=True),
             "get_props_write_conn": lambda: _connect("props"),
             "get_cp_conn": lambda: _connect("cp", readonly=True),
             "get_cp_write_conn": lambda: _connect("cp"),
             "get_cp_app_conn": lambda: _connect("cp"),
             "get_meetings_conn": _no_external("get_meetings_conn"),
             "get_tmd_conn": _no_external("get_tmd_conn")}
    for name, fake in fakes.items():
        for mod in [db, *(m for n, m in list(sys.modules.items()) if n.startswith("backend.") and m is not None)]:
            if getattr(mod, name, None) in (_ORIGINAL[name], fakes.get(name)) or mod is db:
                setattr(mod, name, fake)


def reset():
    for key in ("direct", "props", "cp"):
        conn = _connect(key)
        with conn, conn.cursor() as cur:
            cur.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            tables = [r["tablename"] for r in cur.fetchall()]
            if tables:
                cur.execute("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " RESTART IDENTITY CASCADE")
        conn.close()


def seed(db: str, table: str, **cols) -> dict:
    conn = _connect(db)
    with conn, conn.cursor() as cur:
        cur.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
            sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, cols)), sql.SQL(", ").join([sql.Placeholder()] * len(cols))),
            [Json(v) if isinstance(v, dict) else v for v in cols.values()])
        row = cur.fetchone()
    conn.close()
    return row


def one(db: str, sql: str, params=()) -> dict | None:
    conn = _connect(db)
    with conn, conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    conn.close()
    return row


def rows(db: str, sql: str, params=()) -> list[dict]:
    conn = _connect(db)
    with conn, conn.cursor() as cur:
        cur.execute(sql, params)
        out = cur.fetchall()
    conn.close()
    return out


def snapshot() -> dict:
    """Every table of the three databases: row count + a hash of all rows."""
    out = {}
    for key in ("cp", "props", "direct"):
        conn = _connect(key)
        with conn, conn.cursor() as cur:
            cur.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
            for t in [r["tablename"] for r in cur.fetchall()]:
                cur.execute(f"SELECT count(*) AS n, md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) AS h FROM \"{t}\" x")
                out[(key, t)] = tuple(cur.fetchone().values())
        conn.close()
    return out


def bearer(email: str) -> dict:
    """Authorization header for `email`, as our sign-in issues it."""
    from backend.api import auth
    return {"Authorization": "Bearer " + auth._issue_jwt({"email": email, "name": "x"})}


def _refuse_http(*a, **k):
    raise AssertionError("a test reached outside HTTP")


def no_http():
    """From now on every requests / urllib call fails the test instead of leaving the machine. Returns the refusing stub."""
    requests.post = requests.get = requests.request = urllib.request.urlopen = _refuse_http
    return _refuse_http


def test_throwaway_guard():
    try:
        use(props="postgresql://u:p@ep-prod.neon.tech/neondb")
    except RuntimeError:
        pass
    else:
        raise AssertionError("use() accepted a non-localhost URL")
    assert db.get_props_conn is _ORIGINAL["get_props_conn"], "guard must refuse before patching"
    try:
        use(cp="postgresql://u:p@ep-prod.neon.tech/neondb")
    except RuntimeError:
        pass
    else:
        raise AssertionError("use() accepted a non-localhost CP URL")
    assert db.get_cp_write_conn is _ORIGINAL["get_cp_write_conn"], "guard must refuse before patching the CP writer"


def test_use_and_reset():
    from backend.services import price_checks  # imports get_props_conn by name
    use()
    reset()
    assert price_checks.get_props_conn is db.get_props_conn is not _ORIGINAL["get_props_conn"]
    row = seed("props", "properties", uid="TW1", city="Noida")
    assert row["uid"] == "TW1"
    conn = db.get_props_conn()
    with conn, conn.cursor() as cur:
        cur.execute("SELECT city FROM properties WHERE uid = 'TW1'")
        assert cur.fetchone() == {"city": "Noida"}
    conn.close()
    assert one("props", "SELECT 1 AS x FROM properties WHERE uid = 'nope'") is None
    assert one("direct", "SELECT 1")  # direct works
    for getter in (db.get_tmd_conn, db.get_meetings_conn):
        try:
            getter()
        except RuntimeError as e:
            assert "no Meetings/TMD" in str(e)
        else:
            raise AssertionError("external getter did not raise")
    from backend.services import payouts
    assert payouts.get_tmd_conn is db.get_tmd_conn
    cities = seed("direct", "users", email="a@b.c", role="admin", cities=["Noida", "Gurgaon"])["cities"]
    assert cities == ["Noida", "Gurgaon"], cities
    reset()
    assert one("props", "SELECT count(*) AS n FROM properties")["n"] == 0


if __name__ == "__main__":
    test_throwaway_guard()
    test_use_and_reset()
    print("ok")
