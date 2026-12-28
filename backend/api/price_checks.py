"""Price checks: the list, one check with its portal listings, and the actions on it. Rules: services/price_checks.py.

Used by people signed in here (page price_checks) and by the Supply Closure Tracker, which draws its own screens: its server signs a
ticket for the person on every request (X-Supply-Ticket). What each may do with a check: _access.
"""
from __future__ import annotations

import hmac
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import wraps
from statistics import median
from urllib.parse import urlsplit

from flask import Blueprint, g, jsonify, request

from .. import config
from ..services import access, price_checks as svc
from ..services.units import phone10
from .auth import require_page
from .units import PAGE_SIZE, _data

bp = Blueprint("price_checks", __name__, url_prefix="/api/price-checks")

QUEUES = ("todo", "unassigned", "done")
ASKS_SINCE = timedelta(days=90)
TRACKER = "tracker"


@bp.errorhandler(svc.Refused)
def _refused(e):
    return jsonify({"error": str(e)}), 409


@bp.errorhandler(LookupError)
def _missing(e):
    return jsonify({"error": str(e)}), 404


@bp.errorhandler(PermissionError)
def _forbidden(e):
    return jsonify({"error": str(e)}), 403


def person(fn):
    """Someone signed in to Supply CRM (page price_checks), or someone the Tracker's server vouches for with a signed ticket.
    Either way, what they may do with a check is _access: everything for an admin, else price_checks.access."""
    @require_page("price_checks")
    def signed_in(*args, **kwargs):
        g.user["opened"] = None          # no ticket, so no flat the Tracker has opened for them
        return fn(*args, **kwargs)

    @wraps(fn)
    def wrapper(*args, **kwargs):
        signed = request.headers.get("X-Supply-Ticket")
        if not signed:
            return signed_in(*args, **kwargs)
        ticket = config.SUPPLY_CRM_KEY and svc.read_ticket(config.SUPPLY_CRM_KEY, signed, datetime.now(timezone.utc).timestamp())
        if not ticket:
            return jsonify({"error": "wrong key or expired ticket"}), 401
        # The flat the Tracker has checked they may see. Its check can belong to another flat of that society and BHK.
        flat = ticket["uid"] and svc.statuses().get(ticket["uid"])
        g.user = {"email": ticket["email"], "name": ticket["name"], "role": TRACKER, "opened": flat and (flat["shared_from"] or ticket["uid"])}
        return fn(*args, **kwargs)
    return wrapper


def _access():
    """check -> what the signed-in person may do with it. A top manager signed in here is a manager like any other (their team's checks
    and those nobody has yet); through a Tracker ticket they have all of them, as in the Tracker."""
    if g.user["role"] == "admin":
        return lambda c: {"view": True, "work": True, "manage": True}
    who = svc.person(g.user["email"])
    if g.user["role"] != TRACKER:
        who = {**who, "boss": False, "manager": access.is_manager(g.user["person"])}
    return lambda c: svc.access(who, c, g.user["opened"])


@bp.get("/status")
def status():
    """For the Tracker's server: every flat's price check in short."""
    if not config.SUPPLY_CRM_KEY or not hmac.compare_digest(config.SUPPLY_CRM_KEY.encode(), request.headers.get("X-Supply-Key", "").encode()):
        return jsonify({"error": "wrong key"}), 401
    return jsonify(svc.statuses())


