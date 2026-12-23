"""Combined activity logs of Direct, CP and Properties. Read-only, admins."""
from __future__ import annotations

from datetime import datetime

from flask import Blueprint, jsonify, request

from ..services import logs
from .auth import require_page

bp = Blueprint("logs", __name__, url_prefix="/api/logs")


@bp.get("")
@require_page("logs")
def rows():
    a = request.args
    try:
        before = datetime.fromisoformat(a["before"]) if a.get("before") else None
    except ValueError:
        return jsonify({"error": "before must be an ISO date-time"}), 400
    if before is not None and before.tzinfo is None:
        return jsonify({"error": "before needs a time zone, e.g. +05:30"}), 400
    if a.get("app") and a["app"] not in logs.SOURCES:
        return jsonify({"error": "app must be Direct, CP or Properties"}), 400
    return jsonify({"items": logs.page(before, a.get("limit", 50, type=int), {k: a[k] for k in ("action", "actor", "app", "dashboard") if a.get(k)})})
