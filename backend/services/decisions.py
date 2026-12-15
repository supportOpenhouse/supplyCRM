"""Match-review answers: table supplycrm_match_decisions in the Direct app DB
(backend/migrations/001_supplycrm_match_decisions.sql)."""
from __future__ import annotations

from psycopg2.extras import Json

from ..db import get_conn

_ready = False


def ready() -> bool:
    """Has the migration been run? Until then Match review is view-only and the other pages work as normal."""
    global _ready
    if not _ready:
        _ready = _run("SELECT to_regclass('public.supplycrm_match_decisions') IS NOT NULL AS ok")[0]["ok"]
    return _ready


def _run(sql: str, params=()) -> list[dict]:
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()
    finally:
        conn.close()


def version() -> tuple:
    """Changes whenever an answer is added or undone, by any worker."""
    if not ready():
        return ()
    r = _run("SELECT count(*) AS n, count(undone_at) AS undone FROM supplycrm_match_decisions")[0]
    return r["n"], r["undone"]


def standing() -> list[dict]:
    return _run("SELECT ref_a, ref_b, verdict, alias FROM supplycrm_match_decisions WHERE undone_at IS NULL") if ready() else []


def add(a: str, b: str, verdict: str, alias: dict | None, snapshot: dict, by: str) -> int | None:
    """New row id, or None when the pair already has a standing answer."""
    a, b = sorted((a, b))
    rows = _run("""INSERT INTO supplycrm_match_decisions (ref_a, ref_b, verdict, alias, snapshot, decided_by) VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (ref_a, ref_b) WHERE undone_at IS NULL DO NOTHING RETURNING id""",
                (a, b, verdict, Json(alias) if alias else None, Json(snapshot), by))
    return rows[0]["id"] if rows else None


def undo(decision_id: int, by: str) -> bool:
    return bool(_run("UPDATE supplycrm_match_decisions SET undone_by = %s, undone_at = now() WHERE id = %s AND undone_at IS NULL RETURNING id", (by, decision_id)))


def history(limit: int, offset: int) -> tuple[list[dict], int]:
    rows = _run("""SELECT id, verdict, alias, snapshot, decided_by, decided_at, undone_by, undone_at, count(*) OVER () AS total
                   FROM supplycrm_match_decisions ORDER BY decided_at DESC, id DESC LIMIT %s OFFSET %s""", (limit, offset))
    return rows, rows[0]["total"] if rows else 0
