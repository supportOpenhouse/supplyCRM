"""CP's db.py names on our pools (backend/db.py), so CP's copied code runs unchanged.

    app DB       = CP Inventory Portal DB, read/write  (db.get_cp_app_conn, CP's pool size)
    properties   = Properties DB, read-only           (db.get_props_conn: CP only reads it)
    inventory    = Direct DB, read/write               (db.get_conn: CP's /sync/collated-data inserts into `inventory`)

Our connections go back to their pool on close() (rolling back an open transaction, as psycopg2's putconn does), so every
put_* is a close(). The getters are looked up on backend.db at call time, so tests that re-point it (throwaway.use) cover CP.
health_check is CP's, copied as it is.
"""
from .. import config as _ours
from .. import db as _db


def init_pools() -> None:
    """CP builds its pools at startup; ours are created on first use."""


# ---------- App DB ----------

def get_app_conn():
    return _db.get_cp_app_conn()


def put_app_conn(conn) -> None:
    conn.close()


# ---------- Properties DB (optional) ----------

def get_props_conn():
    return _db.get_props_conn()


def put_props_conn(conn) -> None:
    conn.close()


def properties_configured() -> bool:
    return bool(_ours.PROPERTIES_DB_URL)


# ---------- Inventory DB (optional, separate database) ----------

def get_inv_conn():
    return _db.get_conn()


def put_inv_conn(conn) -> None:
    conn.close()


def inventory_configured() -> bool:
    return bool(_ours.DATABASE_URL)


# ---------- Health check ----------

def health_check() -> dict:
    """Return status of both pools (for /api/health endpoint)."""
    result = {"app": "unknown", "properties": "unknown", "inventory": "unknown"}

    # App DB
    try:
        conn = get_app_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 AS ok")
                cur.fetchone()
            result["app"] = "ok"
        finally:
            put_app_conn(conn)
    except Exception as e:
        result["app"] = f"error: {str(e)[:100]}"

    # Properties DB (optional)
    if not properties_configured():
        result["properties"] = "not configured"
    else:
        try:
            conn = get_props_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 AS ok")
                    cur.fetchone()
                result["properties"] = "ok"
            finally:
                put_props_conn(conn)
        except Exception as e:
            result["properties"] = f"error: {str(e)[:100]}"

    # Inventory DB (optional, separate database)
    if not inventory_configured():
        result["inventory"] = "not configured"
    else:
        try:
            conn = get_inv_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1 AS ok")
                    cur.fetchone()
                result["inventory"] = "ok"
            finally:
                put_inv_conn(conn)
        except Exception as e:
            result["inventory"] = f"error: {str(e)[:100]}"

    return result
