"""Approvals: token requests waiting for a founder, what was decided, and deciding (super admins and Rahool)."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timezone

from flask import Blueprint, g, jsonify, request

from .. import writes
from ..services import access, approvals as svc
from ..services.units import IST
from ..services.visits import date_range
from .auth import require_page
from .units import PAGE_SIZE, _data, _today

bp = Blueprint("approvals", __name__, url_prefix="/api/approvals")


@bp.get("")
@require_page("approvals")
def tokens():
    """queue = waiting (default), moved_on, approved or not_approved. range applies to the request day."""
    a = request.args
    get = lambda k: (a.get(k) or "").strip()
    many = lambda k: {v for v in get(k).split("|") if v}
    try:
        start, end = date_range(get("range") or "all", _today(), *(date.fromisoformat(get(k)) if get(k) else None for k in ("from", "to")))
    except ValueError:
        return jsonify({"error": "Dates must be YYYY-MM-DD"}), 400
    city, terms, now = get("city"), get("q").lower().split(), datetime.now(timezone.utc)
    wanted = {"owner": many("owner"), "source": many("source")}

    def keep(r):
        day = r["requested_at"].astimezone(IST).date()
        source = {"CP"} if r["cp_count"] and not r["channels"] else {"Direct"} if not r["cp_count"] else {"Direct", "CP"}
        return ((not city or r["city"] == city) and (not start or day >= start) and (not end or day <= end) and all(t in r["hay"] for t in terms)
                and (not wanted["owner"] or r["owner"] in wanted["owner"]) and (not wanted["source"] or source & wanted["source"]))
    rows = [r for r in svc.rows(_data()["by_ref"]) if keep(r)]         # everyone's, for whoever may open the page
    boxes = Counter(r["queue"] for r in rows)
    queue = get("queue") if get("queue") in svc.QUEUES else "waiting"
    shown = [r for r in rows if r["queue"] == queue]
    # Waiting requests: oldest first. Everything else: latest first.
    shown.sort(key=lambda r: r["decided_at"] or r["requested_at"], reverse=queue != "waiting")
    page = max(1, a.get("page", 1, type=int))
    return jsonify({
        "items": [{**{k: v for k, v in r.items() if k != "hay"}, "days": svc.days_waiting(r, now)} for r in shown[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]],
        "boxes": [{"queue": q, "count": boxes[q]} for q in svc.QUEUES],
        "total": len(shown), "page": page, "pages": max(1, -(-len(shown) // PAGE_SIZE)), "page_size": PAGE_SIZE})


@bp.get("/options")
@require_page("approvals")
def options():
    rows = svc.rows(_data()["by_ref"])
    return jsonify({"owners": sorted({r["owner"] for r in rows if r["owner"]}, key=str.lower), "sources": ["CP", "Direct"]})


@bp.post("/<uid>/decide")
@require_page("approvals")
def decide(uid: str):
    """{decision: approved | not_approved, remark, seen}. seen = the decision on screen when they clicked, or null."""
    if not access.approves_tokens(g.user["person"]):
        return jsonify({"error": "Only Rahool or a super admin can approve tokens"}), 403
    body = request.get_json(silent=True) or {}
    decision, remark, seen = body.get("decision"), str(body.get("remark") or "").strip(), body.get("seen") or None
    if decision not in svc.DECISIONS:
        return jsonify({"error": "decision must be approved or not_approved"}), 400
    if decision == "not_approved" and not remark:
        return jsonify({"error": "Add a note when sending a token back"}), 400
    if decision == seen:
        return jsonify({"error": f"This token is already marked {svc.DECISIONS[decision].lower()}"}), 409
    try:
        svc.decide(uid, decision, remark if decision == "not_approved" else "", seen, g.user["person"])
    except svc.NotYet as e:
        return jsonify({"error": str(e)}), 400
    except LookupError:
        return jsonify({"error": f"No flat {uid}"}), 404
    except writes.Refused as e:
        return jsonify({"error": str(e)}), 409
    return jsonify({"ok": True})
