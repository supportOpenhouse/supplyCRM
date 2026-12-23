"""Match review: the waiting pairs, deciding them, and the history. Answers change how the CRM
merges flats; nothing is written to the portals."""
from __future__ import annotations

from collections import Counter

from flask import Blueprint, g, jsonify, request

from ..services import decisions, matches as svc
from .auth import require_page
from .units import PAGE_SIZE, _data

bp = Blueprint("matches", __name__, url_prefix="/api/matches")

_SIDE = ("id", "tower", "unit", "floor", "bhk", "area", "ask", "seller", "phone", "state", "stage", "detail", "owner", "channels", "cp_count", "cp_code",
         "opened_at", "partial")


_found: tuple = (None, [])                # (the flats searched, the pairs found in them)


def pairs(d: dict) -> list[dict]:
    """Waiting pairs; searched again only when the flats or the answers change (both make a new `units`)."""
    global _found
    if _found[0] is not d["units"]:
        _found = (d["units"], svc.find(d["units"], d["different"]))
    return _found[1]


def _waiting() -> list[dict]:
    return pairs(_data(live_answers=True))


def _pair(m: dict) -> dict:
    return {"city": m["newer"]["city"], "society": m["newer"]["society"], "why": m["why"], "strength": m["strength"], "alias": m["alias"],
            **{k: {f: m[k][f] for f in _SIDE} for k in ("older", "newer")}}


def _need_table():
    return None if decisions.ready() else (jsonify({"error": "Saving is off until the supplycrm_match_decisions table is created"}), 503)


@bp.get("")
@require_page("match_review")
def waiting():
    """why = any of phone|tower|unit|no_tower."""
    city, terms = (request.args.get("city") or "").strip(), (request.args.get("q") or "").lower().split()
    why = {w for w in (request.args.get("why") or "").split("|") if w in svc.WHY}
    rows = [m for m in _waiting() if (not city or m["newer"]["city"] == city)
            and all(t in m["newer"]["hay"] or t in m["older"]["hay"] for t in terms)]
    boxes, strong = Counter(m["why"] for m in rows), sum(m["strength"] == "strong" for m in rows)
    total = len(rows)
    if why:
        rows = [m for m in rows if m["why"] in why]
    page = max(1, request.args.get("page", 1, type=int))
    return jsonify({"items": [_pair(m) for m in rows[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]], "can_save": decisions.ready(),
                    "waiting": total, "strong": strong, "boxes": [{"why": w, "count": boxes[w]} for w in svc.WHY],
                    "total": len(rows), "page": page, "pages": max(1, -(-len(rows) // PAGE_SIZE)), "page_size": PAGE_SIZE})


@bp.post("/decide")
@require_page("match_review")
def decide():
    """{a, b, verdict: same | different, remember}. a and b are the two flats' ids as listed."""
    if (off := _need_table()):
        return off
    body = request.get_json(silent=True) or {}
    ids, verdict = {str(body.get("a") or ""), str(body.get("b") or "")}, body.get("verdict")
    if verdict not in ("same", "different") or len(ids) != 2:
        return jsonify({"error": "Pick two flats and say same or different"}), 400
    m = next((m for m in _waiting() if {m["older"]["id"], m["newer"]["id"]} == ids), None)
    if not m:
        return jsonify({"error": "This pair has already been decided"}), 409
    alias = m["alias"] if verdict == "same" and body.get("remember") else None
    label = lambda u: {k: u[k] for k in ("id", "tower", "unit", "bhk", "stage")}
    snapshot = {"society": m["newer"]["society"], "city": m["newer"]["city"], "why": m["why"], "older": label(m["older"]), "newer": label(m["newer"])}
    new_id = decisions.add(m["older"]["id"], m["newer"]["id"], verdict, alias, snapshot, g.user["email"])
    if new_id is None:
        return jsonify({"error": "This pair has already been decided"}), 409
    return jsonify({"id": new_id}), 201


@bp.get("/decided")
@require_page("match_review")
def decided():
    if not decisions.ready():
        return jsonify({"items": [], "total": 0, "page": 1, "pages": 1, "page_size": PAGE_SIZE, "can_save": False})
    page = max(1, request.args.get("page", 1, type=int))
    rows, total = decisions.history(PAGE_SIZE, (page - 1) * PAGE_SIZE)
    return jsonify({"items": [{k: v for k, v in r.items() if k != "total"} for r in rows], "total": total, "page": page,
                    "pages": max(1, -(-total // PAGE_SIZE)), "page_size": PAGE_SIZE, "can_save": True})


@bp.post("/decided/<int:decision_id>/undo")
@require_page("match_review")
def undo(decision_id: int):
    if (off := _need_table()):
        return off
    if not decisions.undo(decision_id, g.user["email"]):
        return jsonify({"error": "Already undone"}), 409
    return jsonify({"ok": True})
