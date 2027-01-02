"""Units and the Unit page. Read-only; the merge rules live in services/units.py.

The merged list is rebuilt every UNITS_TTL_MINUTES per worker (~4s), in the background. Records Supply CRM itself
wrote (supplycrm_changes) are re-read one by one on the next request of every worker. A unit page's activity is read live.
"""
from __future__ import annotations

import csv
import io
import re
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, Response, g, jsonify, request

from .. import config
from ..cached import Cached, in_background
from ..db import get_props_conn
from ..services import access, changes, decisions, matches, tracker, unit_detail, units as svc
from .auth import require_auth, require_page

bp = Blueprint("units", __name__, url_prefix="/api/units")

PAGE_SIZE = 50
VERSION_CHECK_SECONDS = 15


def _load() -> dict:
    seen = changes.version() if changes.ready() else (0, 0)     # before the read: a write during it is re-read after
    raw = svc.fetch()
    return {"raw": raw, **svc.assemble(raw), "change_version": seen}


_flats = Cached(_load, config.UNITS_TTL_MINUTES)
_checked = 0.0
_patching = threading.Lock()


def _apply_answers() -> None:
    """Merge again if a match-review answer was saved since, by any worker."""
    d = _flats.get()
    if decisions.version() != d["version"]:
        _flats.replace(d, {"raw": d["raw"], **svc.assemble(d["raw"]), "change_version": d["change_version"]})


def _apply_changes() -> None:
    """Re-read the records written since this worker's copy (by any worker) and merge again. One cheap query when none."""
    if not changes.ready():
        return
    new = changes.version()
    if new == _flats.get()["change_version"]:
        return
    with _patching:
        d = _flats.get()
        if new == d["change_version"]:
            return
        raw = d["raw"]
        for kind, ref in changes.since(d["change_version"][1]):
            raw = svc.patch(raw, kind, ref, svc.fetch_one(kind, ref, raw))
        _flats.replace(d, {"raw": raw, **svc.assemble(raw), "change_version": new})


def _data(fresh: bool = False, live_answers: bool = False) -> dict:
    """The merged flats (see Cached for how old they can be). New match-review answers are looked for
    every VERSION_CHECK_SECONDS in the background, or right now with live_answers."""
    global _checked
    if fresh:
        _flats.refresh()
    _apply_changes()
    d = _flats.get()
    if live_answers:
        _apply_answers()
        return _flats.get()
    if time.time() - _checked > VERSION_CHECK_SECONDS:
        _checked = time.time()
        in_background(_apply_answers)
    return d


def _mine(d: dict | None = None) -> dict:
    """_data() limited to the flats the signed-in person sees (access.sees), filtered per request from the shared cache.
    Every list, count, box and export that serves flats starts here. An admin gets _data() itself."""
    d = d or _data()
    units = access.visible(g.user["person"], d["units"])
    if units is d["units"]:
        return d
    ids = {id(u) for u in units}
    return {**d, "units": units, "by_ref": {k: u for k, u in d["by_ref"].items() if id(u) in ids}}


def _today() -> date:
    return datetime.now(svc.IST).date()


def _row(u: dict) -> dict:
    return {k: v for k, v in u.items() if k not in ("records", "hay", "phone", "seller")}


def _days(u: dict, now: datetime) -> int:
    return max(0, (now - u["stage_at"]).days) if u["stage_at"] else 0


def _number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def supply(u: dict) -> bool:
    """On the Supply Tracker: flats with a Supply Forms record (user, Dec 23). CP inventory and Direct leads get their own pages."""
    return any(r["kind"] == "F" for r in u["records"])


# ── the Supply Closure Tracker's list (docs/phase1-tracker-list-spec.md §2-§4), on the flat's current Forms record (u["tk"]) ──

TABS = ("Visit Scheduled", "Visit Completed", "Followup", "Negotiation", "Token Requested", "Token Transferred", "AMA Req", "AMA Signed",
        "Key Handover", "Listed")
ALL_STATUSES = ("AMA Req", "AMA Signed", "Cancelled Post Token", "Dead - Legal", "Dead - Not Interested", "Dead - Sold", "Duplicacy", "Followup",
                "Future Prospect", "Key Handover", "Listed", "Negotiation", "OH Rejected", "Seller Rejected", "Token Requested", "Token Transferred",
                "Visit Cancelled", "Visit Completed", "Visit Scheduled")
