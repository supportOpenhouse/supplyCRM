"""Portal records Supply CRM has written, so every worker re-reads just those (api/units.py).
Table supplycrm_changes in the Direct app DB (backend/migrations/004_supplycrm_changes.sql). Rows are written by writes.update."""
from __future__ import annotations

from ..db import get_conn

_ready = False


def ready() -> bool:
    """Has the migration been run? Until then nothing is recorded and workers catch up at their next full read."""
    global _ready
    if not _ready:
        _ready = _run("SELECT to_regclass('public.supplycrm_changes') IS NOT NULL AS ok")[0]["ok"]
    return _ready


def _run(sql: str, params=()) -> list[dict]:
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall() if cur.description else []
    finally:
        conn.close()


def version() -> tuple[int, int]:
    """(rows, max id). Ids are handed out at insert, not commit, so a lower id can show up after a higher one: the count catches that."""
    r = _run("SELECT count(*) AS n, COALESCE(max(id), 0) AS top FROM supplycrm_changes")[0]
    return r["n"], r["top"]


RECENT = "60 seconds"   # a late-committing row is caught by its `at`; re-reading a record twice is harmless


def since(after_id: int) -> list[tuple[str, str]]:
    return [(r["kind"], r["ref"]) for r in _run(
        f"SELECT DISTINCT kind, ref FROM supplycrm_changes WHERE id > %s OR at > now() - interval '{RECENT}'", (after_id,))]


def record(kind: str, ref: str) -> None:
    if ready():
        _run("INSERT INTO supplycrm_changes (kind, ref) VALUES (%s, %s)", (kind, ref))
