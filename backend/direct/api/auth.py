"""Direct's require_auth on our sign-in. Our token carries only the email, so the person, their level on Direct Inventory and
their Direct user row are read on every request."""
from __future__ import annotations

from functools import wraps

from flask import Blueprint, g, jsonify, request

from ... import config
from ...api.auth import READS, bearer_email
from ...services.access import granted
from ...services.people import direct_user, is_admin, who

bp = Blueprint("direct_auth", __name__, url_prefix="/api/direct/auth")

NO_ROW = "To make changes here, your email needs a row in Direct Inventory"


def require_auth(*allowed_roles: str):
    """Decorator: require a valid JWT, the Direct Inventory setting (access.granted: "read" = GET only, "full" = writes too), an active
    Direct user and (optionally) one of allowed_roles (admin is not implied).
    A Supply CRM admin has Direct's role admin, whatever their row there says; without a row they have no id and may only look.

    On success, sets `g.user = {id, email, name, role, cities, society, micro_market}`.
    """
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            email, refused = bearer_email()
            if refused:
                return refused
            person = who(email)
            level = person and granted(person, "direct")
            admin = level and is_admin(person)
            row = direct_user(email) if level else None
            if not (row or admin):
                return jsonify({"error": "No Direct Inventory access"}), 403
            if request.method not in READS and not (row and level == "full"):
                return jsonify({"error": config.READ_ONLY_TEXT if level == "read" else NO_ROW}), 403
            user = row or {"id": None, "email": person["email"], "name": person["name"], "cities": None, "society": None, "micro_market": None}
            g.user = {**user, "role": "admin" if admin else row["role"],
                      "cities": user["cities"] or [], "society": user["society"] or [], "micro_market": user["micro_market"] or []}
            if allowed_roles and g.user["role"] not in allowed_roles:
                return jsonify({"error": "forbidden"}), 403
            return fn(*args, **kwargs)
        return wrapper
    return deco


@bp.get("/me")
@require_auth()
def me():
    return jsonify({"user": g.user})