OPEN_STATUSES = "|".join(TABS)
PRIORITY, BLANK, NOSTAGE = "_priority_", "_blank_", "_nostage_"
NEG_FLOORS = {"top", "ground", "13"}
DATE_MODES = ("today", "yesterday", "week", "month", "custom")
STANDARD_BHK = {"1", "2", "2.5", "3", "3.5", "4", "5"}


def _day(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def followup_bucket(u: dict, today: date) -> str:
    """The Followup filter's bucket of the latest follow-up date, in IST days (the Tracker compared in the browser's time)."""
    d = _day(u["tk"]["followup"])
    if not d:
        return "none"
    n = (d - today).days
    return "past_due" if n < 0 else "today" if n == 0 else "tomorrow" if n == 1 else "week" if n <= 7 else "future"


def added_on(u: dict) -> date | None:
    """Date Added (the Forms schedule_submitted_at) as an IST day."""
    at = u["tk"]["date_added"]
    return at.astimezone(svc.IST).date() if at else None


def _added(d: date | None, mode: str, lo: date | None, hi: date | None, today: date) -> bool:
    if d is None:
        return False
    if mode == "today":
        return d == today
    if mode == "yesterday":
        return d == today - timedelta(days=1)
    if mode == "week":                                   # the week starts on Sunday
        return d >= today - timedelta(days=(today.weekday() + 1) % 7)
    if mode == "month":
        return d >= today.replace(day=1)
    return (lo is None or d >= lo) and (hi is None or d <= hi)


def pending(u: dict, today: date) -> bool:
    """The Tracker's blue row: the latest follow-up is due (IST) and no POC comment came on or after it (from_forms drops it then)."""
    rec = next(r for r in u["records"] if r["kind"] == "F" and r["ref"] == u["tk"]["uid"])
    return bool(rec["follow_up"] and rec["follow_up"] <= today)


def _search(u: dict, q: str) -> bool:
    t = u["tk"]
    return any(q in str(v).lower() for v in (t["uid"], t["society"], u["society"], t["city"], t["seller"], t["tower"], t["unit"],
                                             t["field_exec"], t["locality"], t["phone"]) if v)


def _filter(units: list[dict], args, skip: tuple = ()) -> list[dict]:
    """The Tracker's filters except those named in `skip`, always limited to supply flats. Multi-value params are '|'-separated.
    No status picked = every supply flat, whatever its status (the ALL box; the Tracker's no-tab view). Pickable as boxes or in Filters:
    the ten tabs, Future Prospect, the dead statuses (Lost), and _nostage_ = the flats with no status. Home's links also use only (the page's tiles) / age / var_max / conflict /
    priority_request (Home counts with exactly these, so its numbers match the list it opens)."""
    get = lambda k: "" if k in skip else (args.get(k) or "").strip()
    many = lambda k: {v for v in get(k).split("|") if v}
    statuses, mms, pocs, buckets = many("status"), many("mm"), many("poc"), many("followup")
    q, city, source, afford, mode, only = get("q").lower(), get("city"), get("source"), get("affordable"), get("date"), get("only")
    tokens = {"" if v == "none" else v for v in many("token")}     # Token Requested's buckets; 'none' = not sent for approval yet
    lo, hi, vmax, age = _day(get("from")), _day(get("to")), _number(get("var_max")), _number(get("age"))
    # the Supply CRM's own filters (no Tracker control): society, BHK, tier, OH price, asking price, ask vs OH price, follow-up pending
    societies, bhks, tiers, oh = many("society"), many("bhk"), many("tier"), get("oh_price")
    plo, phi, vmin = _number(get("price_min")), _number(get("price_max")), _number(get("var_min"))
    today, now = _today(), datetime.now(timezone.utc)

    def keep(u):
        if not supply(u):
            return False
        t = u["tk"]
        if statuses:
            star = PRIORITY in statuses and t["starred"]
            if not star and not (NOSTAGE in statuses and not u["status"]) and (u["status"] or "") not in statuses:
                return False
            if tokens and "Token Requested" in statuses and not star and u["status"] == "Token Requested" and t["token"] not in tokens:
                return False
        if get("starred") and not t["starred"]:                # the Closure dashboard's "★ Marked priority", within its tab
            return False
        if mode in DATE_MODES and not _added(added_on(u), mode, lo, hi, today):
            return False
        if city and u["city"] != city:
            return False
        if mms and not ((u["micro_market"] or "").strip() in mms or BLANK in mms and not (u["micro_market"] or "").strip()):
            return False
        if pocs and not (t["poc"] in pocs or BLANK in pocs and not t["poc"]):
            return False
        if source and t["channel"] != source:            # the current Forms record's own source, as its cell shows
            return False
        if afford and u["affordable"] != (afford == "Yes"):
            return False
        if (nf := get("negfloor")) and (str(t["floor"] or "").strip().lower() in NEG_FLOORS) == (nf == "hide"):   # 'hide' = the Closure dashboard's box
            return False
        if buckets and followup_bucket(u, today) not in buckets:
            return False
        # Home's links only
        if only and not _ONLY[only](u, today) or age and _days(u, now) < age or get("conflict") and not u["ask_conflict"]:
            return False
        if get("priority_request") and not u["priority_request"]:
            return False
        if vmax is not None or vmin is not None:
            ask = u["ask"]
            var = (ask - u["oh_price"]) / u["oh_price"] * 100 if ask and u["oh_price"] else None
            if var is None or vmax is not None and var > vmax or vmin is not None and var < vmin:
                return False
        if societies and u["society"] not in societies or tiers and str(u["tier"] or "none") not in tiers:
            return False
        if bhks and not (u["bhk"] in bhks or "other" in bhks and u["bhk"] not in STANDARD_BHK):
            return False
        if oh and (oh == "matched") != bool(u["oh_price"]):
            return False
        if (plo is not None or phi is not None) and not (u["ask"] and (plo is None or u["ask"] >= plo) and (phi is None or u["ask"] <= phi)):
            return False
        if get("pending_followup") and not pending(u, today):
            return False
        return not q or _search(u, q)

    return [u for u in units if keep(u)]


def _visit_open(u, _today=None):
    return u["state"] == "open" and u["stage"] == "Visit scheduled"


def _open(u) -> bool:
    """Open on the Supply Tracker: the flat is open and its status is one of the ten tabs. ALL lists every status, so the tiles check
    this themselves (a dead flat's leftover follow-up is no work)."""
    return u["state"] == "open" and u["status"] in TABS


# The page's tiles and Home's follow-up / visit / partial counts; each is also a filter of the list it links to.
_ONLY = {
    "due": lambda u, t: _open(u) and u["follow_up"] == t,
    "overdue": lambda u, t: _open(u) and bool(u["follow_up"]) and u["follow_up"] < t,
    "visits": lambda u, t: _open(u) and _visit_open(u),
    "partial": lambda u, t: _open(u) and u["partial"],
}

_NUM = re.compile(r"\s*([-+]?(?:\d+\.?\d*|\.\d+))")


def _tracker_key(v):
    """The Tracker's column sort: lowercased text, numbers as numbers (parseFloat), dates as dates, blanks first going up."""
    if isinstance(v, (date, datetime)):
        return (1, 0, svc.aware(v).timestamp())
    s = "" if v is None or v is False else str(v).lower()
    if not s:
        return (0,)
    m = _NUM.match(s)
    return (1, 0, float(m.group(1))) if m else (1, 1, s)


# sort key → the cell it sorts, through _tracker_key (the Tracker's sortable columns)
_SORTS = {k: (lambda u, k=k: u["tk"][k]) for k in ("uid", "city", "locality", "tower", "unit", "config", "area",
                                                 "floor", "source", "cp_name", "seller", "phone", "poc", "brokerage", "starred", "offer_price")}
# date columns sort as dates (a LEGACY row's text date is parsed the way the Tracker's new Date() would)
_SORTS.update({k: (lambda u, k=k: svc._when(u["tk"][k]) if isinstance(u["tk"][k], str) else u["tk"][k]) for k in ("date_added", "key_handover")})
_SORTS["status"] = lambda u: TABS.index(u["status"]) if u["status"] in TABS else len(TABS)    # tab order
# The Supply CRM table's own columns sort as the old Units list did: on the values their cells show, not through _tracker_key.
# Blanks go last going up (Ask / OH price: blank = 0). Next date = the follow-up, or the visit while one is booked.
_PLAIN = {
    # the default (user, Dec 23): OH IDs ascending (prefix A-Z, then the number as a number)
    "id": lambda u: _id_parts(u["id"]),
    "society": lambda u: (u["society"] or "").lower(),
    "stage_at": lambda u: u["stage_at"] or datetime.max.replace(tzinfo=timezone.utc),
    "ask": lambda u: u["ask"] or 0,
    "oh_price": lambda u: u["oh_price"] or 0,
    "follow_up": lambda u: u["follow_up"] or (u["visit_date"] if _visit_open(u) else None) or date.max,
}


def _id_parts(ref: str) -> tuple:
    """'OHGD1832' -> ('OHGD', 1832): the letters, then the digits as a number (so 9999 sorts before 10000)."""
    m = re.match(r"(\D*)(\d*)", ref)
    return m.group(1), int(m.group(2) or 0), ref


def _sorted(units):
    """Default = OH ID ascending (no header shows it: the ID sits under the society name). In EVERY sort the LEGACY-* rows
    come after all OH rows (user, Dec 23); the second sort is stable, so each part keeps the column's order."""
    key, _, direction = (request.args.get("sort") or "id:asc").partition(":")
    if key not in _SORTS and key not in _PLAIN:
        key, direction = "id", "asc"
    by = _PLAIN.get(key) or (lambda u: _tracker_key(_SORTS[key](u)))
    return sorted(sorted(units, key=by, reverse=direction == "desc"), key=lambda u: u["id"].startswith("LEGACY-"))


@bp.before_request
def _check_args():
    if request.args.get("only") and request.args["only"] not in _ONLY:
        return jsonify({"error": "unknown filter"}), 400


@bp.get("/options")
@require_page("units")
def options():
    """Choices for the filter bar: cities, micromarkets per city, POCs (from the flats this person sees)."""
    units = [u for u in _mine()["units"] if supply(u)]
    mm = {}
    for u in units:
        if (m := (u["micro_market"] or "").strip()):
            mm.setdefault(u["city"], set()).add(m)
    return jsonify({"cities": sorted({u["city"] for u in units if u["city"]}), "micro_markets": {c: sorted(v) for c, v in mm.items()},
                    "pocs": sorted({u["tk"]["poc"] for u in units if u["tk"]["poc"]}),
                    "societies": sorted({u["society"] for u in units if u["society"]}, key=str.lower)})


@bp.get("")
@require_page("units")
def list_units():
    d, today, now = _mine(), _today(), datetime.now(timezone.utc)
    rows = _sorted(_filter(d["units"], request.args))
    page = max(1, request.args.get("page", 1, type=int))
    # A box answers "how many if I clicked this", so the counts ignore the status (and token) pick. A tile clears the status pick
    # (and toggles itself), so the tiles count with none.
    statuses = Counter(u["status"] or "—" for u in _filter(d["units"], request.args, skip=("status", "token")))
    # Token Requested's buckets, counted like the boxes (ignoring the status and token picks); '' = not sent for approval yet
    tokens = Counter(u["tk"]["token"] or "none" for u in _filter(d["units"], request.args, skip=("status", "token")) if u["status"] == "Token Requested")
    plain = _filter(d["units"], {**request.args.to_dict(), "status": "", "token": ""}, skip=("only",))
    tile = {k: [u for u in plain if f(u, today)] for k, f in _ONLY.items()}
    oldest = min((u["follow_up"] for u in tile["overdue"]), default=None)
    return jsonify({
        "items": [{**_row(u), "days": _days(u, now), "pending": pending(u, today)} for u in rows[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]],
        "total": len(rows), "page": page, "page_size": PAGE_SIZE, "pages": max(1, -(-len(rows) // PAGE_SIZE)), "as_of": d["as_of"],
        "visible": sum(map(supply, d["units"])), "statuses": dict(statuses), "token": {k: tokens[k] for k in ("approved", "not_approved", "pending", "none")},
        "tiles": {
            "due": len(tile["due"]), "overdue": len(tile["overdue"]), "oldest_days": (today - oldest).days if oldest else None,
            "visits": len(tile["visits"]), "visits_overdue": sum(1 for u in tile["visits"] if u["visit_date"] and u["visit_date"] < today),
            "partial": len(tile["partial"]),
        },
    })


def _cell(v) -> str:
    s = re.sub(r"\r?\n", " ", "" if v is None else str(v))
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s   # no spreadsheet formulas


def _multiplier(a, b) -> str:
    """psMultiplier: Property Score x Price Score, '' until both are numbers."""
    x, y = (m and float(m.group(1)) for m in (_NUM.match(str(v or "")) for v in (a, b)))
    if x is None or y is None:
        return ""
    r = x * y
    return str(int(r)) if r == int(r) else f"{round(r, 2):g}"


def _latest_notes(uids: list[str]) -> dict:
    """uid → 'note — author, dd Mon yyyy' of its newest note (the Tracker's Latest Note)."""
    conn = get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT DISTINCT ON (uid) uid, note, author_name, created_at FROM property_notes
                           WHERE deleted_at IS NULL AND uid = ANY(%s) ORDER BY uid, created_at DESC, id DESC""", (uids,))
            return {r["uid"]: f"{r['note']} — {r['author_name'] or ''}, {r['created_at'].astimezone(svc.IST):%d %b %Y}" for r in cur.fetchall()}
    finally:
        conn.close()


CSV_HEADER = ["UID", "Lead ID", "Date Added", "Society", "City", "Location", "Tower", "Unit No.", "Config", "Ask (Lakhs)", "Area (Sqft)", "Floor",
              "Source", "CP Name", "Seller Name", "Phone", "Status", "Exit Facing", "Balcony View", "POC", "Offer Price", "Property Score", "Price Score",
              "Deal Multiplier", "Brokerage", "Key Handover Date", "Internal Remarks", "Token Approval", "Latest Note"]


@bp.get("/export.csv")
@require_page("units")
def export():
    """The Tracker's CSV (admins only, as there), except Status = the status shown (the Tracker wrote the hand-picked one, or 'New')."""
    if tracker.role(g.user["person"]) != "admin":
        return jsonify({"error": "Access denied"}), 403
    rows = _sorted(_filter(_mine()["units"], request.args))
    notes = _latest_notes([u["tk"]["uid"] for u in rows])
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_HEADER)
    for u in rows:
        t = u["tk"]
        w.writerow([_cell(v) for v in (
            t["uid"], t["lead_id"], t["date_added"] and t["date_added"].isoformat(), t["society"], t["city"], t["locality"], t["tower"], t["unit"], t["config"],
            t["ask"], t["area"], t["floor"], t["source"], t["cp_name"], t["seller"], t["phone"], u["status"] or "—", t["exit_facing"], t["balcony_view"],
            t["poc"], t["offer_price"], t["property_score"], t["price_score"], _multiplier(t["property_score"], t["price_score"]), t["brokerage"],
            t["key_handover"], t["remarks"], {"approved": "Approved", "not_approved": "Rejected"}.get(t["token_approval"], ""), notes.get(t["uid"], ""))])
    return Response(buf.getvalue(), mimetype="text/csv")


@bp.post("/refresh")
@require_auth("admin")          # a job control (full portal re-read), not a page: admins only
def refresh():
    return jsonify({"as_of": _data(fresh=True)["as_of"]})


def _edit(p: dict, u: dict) -> str | None:
    """What the Edit button opens: "all" = the property editor (admins), "visit" = moving the flat's coming visit (its POC or field exec, or
    their manager; forms/auth.sees on the save), None = no button."""
    if not any(r["kind"] == "F" and not r["legacy"] for r in u["records"]):
        return None
    if access.people.is_admin(p):
        return "all"
    r = next((r for r in u["records"] if u["linked"] and r["kind"] == "F" and r["ref"] == u["linked"]["visit"]), None)
    names = access.forms_names(p)
    return "visit" if r and r["stage"] == "Visit scheduled" and any((r[k] or "").strip() in names for k in ("owner", "field_exec")) else None


@bp.get("/<ref>")
@require_page("units")
def one(ref: str):
    """`ref` is any ID the flat is known by: OH-ID, CP submission ID or Forms UID."""
    d = _data()
    u = _mine(d)["by_ref"].get(ref.upper())
    if not u:
        return jsonify({"error": f"No flat found for {ref}"}), 404
    if "owner_phone" not in d:
        d["owner_phone"] = matches.seller_phones(d["units"])
    return jsonify({**_row(u), "days": _days(u, datetime.now(timezone.utc)), "seller": u["seller"], "phone": u["phone"], "edit": _edit(g.user["person"], u),
                    "stages": svc.STAGES, "as_of": d["as_of"], **unit_detail.load(u, d["raw"], d["owner_phone"])})
