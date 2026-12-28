"""Visits screen: /summary (completion + week grid), the list and /calendar. Read-only: booking and cancelling stay in the portals and
Form 2, because each of those also messages the seller and updates the portal's own records. Moving a visit = the flat's Edit."""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from flask import Blueprint, jsonify, request

from ..services import visits as svc
from .auth import require_page
from .units import PAGE_SIZE, _mine, _today

bp = Blueprint("visits", __name__, url_prefix="/api/visits")


def _arg(k: str) -> str:
    return (request.args.get(k) or "").strip()


def _date(k: str) -> date | None:
    """The date in query param `k`, or None when it is absent. Raises ValueError when malformed."""
    return date.fromisoformat(_arg(k)) if _arg(k) else None


@bp.errorhandler(ValueError)
def _bad_date(_e):
    return jsonify({"error": "Dates must be YYYY-MM-DD"}), 400


def _visits(today: date) -> list[dict]:
    """Every visit matching the toolbar both views share: city and search."""
    terms, city = _arg("q").lower().split(), _arg("city")
    return [v for v in svc.from_units(_mine()["units"], today)
            if (not city or v["city"] == city) and all(t in v["hay"] or t in v["exec"].lower() for t in terms)]


@bp.get("/summary")
@require_page("visits")
def summary():
    """week = any day in the week (default: this week). by = 'booked' counts by booking day."""
    today = _today()
    visits = _visits(today)
    by = "booked_on" if _arg("by") == "booked" else "date"
    return jsonify({"today": today, "completion": svc.completion(visits, today),
                    "grid": svc.week_grid([v for v in visits if v["status"] != "cancelled"], svc.monday(_date("week") or today), by)})


@bp.get("/options")
@require_page("visits")
def options():
    visits = svc.from_units(_mine()["units"], _today())
    uniq = lambda f: sorted({v[f] for v in visits if v[f]}, key=str.lower)
    return jsonify({"execs": uniq("exec"), "owners": uniq("owner"), "micro_markets": uniq("micro_market"), "sources": uniq("channel")})


def _picked(visits: list[dict]) -> list[dict]:
    """exec, owner, mm and source take several values separated by '|'."""
    many = {f: {x for x in _arg(k).split("|") if x} for k, f in (("exec", "exec"), ("owner", "owner"), ("mm", "micro_market"), ("source", "channel"))}
    return [v for v in visits if all(not want or v[f] in want for f, want in many.items())]


@bp.get("/calendar")
@require_page("visits")
def calendar():
    """Every visit of one month (any day in it; default today's), cancelled ones too, by time."""
    today = _today()
    start, end = svc.date_range("month", _date("month") or today)
    rows = sorted((v for v in _picked(_visits(today)) if start <= v["date"] <= end), key=_SORTS["when"])
    return jsonify({"today": today, "month": start, "items": [
        {k: v[k] for k in ("id", "date", "time", "exec", "owner", "status", "society", "tower", "unit", "partial", "city")} for v in rows]})


_SORTS = {
    "when": lambda v: (v["date"], v["time"] or ""), "flat": lambda v: (v["society"] or "").lower(), "exec": lambda v: v["exec"].lower(),
    "owner": lambda v: v["owner"].lower(), "booked": lambda v: v["booked_on"], "moved": lambda v: v["moved"],
}


@bp.get("")
@require_page("visits")
def list_visits():
    """range: see svc.date_range (default this week), applied to the visit day, or the booking day when on = 'booked'.
    status takes several values separated by '|', as the picks do."""
    today = _today()
    start, end = svc.date_range(_arg("range") or "week", today, _date("from"), _date("to"))
    by = "booked_on" if _arg("on") == "booked" else "date"
    scope = [v for v in _picked(_visits(today))
             if (not start or v[by] >= start) and (not end or v[by] <= end) and (not _arg("moved") or v["moved"])]
    boxes = Counter(v["status"] for v in scope)
    picked = {s for s in _arg("status").split("|") if s in svc.STATUSES}
    # Like Units: with nothing picked, cancelled visits stay out of the list.
    rows = [v for v in scope if (v["status"] in picked if picked else v["status"] != "cancelled")]
    key, _, direction = (_arg("sort") or "when:asc").partition(":")
    rows.sort(key=_SORTS["when"])
    rows.sort(key=_SORTS.get(key, _SORTS["when"]), reverse=direction == "desc")
    page = max(1, request.args.get("page", 1, type=int))
    return jsonify({
        "start": start, "end": end,
        "boxes": [{"status": s, "count": boxes[s]} for s in svc.STATUSES], "active": sum(boxes[s] for s in svc.STATUSES if s != "cancelled"),
        "items": [{k: x for k, x in v.items() if k not in ("hay", "done_at", "token_at")} for v in rows[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]],
        "total": len(rows), "page": page, "pages": max(1, -(-len(rows) // PAGE_SIZE)), "page_size": PAGE_SIZE,
    })
