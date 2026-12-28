"""The Users page: Forms' people, and what each may open and change here (services/users.py).
Admins may look; saving is for Forms' super users (access.level of "users", enforced by require_page)."""
from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from ..services import access
from ..services import users as svc
from .auth import require_page

bp = Blueprint("users", __name__, url_prefix="/api/users")


@bp.errorhandler(svc.Refused)
def _refused(e):
    return jsonify({"error": str(e)}), e.status


def _body() -> dict:
    b = request.get_json(silent=True)
    if not isinstance(b, dict):
        raise svc.Refused(400, "Send a JSON object")
    return b


@bp.get("")
@require_page("users")
def listing():
    return jsonify({"people": svc.listing(),
                    "settings": [{"key": k, "label": s["label"], "max": s["max"]} for k, s in access.SETTINGS.items()],
                    "forms": [{"key": k, "label": label} for k, label in svc.FORMS.items()], "defaults": svc.defaults(),
                    "can_save": access.level(g.user["person"], "users") == "full" and not g.get("view_by")})


@bp.patch("/<int:user_id>")
@require_page("users")
def save(user_id: int):
    """{changes: {field: new}, seen: {field: what the editor was shown}} -> the saved person."""
    b = _body()
    changes, seen = b.get("changes"), b.get("seen")
    if not isinstance(changes, dict) or not isinstance(seen, dict):
        raise svc.Refused(400, "changes and seen are required")
    return jsonify(svc.save(user_id, changes, seen, g.user["person"]))


@bp.post("")
@require_page("users")
def add():
    """{email, name, ...any other field but is_active} -> the saved person, new or brought back."""
    return jsonify(svc.add(_body(), g.user["person"]))
