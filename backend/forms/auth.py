"""Who may use a form, and which flats they reach in it.

Pages (services/access.py): a form's page = its key in the person's Forms `allowed_forms` ('*' = all), or an admin. Level "full" once
FORMS_OPEN=1, before that only admins, "read". So require_page is the whole gate; bodies only need `me()` and the flat check.
What the Supply Tracker edits (moving a visit, the property editor, add society) goes by that page's level instead: edit_page.

The flat check is new: Forms sent the whole record of any UID to anyone with the form. Here the same people who see a flat in the form's own
list may open and save it (Forms utils/visibility.js): assigned_by, field_exec or token_requested_by is their name or a name in their team."""
from functools import wraps

from flask import g, jsonify, request

from .. import config
from ..api.auth import require_page


def edit_page(fn):
    """An edit made from the Supply Tracker: its level (units), and saving only where the forms are open (config.FORMS_OPEN)."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if request.method != "GET" and not config.FORMS_OPEN:
            return jsonify({"error": "This saves on the live site only"}), 403
        return fn(*args, **kwargs)
    return require_page("units")(wrapper)


def me() -> dict:
    """The signed-in person's Forms side: id (Forms users.id, None without a row), email, name, is_admin, is_super, is_manager, names."""
    from ..services import access, people
    p = g.user["person"]
    f = p["forms"] or {}
    return {"id": f.get("id"), "email": p["email"], "name": f.get("name") or p["name"], "is_admin": people.is_admin(p), "is_super": bool(f.get("is_super")),
            "is_manager": access.is_manager(p), "names": sorted(access.forms_names(p))}


def sees(user: dict, row: dict) -> bool:
    """`row` needs assigned_by, field_exec, token_requested_by (OWNERS)."""
    return user["is_admin"] or any(row[c] and row[c].strip() in user["names"] for c in OWNERS)


OWNERS = ("assigned_by", "field_exec", "token_requested_by")


def visible_sql(user: dict) -> tuple[str, list]:
    """(" AND …", params) to add to a WHERE on properties: sees(), in SQL."""
    if user["is_admin"]:
        return "", []
    return " AND (trim(assigned_by) = ANY(%s) OR trim(field_exec) = ANY(%s) OR trim(token_requested_by) = ANY(%s))", [user["names"]] * 3
