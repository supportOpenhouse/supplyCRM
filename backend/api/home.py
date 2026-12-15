"""Home. Every count here is produced by the same filter as the list it links to, so the two always agree."""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from ..services import approvals, home as svc, visits as visit_svc
from ..services.units import FUTURE
from .auth import require_auth
from .matches import pairs
from .units import _data, _filter, _today

bp = Blueprint("home", __name__, url_prefix="/api/home")

# key → (page, its filters). The page opens with exactly these filters.
ATTENTION = {
    "follow_ups": ("units", {"only": "overdue", "sort": "follow_up:asc"}),
    "negotiation": ("pipeline", {"stage": "Negotiation", "age": "30"}),
    "unallocated": ("pipeline", {"owner": "Unallocated"}),
    "future": ("units", {"stage": FUTURE, "var_max": "0"}),
    "conflict": ("pipeline", {"conflict": "1"}),
    "partial": ("units", {"only": "partial"}),
}


@bp.get("")
@require_auth("admin")
def home():
    d, today, city = _data(), _today(), (request.args.get("city") or "").strip()
    here = lambda rows: [r for r in rows if not city or r["city"] == city]
    units = here(d["units"])
    visits = visit_svc.from_units(units, today)
    tokens = here(approvals.rows(d["by_ref"]))
    waiting = [m for m in pairs(d) if not city or m["newer"]["city"] == city]
    attention = [{"key": k, "page": page, "filters": f, "count": len(_filter(units, f))} for k, (page, f) in ATTENTION.items()]
    attention += [{"key": "sent_back", "page": "approvals", "filters": {"queue": "not_approved"}, "count": sum(t["queue"] == "not_approved" for t in tokens)},
                  {"key": "matches", "page": "match-review", "filters": {}, "count": len(waiting)}]
    return jsonify({
        "today": today,
        "queues": svc.queues(_filter(units, {"only": "due"}), visits, [t for t in tokens if t["queue"] == "waiting"], today),
        "attention": [a for a in attention if a["count"]], "month": svc.month(units, visits, today)})
