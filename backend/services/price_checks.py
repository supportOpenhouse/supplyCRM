"""Price checks: after a visit, a POC from another micro market finds 5 brokers' listings for that society on the
online portals, calls them and settles a price band.

Who gets what (user, Dec 16 2026):
- A flat needs a check once its visit is completed (the first time, from Forms' log).
- Flats of one society and BHK share a check for 15 days.
- The POC must be from outside the flat's micro market: no visit there in the last 60 days, as POC or field exec.
- Any city. The one with the fewest open checks gets it; the same city only breaks a tie.
- Managers and admins are never picked.
- Brokers come from the portals only, never from our channel partner list. POCs call on their own phone and write down the answers:
  nothing here proves a call was made, or how long it was.
- Due 48 hours after the check is created: within 10 minutes of the visit, or at go-live for the 2 days of visits before it. It closes with 5 different brokers, each with the price they quoted. With fewer, a manager can close it
  by giving a reason (kept in activity_logs).

Writes go to the PROPERTIES DB only: supplycrm_price_checks, supplycrm_price_check_listings, and the history in activity_logs
(category 'price_check').

The job:  python -m backend.services.price_checks --save     (every 10 minutes; needs PRICE_CHECKS_FROM)
Preview:  python -m backend.services.price_checks [days]     (what it would have done over the last days; saves nothing)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from psycopg2.errors import UniqueViolation
from psycopg2.extras import Json

from .. import config
from ..db import get_props_conn, get_props_write_conn
from .units import IST, aware, bhk, bucket, norm

SHARE = timedelta(days=15)
OUTSIDE = timedelta(days=60)
DUE = timedelta(hours=48)
NEEDED = 5
LOOK_BACK = timedelta(days=7)          # the job never goes further back than this for a visit it missed
CONFIDENCE = ("low", "medium", "high")
NOTES = ("best_towers", "best_views", "negatives", "recent_deals", "gist")
LISTING = ("url", "broker_name", "broker_phone", "area_sqft", "asking_price", "quoted_price", *NOTES)

_FIRST_DONE = "SELECT uid, min(created_at) AT TIME ZONE 'Asia/Kolkata' AS done_at FROM activity_logs WHERE action IN ('visit_submitted', 'visit_resubmitted') GROUP BY uid"
VISITS_SQL = f"""
SELECT p.uid, p.city, p.society_name AS society, p.configuration, p.assigned_by, p.field_exec, v.done_at
FROM properties p JOIN ({_FIRST_DONE}) v USING (uid)
WHERE p.replicated IS NOT TRUE AND v.done_at > %s
  AND COALESCE(p.tower_no, '') NOT ILIKE 'test%%' AND COALESCE(p.unit_no, '') NOT ILIKE 'test%%'
  AND COALESCE(p.lead_id, '') NOT ILIKE 'test%%' AND COALESCE(p.assigned_by, '') NOT ILIKE 'test %%'
