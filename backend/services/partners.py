"""Channel partners: what each one has sent, what came of it, and when we last spoke.

Counts come from the merged flats (services/units.py):
  flats    different flats they sent
  in_play  open flats where theirs is the linked source, or nothing is linked yet and their submission is still open
  visits   visits done that were booked from their submission (Forms lead_id)
  tokens   of those, how many had a token requested
  won      of those, how many reached a signed AMA or further
A flat someone else's record is linked to never counts as this partner's visit, token or win.

Calls are the supply team's phone calls in the Meetings app (the demand team's calls to brokers are left out).
"""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from ..db import get_cp_conn, get_meetings_conn
from .units import RANK, bucket, phone10

STATUSES = ("active", "slowing", "quiet", "never")
ACTIVE, SLOWING = timedelta(days=30), timedelta(days=90)
SUPPLY_ROLES = ("supply_rm", "supply_manager", "direct_rm")

CPS_SQL = """
SELECT cp.cp_code, cp.name, cp.company, cp.phone, COALESCE(cp.city, ci.name) AS city, cp.created_at, cp.last_login, cp.cp_kyc_status AS kyc,
       r.name AS rm, r.is_active AS rm_active
FROM channel_partners cp LEFT JOIN cities ci ON ci.id = cp.city_id LEFT JOIN rms r ON r.id = cp.rm_id
WHERE COALESCE(cp.role, 'cp') = 'cp' AND NOT COALESCE(cp.is_admin, FALSE)"""
RMS_SQL = "SELECT name FROM rms WHERE is_active"
CALLS_SQL = """
SELECT c.cp_code, max(c.started_at) AS last_call, count(*) FILTER (WHERE c.started_at > now() - interval '30 days') AS calls_30d
FROM call_history c JOIN users u ON u.id = c.rm_id WHERE c.cp_code IS NOT NULL AND u.role::text = ANY(%s) GROUP BY 1"""
RECENT_CALLS_SQL = """
SELECT c.started_at, c.duration_seconds, c.call_type, u.name AS rm FROM call_history c JOIN users u ON u.id = c.rm_id
WHERE c.cp_code = %s AND u.role::text = ANY(%s) ORDER BY c.started_at DESC LIMIT 100"""


def _query(get, sql, params=None):
    conn = get()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()
    finally:
        conn.close()


def fetch() -> dict:
    with ThreadPoolExecutor(3) as pool:
        cps, rms, calls = pool.submit(_query, get_cp_conn, CPS_SQL), pool.submit(_query, get_cp_conn, RMS_SQL), pool.submit(_query, get_meetings_conn, CALLS_SQL, (list(SUPPLY_ROLES),))
        return {"cps": cps.result(), "active_rms": {r["name"] for r in rms.result()}, "calls": {r["cp_code"]: r for r in calls.result()}}


def status(last: datetime | None, now: datetime) -> str:
    if not last:
        return "never"
    return "active" if now - last <= ACTIVE else "slowing" if now - last <= SLOWING else "quiet"


def _tally(units: list[dict]) -> dict:
    """cp_code → {subs: [(record, unit)], visits, tokens, won}"""
    out = defaultdict(lambda: {"subs": [], "visits": 0, "tokens": 0, "won": 0})
    for u in units:
        code_of = {r["ref"]: r["cp_code"] for r in u["records"] if r["kind"] == "C"}
        for r in u["records"]:
            if r["kind"] == "C":
                out[r["cp_code"]]["subs"].append((r, u))
            elif r["kind"] == "F" and (code := code_of.get(r["lead_id"])):
                t = out[code]
                t["visits"] += bool(r["done_at"])
                t["tokens"] += bool(r["token_at"])
                t["won"] += r["stage"] in ("Handover", "Listed") or r["detail"] == "AMA signed"
    return out


def _in_play(r: dict, u: dict) -> bool:
    linked = u["linked"] if u["linked"] and u["linked"]["ref"] else None
    if u["state"] != "open":
        return False
    return linked["cp_code"] == r["cp_code"] if linked else r["stage"] in RANK


def build(units: list[dict], raw: dict, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    tally, out = _tally(units), []
    for c in raw["cps"]:
        t = tally.get(c["cp_code"]) or {"subs": [], "visits": 0, "tokens": 0, "won": 0}
        subs = sorted((s for s in t["subs"] if s[0]["at"]), key=lambda s: s[0]["at"], reverse=True)
        last = subs[0][0]["at"] if subs else None
        # The RM on the partner, else whoever handles their latest submission. Deactivated RMs don't count.
        rm = next((n for n in (c["rm"] if c["rm_active"] else None, *(r["owner"] for r, _ in subs)) if n in raw["active_rms"]), None)
        call = raw["calls"].get(c["cp_code"]) or {}
        out.append({
            "code": c["cp_code"], "name": (c["name"] or "").strip(), "company": c["company"] if (c["company"] or "").lower() not in ("", "none", "individual") else None,
            "phone": phone10(c["phone"]), "city": bucket(c["city"]) or None, "rm": rm, "kyc": c["kyc"], "registered_at": c["created_at"], "last_login": c["last_login"],
            "subs": len(subs), "subs_30d": sum(now - r["at"] <= ACTIVE for r, _ in subs), "dups": sum(r["dup"] for r, _ in subs),
            "flats": len({u["id"] for _, u in subs}), "in_play": len({u["id"] for r, u in subs if _in_play(r, u)}),
            "visits": t["visits"], "tokens": t["tokens"], "won": t["won"], "last_sub": last, "status": status(last, now),
            "last_call": call.get("last_call"), "calls_30d": call.get("calls_30d", 0),
            "hay": " ".join(str(x) for x in (c["cp_code"], c["name"], c["company"], phone10(c["phone"]), rm) if x).lower()})
    return out


def detail(code: str, units: list[dict]) -> dict:
    """The partner's submissions, newest first, and the supply team's recent calls."""
    subs = [{"ref": r["ref"], "at": r["at"], "ask": r["ask"], "dup": r["dup"], "rm": r["owner"], "outcome": r["stage"], "outcome_detail": r["detail"],
             "linked": bool(u["linked"] and u["linked"]["ref"] == r["ref"]), "other_linked": bool(u["linked"] and u["linked"]["ref"] not in (None, r["ref"])),
             **{k: u[k] for k in ("id", "society", "tower", "unit", "partial", "city", "bhk", "stage", "detail", "state")}}
            for u in units for r in u["records"] if r["kind"] == "C" and r["cp_code"] == code]
    subs.sort(key=lambda s: s["at"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return {"submissions": subs, "calls": _query(get_meetings_conn, RECENT_CALLS_SQL, (code, list(SUPPLY_ROLES)))}
