"""Direct Inventory's five cron jobs: the main() bodies of its backend/scripts (run_supply_sync, run_assign_missing,
backfill_locality_from_master, run_ai_call_push, run_meeting_calls_sync), copied. Run by backend/jobs.py, one switch each."""
from __future__ import annotations

import logging
import sys

from psycopg2.extras import execute_values

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
supply_log = logging.getLogger("supply_sync_cron")
assign_log = logging.getLogger("assign_missing_cron")
push_log = logging.getLogger("ai_call_push_cron")
meeting_log = logging.getLogger("meeting_calls_cron")

DRY = "--dry" in sys.argv
# Set to True to ONLY fill blank/empty localities (never overwrite a set value).
FILL_BLANKS_ONLY = "--blanks-only" in sys.argv


def supply_sync() -> int:
    from .services.supply_sync import run_supply_sync

    # No actor → no activity-log row (avoids flooding it every 5 min); the run
    # is visible in the Render cron logs instead.
    result = run_supply_sync()
    supply_log.info("supply-sync: source_rows=%s matched=%s updated=%s",
             result.get("source_rows"), result.get("matched"), result.get("updated"))

    # Piggy-back the Bonvoice call-log pull-sync on this cron instead of a separate Render
    # cron service. Best-effort and self-guarding: it no-ops when Bonvoice isn't configured
    # and swallows its own errors, so it can never affect the supply-sync pass.
    try:
        from .api.bonvoice import run_call_log_sync
        run_call_log_sync(trigger="cron")
    except Exception:  # noqa: BLE001
        supply_log.exception("bonvoice: call-log sync failed (piggy-backed on supply-sync cron)")

    return 0


def assign_missing() -> int:
    from .db import get_conn
    from .services.assignment import assign_missing_batch

    conn = get_conn()
    try:
        result = assign_missing_batch(conn, mode="missing")
    finally:
        conn.close()
    assign_log.info("assign-missing: updated=%s scanned=%s remaining=%s",
             result.get("updated"), result.get("scanned"), result.get("remaining"))
    return 0


def backfill_locality() -> int:
    # Our pools (Direct's script opened its own connections from DATABASE_URL / PROPERTIES_DB_URL; unset = the getter raises).
    from .db import get_conn, get_props_conn

    # 1) society (lowercased/trimmed) -> locality, from master_societies.
    pconn = get_props_conn()
    try:
        with pconn.cursor() as pcur:
            pcur.execute(
                """SELECT LOWER(TRIM(society_name)) AS soc_lc, TRIM(locality) AS locality
                   FROM master_societies
                   WHERE society_name IS NOT NULL AND TRIM(society_name) <> ''
                     AND locality IS NOT NULL AND TRIM(locality) <> ''"""
            )
            mapping: dict[str, str] = {}
            for r in pcur.fetchall():
                mapping.setdefault(r["soc_lc"], r["locality"])  # first non-empty wins
    finally:
        pconn.close()
    print(f"master_societies: {len(mapping)} distinct societies with a locality")
    if not mapping:
        print("nothing to map")
        return 0

    # 2) Push onto inventory via a temp lookup table + one UPDATE.
    blank_guard = "AND (i.locality IS NULL OR TRIM(i.locality) = '')" if FILL_BLANKS_ONLY else ""
    conn = get_conn()
    try:
        cur = conn.cursor()
        # DATABASE_URL is Neon's POOLED endpoint: server sessions are handed from
        # client to client, and a temp table lives as long as its session — so a
        # committed _soc_loc outlives this script and the next run that lands on
        # that session dies with DuplicateTable. ON COMMIT DROP scopes it to this
        # transaction (as supply_sync's _supply does). The DROP clears a copy left
        # by a run from before this fix, still parked on some pooled session.
        cur.execute("DROP TABLE IF EXISTS pg_temp._soc_loc")
        cur.execute("CREATE TEMP TABLE _soc_loc (soc_lc TEXT PRIMARY KEY, locality TEXT) ON COMMIT DROP")
        execute_values(
            cur,
            "INSERT INTO _soc_loc (soc_lc, locality) VALUES %s ON CONFLICT (soc_lc) DO NOTHING",
            list(mapping.items()),
        )
        cur.execute(
            f"""SELECT count(*) FROM inventory i JOIN _soc_loc m
                   ON LOWER(TRIM(i.society)) = m.soc_lc
                 WHERE i.locality IS DISTINCT FROM m.locality {blank_guard}"""
        )
        to_change = cur.fetchone()["count"]   # our pools hand out dict rows
        print(f"inventory rows that would change: {to_change}")

        if DRY:
            conn.rollback()
            print("dry run — no changes written")
            return 0

        cur.execute(
            f"""UPDATE inventory i SET locality = m.locality
                FROM _soc_loc m
                WHERE LOWER(TRIM(i.society)) = m.soc_lc
                  AND i.locality IS DISTINCT FROM m.locality {blank_guard}"""
        )
        conn.commit()
        print(f"updated {cur.rowcount} inventory rows")
    finally:
        conn.close()
    return 0


def ai_call_push() -> int:
    from .db import get_conn
    from .services.ai_call_push import auto_push

    conn = get_conn()
    try:
        r = auto_push(conn)
    finally:
        conn.close()
    push_log.info("ai-call-push: candidates=%s added=%s skipped=%s", r["candidates"], len(r["added"]), len(r["skipped"]))
    for s in r["skipped"]:
        push_log.info("ai-call-push: skipped ai_call %s — %s", s["id"], s["reason"])
    return 0


def meeting_calls() -> int:
    from .services.meeting_calls import sync
    meeting_log.info("meeting-calls: %s", sync())
    return 0