ORDER BY v.done_at, p.uid"""
PEOPLE_SQL = """
SELECT id, name FROM users
WHERE is_active AND NOT COALESCE(is_manager, false) AND NOT COALESCE(is_top_manager, false) AND NOT COALESCE(is_admin, false)
  AND NOT COALESCE(is_super, false) AND name NOT ILIKE 'test%'"""
CHECKS_SQL = f"""
SELECT c.*, p.city, p.society_name AS society, p.configuration, p.tower_no AS tower, p.unit_no AS unit, p.area_sqft AS area, u.name AS poc, v.done_at
FROM supplycrm_price_checks c JOIN properties p USING (uid) LEFT JOIN users u ON u.id = c.assigned_to LEFT JOIN ({_FIRST_DONE}) v USING (uid)"""
MARKETS_SQL = "SELECT city, society_name, micro_market FROM master_societies WHERE COALESCE(micro_market, '') <> ''"


# ── the rules ────────────────────────────────────────────────────────

def place(r) -> tuple:
    return bucket(r["city"]), norm(r["society"])


def share_key(r) -> tuple:
    return *place(r), bhk(r["configuration"])


def outsiders(v: dict, at: datetime, visits: list[dict], people: list[dict], markets: dict) -> list[dict]:
    """Who may check flat `v`: [{id, name, city}], city = where most of their visits are. Without a micro market for the
    society, only those who have been in the society itself are left out."""
    by_name = {norm(p["name"]): p for p in people}
    where = (lambda h: markets.get(place(h))) if markets.get(place(v)) else place
    cities, inside = defaultdict(Counter), set()
    for h in visits:
        if at - OUTSIDE < h["done_at"] <= at:
            poc = by_name.get(norm(h["assigned_by"]))
            if poc:
                cities[poc["id"]][bucket(h["city"])] += 1          # only people who have been POC on a visit can be picked
            if where(h) == where(v):
                inside |= {norm(h["assigned_by"]), norm(h["field_exec"])}
    return [{"id": p["id"], "name": p["name"], "city": cities[p["id"]].most_common(1)[0][0]} for p in people if p["id"] in cities and norm(p["name"]) not in inside]


def plan(visits: list[dict], people: list[dict], markets: dict, checks: list[dict], since: datetime) -> list[dict]:
    """What to do for each visit completed after `since`, oldest first. `visits` must also hold the 60 days before: they
    say who works where. A society without a micro market gets a check with nobody on it, for a manager to hand out."""
    have = {c["uid"] for c in checks}
    recent = {share_key(c): (c["uid"], c["created_at"]) for c in sorted(checks, key=lambda c: c["created_at"])}
    load = Counter(c["assigned_to"] for c in checks if not c["submitted_at"])
    out = []
    for v in visits:
        if v["done_at"] <= since or v["uid"] in have:
            continue
        key, at = share_key(v), v["done_at"]
        row = {"uid": v["uid"], "society": v["society"], "city": key[0], "bhk": key[2], "micro_market": markets.get(place(v)), "done_at": at, "shares": None, "poc": None}
        out.append(row)
        prior = recent.get(key)
        if key[2] and prior and at - prior[1] < SHARE:
            row["shares"] = prior[0]
            continue
        recent[key] = (v["uid"], at)
        free = outsiders(v, at, visits, people, markets) if row["micro_market"] else []
        if free:
            row["poc"] = min(free, key=lambda p: (load[p["id"]], p["city"] != key[0], p["id"]))
            load[row["poc"]["id"]] += 1
    return out


def covered(rows: list[dict], visits: list[dict]) -> dict[str, dict]:
    """{uid: the check that covers it} for flats without one of their own: same society and BHK, visited within 15 days of it."""
    own, by_key, out = {c["uid"] for c in rows}, defaultdict(list), {}
    for c in rows:
        if bhk(c["configuration"]):
            by_key[share_key(c)].append(c)
    for v in visits:
        if v["uid"] not in own:
            mine = [c for c in by_key.get(share_key(v), []) if (c["done_at"] or c["created_at"]) <= v["done_at"] < c["created_at"] + SHARE]
            if mine:
                out[v["uid"]] = max(mine, key=lambda c: c["created_at"])
    return out


def access(who: dict, check: dict, opened: str | None) -> dict:
    """What someone from the Tracker may do with a check. work = add listings and submit; manage = also reassign, or close it early.
    The POC works on their own. A manager manages their team's and those nobody has yet; top managers and admins, all of them.
    `opened` = the check their ticket is for: the Tracker has already checked they may see that flat, so they can look."""
    manage = who["boss"] or who["manager"] and (not check["assigned_to"] or norm(check["poc"]) in who["team"])
    work = manage or check["assigned_to"] == who["id"]
    return {"view": work or check["uid"] == opened, "work": work, "manage": manage}


def read_ticket(key: str, ticket: str, now: float) -> dict | None:
    """The Tracker's signed ticket, or None if it isn't genuine or has run out:
    base64url(JSON {email, name, uid, exp}) "." hex HMAC-SHA256(key, "supplycrm-price-check." + part 1)"""
    body, _, sig = ticket.partition(".")
    want = hmac.new(key.encode(), f"supplycrm-price-check.{body}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(want.encode(), sig.encode()):
        return None
    t = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    return t if t["exp"] > now else None


# ── reading ──────────────────────────────────────────────────────────

def _rows(cur, sql, params=None) -> list[dict]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _query(get, sql, params=None) -> list[dict]:
    conn = get()
    try:
        with conn, conn.cursor() as cur:
            return _rows(cur, sql, params)
    finally:
        conn.close()


def _world(cur, since: datetime) -> dict:
    return {"visits": _rows(cur, VISITS_SQL, (since - OUTSIDE,)), "people": _rows(cur, PEOPLE_SQL),
            "markets": {(bucket(r["city"]), norm(r["society_name"])): r["micro_market"] for r in _rows(cur, MARKETS_SQL)}}


def checks() -> list[dict]:
    """Every check with its listings, oldest first. ponytail: reads all of them each time, ~500 a month; page it in SQL when that gets slow."""
    rows, found = _query(get_props_conn, CHECKS_SQL), defaultdict(list)
    for x in _query(get_props_conn, "SELECT * FROM supplycrm_price_check_listings ORDER BY id"):
        found[x["uid"]].append(x)
    markets = {(bucket(r["city"]), norm(r["society_name"])): r["micro_market"] for r in _query(get_props_conn, MARKETS_SQL)}
    now = datetime.now(timezone.utc)
    for r in rows:
        r["due_at"] = r["created_at"] + DUE
        r.update(listings=found[r["uid"]], brokers=len(found[r["uid"]]), needed=NEEDED, city=bucket(r["city"]), bhk=bhk(r["configuration"]), micro_market=markets.get(place(r)),
                 queue="done" if r["submitted_at"] else "todo" if r["assigned_to"] else "unassigned", late=not r["submitted_at"] and r["due_at"] < now)
    return rows


def person(email: str) -> dict:
    """Who a Tracker user is, from Forms' users. Someone who isn't there can only look at what their ticket opens."""
    rows = _query(get_props_conn, """SELECT id, COALESCE(is_manager, false) AS manager, COALESCE(is_top_manager, false) OR COALESCE(is_admin, false) OR COALESCE(is_super, false) AS boss, managed_team
                                     FROM users WHERE lower(email) = lower(%s) AND is_active""", (email,))
    if not rows:
        return {"id": -1, "manager": False, "boss": False, "team": set()}
    return {**rows[0], "team": {norm(n) for n in rows[0]["managed_team"] or []} - {""}}


def statuses() -> dict[str, dict]:
    """{uid: its price check in short} for every flat that has one, its own or a shared one."""
    rows = checks()
    if not rows:
        return {}

    def brief(c, own):
        out = {"state": {"todo": "open"}.get(c["queue"], c["queue"]), "shared_from": None if own else c["uid"]}
        if c["submitted_at"]:
            return {**out, "psf_low": c["psf_low"], "psf_high": c["psf_high"], "confidence": c["confidence"]}
        return {**out, "brokers": c["brokers"], "needed": c["needed"], "overdue": c["late"], "due_at": c["due_at"], "poc": c["poc"]}
    visits = _query(get_props_conn, VISITS_SQL, (min(c["done_at"] or c["created_at"] for c in rows) - SHARE,))
    return {**{c["uid"]: brief(c, True) for c in rows}, **{uid: brief(c, False) for uid, c in covered(rows, visits).items()}}


def seen(uid: str, phone: str, url: str) -> dict | None:
    """The latest other check, in the last 15 days, that already used this broker or this listing."""
    rows = _query(get_props_conn, """
        SELECT u.name AS poc, p.society_name AS society, x.created_at AS at, x.broker_phone = %(phone)s AS same_broker
        FROM supplycrm_price_check_listings x JOIN supplycrm_price_checks c USING (uid) JOIN properties p USING (uid) LEFT JOIN users u ON u.id = c.assigned_to
        WHERE x.uid <> %(uid)s AND (x.broker_phone = %(phone)s OR x.url = %(url)s) AND x.created_at > %(since)s ORDER BY x.created_at DESC LIMIT 1""",
                  {"uid": uid, "phone": phone, "url": url, "since": datetime.now(timezone.utc) - SHARE})
    return rows[0] if rows else None


def detail(check: dict) -> dict:
    """Who else the check could go to, the other flats it covers, and why it was closed early."""
    now = datetime.now(timezone.utc)
    conn = get_props_conn()
    try:
        with conn, conn.cursor() as cur:
            w = _world(cur, min(now, check["created_at"]))
            open_ = {r["assigned_to"]: r["n"] for r in _rows(cur, "SELECT assigned_to, count(*) AS n FROM supplycrm_price_checks WHERE submitted_at IS NULL GROUP BY 1")}
            own = {r["uid"] for r in _rows(cur, "SELECT uid FROM supplycrm_price_checks")}
            reason = _rows(cur, "SELECT details->>'reason' AS reason FROM activity_logs WHERE uid = %s AND action = 'price_check_submitted' ORDER BY id DESC LIMIT 1", (check["uid"],))
    finally:
        conn.close()
    return {"reason": reason[0]["reason"] if reason else None,
            "covers": [uid for uid in covered([check], w["visits"]) if uid not in own],
            "pocs": sorted(({**p, "open": open_.get(p["id"], 0)} for p in outsiders(check, now, w["visits"], w["people"], w["markets"])), key=lambda p: (p["open"], p["name"]))}


# ── writing (Properties DB only) ─────────────────────────────────────

class Refused(Exception):
    """The rules don't allow it; the message is for the person who clicked."""


