"""Performance, one month against the one before. Read-only."""
from __future__ import annotations

from collections import Counter
from datetime import date

from flask import Blueprint, g, jsonify, request

from ..services import access, people as persons, performance as svc
from .auth import require_page
from .units import OPEN_STATUSES, _filter, _mine, _today

bp = Blueprint("performance", __name__, url_prefix="/api/performance")


@bp.get("")
@require_page("performance")
def performance():
    """month = YYYY-MM (default: this month). With a city, places are its micro markets instead of the cities.
    An admin gets everyone's numbers, a manager their team's and their own, an RM their own."""
    today, city, raw = _today(), (request.args.get("city") or "").strip(), (request.args.get("month") or "").strip()
    try:
        month = date.fromisoformat(f"{raw}-01") if raw else today.replace(day=1)
    except ValueError:
        return jsonify({"error": "month must be YYYY-MM"}), 400
    if month > today:
        return jsonify({"error": "That month hasn't started"}), 400
    units = [u for u in _mine()["units"] if not city or u["city"] == city]
    p = g.user["person"]
    names = None if persons.is_admin(p) else access.forms_names(p)
    r = svc.report(units, month, today, by_city=not city, skip=svc.managers() if names is None else set(), names=names)
    return jsonify({**r, "people": with_links(r["people"], units, today)})


def links(name: str) -> dict:
    """The Supply Tracker filters a person's Open flats / Overdue follow-ups numbers open with."""
    base = {"poc": name, "status": OPEN_STATUSES}
    return {"open": base, "overdue": {**base, "followup": "past_due"}}


def with_links(people: list[dict], units: list[dict], today: date) -> list[dict]:
    """Open flats and overdue follow-ups per person, counted with exactly the filters their links open (POC = the person,
    an open Tracker status; overdue = the Followup "Past Due" bucket), so each number equals its list."""
    # one pass per measure, grouped by POC: the same as _filter with poc=<name> (an exact match on the current record's POC)
    every = {k: {key: v for key, v in f.items() if key != "poc"} for k, f in links("").items()}
    n = {k: Counter(u["poc"] for u in _filter(units, f)) for k, f in every.items()}
    return [{**p, "open": n["open"][p["name"]], "overdue": n["overdue"][p["name"]], "links": links(p["name"])} for p in people]
