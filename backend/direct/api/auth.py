"""Direct's require_auth on our sign-in. Our token carries only the email, so the Direct user row is read on every request."""
from __future__ import annotations

from functools import wraps

from flask import Blueprint, g, jsonify

from ... import config
from ...api.auth import bearer_email
from ...services.people import direct_user

bp = Blueprint("direct_auth", __name__, url_prefix="/api/direct/auth")


def require_auth(*allowed_roles: str):
    """Decorator: require a valid JWT, an active Direct user and (optionally) one of allowed_roles (admin is not implied).
    While config.DIRECT_ADMINS_ONLY is on, only Direct admins get in.

    On success, sets `g.user = {id, email, name, role, cities, society, micro_market}`.
    """
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            email, refused = bearer_email()
            if refused:
                return refused
            row = direct_user(email)
            if not row or config.DIRECT_ADMINS_ONLY and row["role"] != "admin":
                return jsonify({"error": "No Direct Inventory access"}), 403
            g.user = {**row, "cities": row["cities"] or [], "society": row["society"] or [], "micro_market": row["micro_market"] or []}
            if allowed_roles and g.user["role"] not in allowed_roles:
                return jsonify({"error": "forbidden"}), 403
            return fn(*args, **kwargs)
        return wrapper
    return deco


@bp.get("/me")
@require_auth()
def me():
    return jsonify({"user": g.user})