def _log(cur, uid: str, action: str, by: dict, details: dict) -> None:
    cur.execute("INSERT INTO activity_logs (uid, action, category, actor_email, actor_name, details, dashboard) VALUES (%s, %s, 'price_check', %s, %s, %s, 'Supply CRM')",
                (uid, action, by["email"], by["name"] or by["email"], Json(details)))


def _write(fn):
    conn = get_props_write_conn()
    try:
        with conn, conn.cursor() as cur:
            return fn(cur)
    finally:
        conn.close()


def _lock(cur, uid: str) -> dict:
    cur.execute("SELECT * FROM supplycrm_price_checks WHERE uid = %s FOR UPDATE", (uid,))
    row = cur.fetchone()
    if not row:
        raise LookupError(f"No price check for {uid}")
    if row["submitted_at"]:
        raise Refused("This price check is already submitted")
    return row


def save_new(now: datetime | None = None) -> dict:
    """The job: create the checks for visits completed since PRICE_CHECKS_FROM. Safe to run twice, or twice at once."""
    if not config.PRICE_CHECKS_FROM:
        raise RuntimeError("PRICE_CHECKS_FROM is not set, so nothing is saved")
    start = datetime.fromisoformat(config.PRICE_CHECKS_FROM)
    if not start.tzinfo:
        raise RuntimeError("PRICE_CHECKS_FROM needs its time zone, e.g. 2026-12-18T09:00+05:30")
    since = max(start, (now or datetime.now(timezone.utc)) - LOOK_BACK)
    system = {"email": "system@openhouse.in", "name": "Price check job"}

    def run(cur):
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('supplycrm_price_checks'))")
        w = _world(cur, since)
        new = [r for r in plan(**w, checks=_rows(cur, CHECKS_SQL), since=since) if not r["shares"]]
        for r in new:
            cur.execute("INSERT INTO supplycrm_price_checks (uid, assigned_to) VALUES (%s, %s)", (r["uid"], r["poc"] and r["poc"]["id"]))
            _log(cur, r["uid"], "price_check_assigned", system, {"new": r["poc"] and r["poc"]["name"], "old": None})
        return {"new": len(new), "without_poc": sum(not r["poc"] for r in new)}
    return _write(run)


