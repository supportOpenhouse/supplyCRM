"""Pipeline, Units and the Unit page. Read-only; the merge rules live in services/units.py.

The merged list is rebuilt every UNITS_TTL_MINUTES per worker (~4s), in the background. Records Supply CRM itself
wrote (supplycrm_changes) are re-read one by one on the next request of every worker. A unit page's activity is read live.
"""
from __future__ import annotations

import csv
import io
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, Response, g, jsonify, request

from .. import config
from ..cached import Cached, in_background
from ..services import access, changes, decisions, matches, unit_detail, units as svc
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


def _source(u: dict) -> set[str]:
    return set(u["channels"]) | ({"CP"} if u["cp_count"] else set())


STAGE_BOXES = (*svc.STAGES, svc.FUTURE, svc.LOST)
STANDARD_BHK = {"1", "2", "2.5", "3", "3.5", "4", "5"}


def _number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _filter(units: list[dict], args, skip: tuple = ()) -> list[dict]:
    """Every filter except those named in `skip`. Multi-value params are '|'-separated.
    With no stage picked the list is all OPEN flats; future prospects and lost are stages to pick."""
    get = lambda k: "" if k in skip else (args.get(k) or "").strip()
    many = lambda k: {v for v in get(k).split("|") if v}
    stages, sources, owners, mms, societies, bhks, tiers = (many(k) for k in ("stage", "source", "owner", "mm", "society", "bhk", "tier"))
    q, city, only, oh = get("q").lower().split(), get("city"), get("only"), get("oh_price")
    lo, hi, vlo, vhi, age = (_number(get(k)) for k in ("price_min", "price_max", "var_min", "var_max", "age"))
    today, now = _today(), datetime.now(timezone.utc)

    def keep(u):
        if "stage" not in skip and (u["stage"] not in stages if stages else u["state"] != "open"):
            return False
        if (city and u["city"] != city or owners and u["owner"] not in owners or mms and u["micro_market"] not in mms
                or societies and u["society"] not in societies or sources and not sources & _source(u)
                or tiers and str(u["tier"] or "none") not in tiers):
            return False
        if bhks and not (u["bhk"] in bhks or "other" in bhks and u["bhk"] not in STANDARD_BHK):
            return False
        if oh and (oh == "matched") != bool(u["oh_price"]) or get("conflict") and not u["ask_conflict"]:
            return False
        if (get("starred") and not u["starred"] or get("priority_request") and not u["priority_request"]
                or get("pending_followup") and not svc.pending_followup(u, today)):
            return False
        ask = u["ask"]
        if (lo is not None or hi is not None) and not (ask and (lo is None or ask >= lo) and (hi is None or ask <= hi)):
            return False
        if vlo is not None or vhi is not None:
            var = (ask - u["oh_price"]) / u["oh_price"] * 100 if ask and u["oh_price"] else None
            if var is None or vlo is not None and var < vlo or vhi is not None and var > vhi:
                return False
        if age and _days(u, now) < age or only and not _ONLY[only](u, today):
            return False
        return all(t in u["hay"] for t in q)

    return [u for u in units if keep(u)]


def _visit_open(u, _today=None):
    return u["state"] == "open" and u["stage"] == "Visit scheduled"


# The Units page's four tiles; each one is also a filter.
_ONLY = {
    "due": lambda u, t: u["state"] == "open" and u["follow_up"] == t,
    "overdue": lambda u, t: u["state"] == "open" and bool(u["follow_up"]) and u["follow_up"] < t,
    "visits": _visit_open,
    "partial": lambda u, t: u["state"] == "open" and u["partial"],
}

_FAR = date.max
_SORTS = {
    "follow_up": lambda u: u["follow_up"] or (u["visit_date"] if _visit_open(u) else None) or _FAR,
    "stage": lambda u: svc.RANK.get(u["stage"], 99),
    "owner": lambda u: u["owner"].lower(),
    "flat": lambda u: (u["society"] or "").lower(),
    "oh_price": lambda u: u["oh_price"] or 0,
    "ask": lambda u: u["ask"] or 0,
    "stage_at": lambda u: u["stage_at"] or datetime.max.replace(tzinfo=timezone.utc),
}