@bp.get("")
@person
def list_checks():
    """queue = todo (default, soonest due first), unassigned or done."""
    get = lambda k: (request.args.get(k) or "").strip()
    many = lambda k: {v for v in get(k).split("|") if v}
    city, terms, pocs, markets = get("city"), get("q").lower().split(), many("poc"), many("mm")
    may = _access()
    hay = lambda r: f"{r['uid']} {r['society']} {r['tower']}-{r['unit']} {r['poc']}".lower()
    rows = [r for r in svc.checks() if may(r)["view"] and (not city or r["city"] == city) and (not pocs or r["poc"] in pocs) and (not markets or r["micro_market"] in markets)
            and (not get("late") or r["late"]) and all(t in hay(r) for t in terms)]
    boxes = Counter(r["queue"] for r in rows)
    queue = get("queue") if get("queue") in QUEUES else "todo"
    shown = [r for r in rows if r["queue"] == queue]
    shown.sort(key=lambda r: r["submitted_at"] or r["due_at"], reverse=queue == "done")
    page = max(1, request.args.get("page", 1, type=int))
    return jsonify({"items": [{k: v for k, v in r.items() if k != "listings"} for r in shown[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]], "boxes": [{"queue": q, "count": boxes[q]} for q in QUEUES],
                    "total": len(shown), "page": page, "pages": max(1, -(-len(shown) // PAGE_SIZE)), "page_size": PAGE_SIZE})


@bp.get("/options")
@person
def options():
    may = _access()
    rows = [r for r in svc.checks() if may(r)["view"]]
    names = lambda k: sorted({r[k] for r in rows if r[k]}, key=str.lower)
    return jsonify({"pocs": names("poc"), "micro_markets": names("micro_market")})


def _check(uid: str, need: str = "view") -> dict:
    """The check, with `can` = what this person may do. Refused unless they may do `need`."""
    r = next((r for r in svc.checks() if r["uid"].upper() == uid.upper()), None)
    if not r:
        raise LookupError(f"No price check for {uid}")
    r["can"] = _access()(r)
    if not r["can"][need]:
        raise PermissionError({"view": "This price check isn't yours", "work": "Only the POC on this check, or their manager, can do this", "manage": "Only a manager can do this"}[need])
    return r


@bp.get("/<uid>")
@person
def one(uid: str):
    """The check, its listings, and what else we know about prices there."""
    c, since = _check(uid), datetime.now(timezone.utc) - ASKS_SINCE
    here, data = svc.place(c), _data()
    asks = [r["ask"] / r["area"] for u in data["units"] if u["city"] == here[0] and svc.norm(u["society"]) == here[1] for r in u["records"]
            if r["kind"] == "D" and r["bhk"] == c["bhk"] and r["ask"] and r["area"] and r["at"] and r["at"] >= since]
    unit = data["by_ref"].get(c["uid"].upper()) or {}
    return jsonify({**c, **svc.detail(c), "ask": unit.get("ask"), "oh_price": unit.get("oh_price"),
                    "seller_asks": {"count": len(asks), "low": min(asks), "mid": median(asks), "high": max(asks)} if asks else None})


@bp.get("/<uid>/seen")
@person
def seen(uid: str):
    """Asked while the listing is typed in, before the call: has another check used this broker or link lately?"""
    return jsonify({"seen": svc.seen(_check(uid)["uid"], phone10(request.args.get("phone")), (request.args.get("url") or "").strip())})


def _whole(v, most: int) -> int | None:
    """A whole number from 1 to `most`, or None."""
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 < v <= most else None


@bp.post("/<uid>/listings")
@bp.put("/<uid>/listings/<int:listing_id>")
@person
def save_listing(uid: str, listing_id: int | None = None):
    body = request.get_json(silent=True) or {}
    text = lambda k, most: str(body.get(k) or "").strip()[:most] or None
    row = {**{k: text(k, 2000) for k in svc.NOTES}, "url": text("url", 2000), "broker_name": text("broker_name", 200), "broker_phone": phone10(body.get("broker_phone")),
           "area_sqft": _whole(body.get("area_sqft"), 100_000), "asking_price": _whole(body.get("asking_price"), 10**10), "quoted_price": _whole(body.get("quoted_price"), 10**10)}
    try:
        link = urlsplit(row["url"] or "")
    except ValueError:
        link = urlsplit("")
    # The link is opened from the page, so nothing but a web address gets in.
    wrong = ("Paste the listing's link, starting with https://" if link.scheme not in ("http", "https") or not link.hostname else "Add the broker's name" if not row["broker_name"]
             else "The broker's number needs 10 digits" if not row["broker_phone"] else "Add the size in sq ft" if not row["area_sqft"]
             else "The asking price must be a whole number of rupees" if body.get("asking_price") is not None and not row["asking_price"]
             else "Add the price they quoted" if not row["quoted_price"] else None)
    if wrong:
        return jsonify({"error": wrong}), 400
    svc.save_listing(_check(uid, "work")["uid"], row, g.user, listing_id)
    return jsonify({"ok": True}), 200 if listing_id else 201


@bp.post("/<uid>/assign")
@person
def assign(uid: str):
    c = _check(uid, "manage")
    wanted = (request.get_json(silent=True) or {}).get("user_id")
    poc = next((p for p in svc.detail(c)["pocs"] if p["id"] == wanted), None)
    if not poc:
        return jsonify({"error": "That person works in this micro market, or can't take price checks"}), 409
    svc.reassign(c["uid"], poc, g.user)
    return jsonify({"ok": True})


@bp.post("/<uid>/submit")
@person
def submit(uid: str):
    c = _check(uid, "work")
    body = request.get_json(silent=True) or {}
    low, high = _whole(body.get("psf_low"), 200_000), _whole(body.get("psf_high"), 200_000)
    if not low or not high or low > high:
        return jsonify({"error": "Give the band in rupees per sq ft, lower price first"}), 400
    if body.get("confidence") not in svc.CONFIDENCE:
        return jsonify({"error": "Pick how confident you are"}), 400
    reason = str(body.get("reason") or "").strip()[:500] if c["can"]["manage"] else ""
    svc.submit(c["uid"], low, high, body["confidence"], reason, g.user)
    return jsonify({"ok": True})