def reassign(uid: str, poc: dict, by: dict) -> None:
    def run(cur):
        old = _lock(cur, uid)["assigned_to"]
        cur.execute("SELECT name FROM users WHERE id = %s", (old,))
        before = cur.fetchone()
        cur.execute("UPDATE supplycrm_price_checks SET assigned_to = %s WHERE uid = %s", (poc["id"], uid))
        _log(cur, uid, "price_check_reassigned", by, {"old": before and before["name"], "new": poc["name"]})
    _write(run)


def save_listing(uid: str, listing: dict, by: dict, listing_id: int | None = None) -> None:
    """Add a listing, or correct one."""
    values = [listing[k] for k in LISTING]

    def run(cur):
        if not _lock(cur, uid)["assigned_to"]:
            raise Refused("Pick a POC first")
        if listing_id:
            cur.execute(f"UPDATE supplycrm_price_check_listings SET {', '.join(f'{k} = %s' for k in LISTING)} WHERE id = %s AND uid = %s", (*values, listing_id, uid))
            if not cur.rowcount:
                raise LookupError("No such listing")
        else:
            cur.execute(f"INSERT INTO supplycrm_price_check_listings (uid, {', '.join(LISTING)}) VALUES (%s{', %s' * len(LISTING)})", (uid, *values))
        _log(cur, uid, "price_check_listing_edited" if listing_id else "price_check_listing_added", by, {k: listing[k] for k in ("url", "broker_phone", "quoted_price")})
    try:
        _write(run)
    except UniqueViolation:
        raise Refused("This broker or this link is already on this check")


