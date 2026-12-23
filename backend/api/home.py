"""Home. Every count here is produced by the same filter as the list it links to, so the two always agree."""
from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from ..services import access, approvals, home as svc, visits as visit_svc
from .auth import require_page
from .matches import pairs
from .units import BLANK, OPEN_STATUSES, _data, _filter, _mine, _today

bp = Blueprint("home", __name__, url_prefix="/api/home")

# key → (page, its filters). The page opens with exactly these filters. The Supply Tracker lists every supply flat when no status
# is picked (ALL), so the open-flats items name the open statuses (its ten tabs) themselves.
ATTENTION = {
    "follow_ups": ("units", {"only": "overdue"}),
    "negotiation": ("units", {"status": "Followup|Negotiation", "age": "30"}),
    "unallocated": ("units", {"poc": BLANK, "status": OPEN_STATUSES}),
    "future": ("units", {"status": "Future Prospect", "var_max": "0"}),
    "conflict": ("units", {"conflict": "1", "status": OPEN_STATUSES}),
    "partial": ("units", {"only": "partial"}),
    "priority": ("units", {"priority_request": "1", "status": OPEN_STATUSES}),
}


@bp.get("")
@require_page("home")
def home():
    d, today, city = _mine(), _today(), (request.args.get("city") or "").strip()
    here = lambda rows: [r for r in rows if not city or r["city"] == city]
    units = here(d["units"])
    visits = visit_svc.from_units(units, today)
    tokens = here(approvals.rows(d["by_ref"]))
    attention = [{"key": k, "page": page, "filters": f, "count": len(_filter(units, f))} for k, (page, f) in ATTENTION.items()]
    # These two count what their own pages list, so only someone who may open that page gets them.
    if access.can(g.user["person"], "approvals"):
        attention.append({"key": "sent_back", "page": "approvals", "filters": {"queue": "not_approved"}, "count": sum(t["queue"] == "not_approved" for t in tokens)})
    if access.can(g.user["person"], "match_review"):
        waiting = [m for m in pairs(_data()) if not city or m["newer"]["city"] == city]
        attention.append({"key": "matches", "page": "match-review", "filters": {}, "count": len(waiting)})
    return jsonify({
        "today": today,
        "queues": svc.queues(_filter(units, {"only": "due"}), visits, [t for t in tokens if t["queue"] == "waiting"], today),
        "attention": [a for a in attention if a["count"]], "month": svc.month(units, visits, today)})
