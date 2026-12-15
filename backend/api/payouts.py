"""CP payouts: one row per deal and milestone, or one per partner. Read-only (GET only)."""
from __future__ import annotations

import threading
import time
from datetime import date

from flask import Blueprint, jsonify, request

from .. import config
from ..services import payouts as svc
from ..services.visits import date_range
from .auth import require_auth
from .units import PAGE_SIZE, _data, _today

bp = Blueprint("payouts", __name__, url_prefix="/api/payouts")

_cache: dict = {}
_lock = threading.Lock()


def _rows() -> list[dict]:
    """The databases are read again every UNITS_TTL_MINUTES."""
    by_ref = _data()["by_ref"]
    with _lock:
        if not _cache or time.time() - _cache["t"] > config.UNITS_TTL_MINUTES * 60:
            _cache.update(raw=svc.fetch(), t=time.time())
        return svc.build(_cache["raw"], by_ref)


_ORDER = {s: i for i, s in enumerate(svc.STATUSES)}
_DEALS = {"flat": lambda r: (r["society"] or "").lower(), "cp": lambda r: r["cp_name"].lower(), "amount": lambda r: r["amount"],
          "since": lambda r: r["since"] or date.max, "paid": lambda r: r["paid_on"] or date.min}
_PARTNERS = {"cp": lambda p: p["cp_name"].lower(), "last_paid": lambda p: p["last_paid"] or date.min,
             **{k: (lambda p, k=k: p[k]) for k in ("deals", *svc.STATUSES)}}


@bp.get("")
@require_auth("admin")
def payouts():
    """view = deals (default) | partners. status and milestone take several values separated by '|'. range applies to the payment day.
    With no status picked, deals billed offline (before the CP app) stay out of the list."""
    get = lambda k: (request.args.get(k) or "").strip()
    many = lambda k: {v for v in get(k).split("|") if v}
    try:
        start, end = date_range(get("range") or "all", _today(), *(date.fromisoformat(get(k)) if get(k) else None for k in ("from", "to")))
    except ValueError:
        return jsonify({"error": "Dates must be YYYY-MM-DD"}), 400
    city, terms, milestone = get("city"), get("q").lower().split(), many("milestone")

    def keep(r):
        return ((not city or r["city"] == city) and all(t in r["hay"] for t in terms) and (not milestone or r["milestone"] in milestone)
                and (not (start or end) or bool(r["paid_on"])) and (not start or r["paid_on"] >= start) and (not end or r["paid_on"] <= end))
    rows = [r for r in _rows() if keep(r)]
    boxes, picked = svc.boxes(rows), many("status") & set(svc.STATUSES)
    key, _, direction = get("sort").partition(":")
    view = "partners" if get("view") == "partners" else "deals"
    shown = [r for r in rows if (r["status"] in picked if picked else r["status"] != "offline")]
    if view == "partners":
        shown, sorts = svc.partners(shown), _PARTNERS
        shown.sort(key=lambda p: (*(-p[s] for s in svc.STATUSES), p["cp_name"]))
    else:
        # What Accounts can act on first, waiting longest first; payments latest first.
        sorts = _DEALS
        shown.sort(key=lambda r: (_ORDER[r["status"]], -r["paid_on"].toordinal() if r["paid_on"] else (r["since"] or date.max).toordinal()))
    if key in sorts:
        shown.sort(key=sorts[key], reverse=direction == "desc")
    page, today = max(1, request.args.get("page", 1, type=int)), _today()
    items = [{k: v for k, v in r.items() if k != "hay"} for r in shown[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]]
    if view == "deals":
        items = [{**r, "days": (today - r["since"]).days if r["since"] else None} for r in items]
    return jsonify({"view": view, "items": items, "boxes": boxes, "total": len(shown), "page": page, "pages": max(1, -(-len(shown) // PAGE_SIZE)), "page_size": PAGE_SIZE})