def submit(uid: str, low: int, high: int, confidence: str, reason: str, by: dict) -> None:
    """`reason` is needed, and kept, only with fewer than 5 brokers."""
    def run(cur):
        _lock(cur, uid)
        cur.execute("SELECT count(*) AS n FROM supplycrm_price_check_listings WHERE uid = %s", (uid,))
        n = cur.fetchone()["n"]
        if n < NEEDED and not reason:
            raise Refused(f"{n} of {NEEDED} brokers done. With fewer, a manager has to close it and say why")
        cur.execute("UPDATE supplycrm_price_checks SET psf_low = %s, psf_high = %s, confidence = %s, submitted_at = now() WHERE uid = %s", (low, high, confidence, uid))
        _log(cur, uid, "price_check_submitted", by, {"psf_low": low, "psf_high": high, "confidence": confidence, "brokers": n, **({"reason": reason} if n < NEEDED else {})})
    _write(run)


# ── command line ─────────────────────────────────────────────────────

def preview(days: int) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    conn = get_props_conn()
    try:
        with conn, conn.cursor() as cur:
            return plan(**_world(cur, since), checks=_rows(cur, CHECKS_SQL), since=since)
    finally:
        conn.close()


def main():
    if "--save" in sys.argv:
        print(f"price checks: {save_new()}")
        return
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    rows = preview(days)
    print(f"PREVIEW, nothing is saved. Visits completed in the last {days} days: {len(rows)}\n")
    for r in rows:
        who = f"shares {r['shares']}" if r["shares"] else f"{r['poc']['name']} ({r['poc']['city']})" if r["poc"] else "NEEDS A POC"
        print(f"{r['done_at'].astimezone(IST):%d %b %H:%M}  {r['uid']:<12} {r['society'][:28]:<28} {r['bhk'] or '?':>4} BHK  {(r['micro_market'] or '-')[:27]:<27}  {who}")
    new = [r for r in rows if r["poc"]]
    print(f"\nNew checks: {len(new)} | shared: {sum(bool(r['shares']) for r in rows)} | need a POC: {sum(not r['poc'] and not r['shares'] for r in rows)}"
          f" | given to another city: {sum(r['poc']['city'] != r['city'] for r in new)}")
    print("Per POC: " + ", ".join(f"{n} {c}" for n, c in Counter(r["poc"]["name"] for r in new).most_common()))


if __name__ == "__main__":
    main()