def _sorted(units):
    key, _, direction = (request.args.get("sort") or "stage_at:desc").partition(":")
    return sorted(units, key=_SORTS.get(key, _SORTS["stage_at"]), reverse=direction == "desc")


@bp.before_request
def _check_args():
    if request.args.get("only") and request.args["only"] not in _ONLY:
        return jsonify({"error": "unknown filter"}), 400


@bp.get("/options")
@require_page("units")
def options():
    """Choices for the filter modal."""
    units = _mine()["units"]
    uniq = lambda f: sorted({u[f] for u in units if u[f]}, key=str.lower)
    return jsonify({"owners": uniq("owner"), "micro_markets": uniq("micro_market"), "societies": uniq("society"),
                    "sources": sorted({s for u in units for s in _source(u)})})


@bp.get("")
@require_page("units")
def list_units():
    d, today = _mine(), _today()
    now = datetime.now(timezone.utc)
    rows = _sorted(_filter(d["units"], request.args))
    page = max(1, request.args.get("page", 1, type=int))
    # A box answers "how many if I clicked this", so boxes ignore the stage and tiles ignore themselves.
    tiles_from = _filter(d["units"], request.args, skip=("stage", "only"))
    tile = {k: [u for u in tiles_from if f(u, today)] for k, f in _ONLY.items()}
    oldest = min((u["follow_up"] for u in tile["overdue"]), default=None)
    boxes = Counter(u["stage"] for u in _filter(d["units"], request.args, skip=("stage",)))
    return jsonify({
        "items": [{**_row(u), "days": _days(u, now)} for u in rows[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]],
        "total": len(rows), "page": page, "page_size": PAGE_SIZE, "pages": max(1, -(-len(rows) // PAGE_SIZE)), "as_of": d["as_of"],
        "open": sum(boxes[s] for s in svc.STAGES), "stages": [{"stage": s, "count": boxes[s]} for s in STAGE_BOXES],
        "tiles": {
            "due": len(tile["due"]), "overdue": len(tile["overdue"]), "oldest_days": (today - oldest).days if oldest else None,
            "visits": len(tile["visits"]), "visits_overdue": sum(1 for u in tile["visits"] if u["visit_date"] and u["visit_date"] < today),
            "partial": len(tile["partial"]),
        },
    })


def _cell(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s   # no spreadsheet formulas


@bp.get("/export.csv")
@require_page("units")
def export():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ID", "Society", "Tower", "Unit", "City", "Micro market", "BHK", "Area sqft", "Sources", "CPs", "First CP", "Linked source", "Stage", "Detail",
                "Days in stage", "POC", "Ask", "OH price", "Offer", "Follow-up", "Visit date"])
    now = datetime.now(timezone.utc)
    for u in _sorted(_filter(_mine()["units"], request.args)):
        w.writerow([_cell(v) for v in (
            u["id"], u["society"], u["tower"], u["unit"], u["city"], u["micro_market"], u["bhk"], u["area"], ", ".join(sorted(_source(u))),
            u["cp_count"], u["cp_code"], (u["linked"] or {}).get("ref"), u["stage"], u["detail"], _days(u, now), u["owner"], u["ask"], u["oh_price"], u["offer"],
            u["follow_up"], u["visit_date"])])
    return Response(buf.getvalue(), mimetype="text/csv")


@bp.post("/refresh")
@require_auth("admin")          # a job control (full portal re-read), not a page: admins only
def refresh():
    return jsonify({"as_of": _data(fresh=True)["as_of"]})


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
    return jsonify({**_row(u), "days": _days(u, datetime.now(timezone.utc)), "seller": u["seller"], "phone": u["phone"],
                    "stages": svc.STAGES, "as_of": d["as_of"], **unit_detail.load(u, d["raw"], d["owner_phone"])})
