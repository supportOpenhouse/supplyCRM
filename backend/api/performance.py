"""Performance, one month against the one before. Read-only."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, jsonify, request

from ..services import performance as svc
from .auth import require_auth
from .units import _data, _today

bp = Blueprint("performance", __name__, url_prefix="/api/performance")


@bp.get("")
@require_auth("admin")
def performance():
    """month = YYYY-MM (default: this month). With a city, places are its micro markets instead of the cities."""
    today, city, raw = _today(), (request.args.get("city") or "").strip(), (request.args.get("month") or "").strip()
    try:
        month = date.fromisoformat(f"{raw}-01") if raw else today.replace(day=1)
    except ValueError:
        return jsonify({"error": "month must be YYYY-MM"}), 400
    if month > today:
        return jsonify({"error": "That month hasn't started"}), 400
    units = [u for u in _data()["units"] if not city or u["city"] == city]
    return jsonify(svc.report(units, month, today, by_city=not city, skip=svc.managers()))
