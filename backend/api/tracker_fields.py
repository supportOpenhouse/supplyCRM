"""The Supply Closure Tracker's single-field edits on a flat (spec docs/phase1-tracker-spec.md §3, §3a).

POC, priority star, pricing comments, offer price, brokerage, property / price score. Text is stored as `value or ''` (never NULL).
The old value for the log is read from the LOCKED row (the Tracker read it before the update, unlocked). LEGACY-* rows keep the value
as text in `legacy_edits`. The write, its follow-on column and the log row are ONE transaction.
"""
from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from .. import db, writes
from ..services import access, tracker, units
from .auth import require_page

bp = Blueprint("tracker_fields", __name__, url_prefix="/api/tracker")
FIELDS = ("assigned_by", "is_high_priority", "pricing_comments", "offer_price", "supply_dash_brokerage", "property_score", "price_score")


@bp.errorhandler(writes.Refused)
def _refused(e):
    return jsonify({"error": str(e)}), 403


@bp.errorhandler(LookupError)
def _missing(e):
    return jsonify({"error": str(e)}), 404


def _name_from_email(email: str) -> str:
    """The Tracker's nameFromEmail: 'rahul.singh2@x' -> 'Rahul Singh'."""
    pieces = ("".join(c for c in part if not c.isdigit()) for part in email.split("@")[0].split("."))
    return " ".join(w[0].upper() + w[1:].lower() for w in pieces if w)


def _entry(field: str, old, new, legacy: bool):
    """(action, category, details) for a change of `field`, or None when nothing changed. Live star: old / new are booleans; else text
    (LEGACY star: old is the stored text 'true' / '', new is True / '')."""
    if field == "is_high_priority" and not legacy:
        return None if old == new else ("priority_changed", "flag", {"flagged": new})
    stored = "true" if new is True else new
    if old == stored:
        return None
    if field == "assigned_by":
        return "poc_changed", "assignment", {"field": "poc", "old": old, "new": new}
    if field == "pricing_comments":
        return "comment_changed", "comment", {"field": field, "old": old, "new": new}
    if field == "is_high_priority":
        return "priority_changed", "flag", {"field": field, "old": old, "new": new}
    return "field_changed", "edit", {"field": field, "old": old, "new": new}


@bp.get("/poc-options")
@require_page("units")
def poc_options():
    if tracker.role(g.user["person"]) not in ("admin", "manager"):
        return jsonify({"error": "Access denied"}), 403
    conn = db.get_props_conn()
    try:
        with conn.cursor() as cur:
            # the label is the Forms name when they have one: scope matches assigned_by against Forms names
            cur.execute("""SELECT du.email, COALESCE(NULLIF(trim(u.name), ''), NULLIF(trim(du.name), '')) AS name
                           FROM dashboard_users du LEFT JOIN users u ON lower(u.email) = lower(du.email) WHERE du.role IN ('commenter', 'manager')""")
            rows = cur.fetchall()
    finally:
        conn.close()
    names = {r["name"] or _name_from_email((r["email"] or "").lower()) for r in rows}
    return jsonify(sorted((n for n in names if n), key=str.casefold))


@bp.get("/<ref>")
@require_page("units")
def current(ref: str):
    """The Forms record's values, and which of them this person may change. Anyone who sees the flat can read.
    The values are read now (units.fetch_one), not from the per-worker cache: a stale one shown here would overwrite a newer edit."""
    p = g.user["person"]
    from . import units as api_units
    d = api_units._data()
    flat = d["by_ref"].get(ref.upper())
    if flat is None:
        return jsonify({"error": f"No flat {ref}"}), 404
    if not access.sees(p, flat):
        return jsonify({"error": f"Not your flat: {ref}"}), 403
    if not flat["linked"]:
        return jsonify({"values": {}, "can": dict.fromkeys((*FIELDS, "status_override"), False), "linked": False})
    uid = flat["linked"]["visit"]
    r = next(iter(units.fetch_one("F", uid, d["raw"])), None)
    if r is None:
        return jsonify({"error": f"No Forms record {uid}"}), 404
    try:
        tracker.target(p, ref)
        can = {f: tracker.may(p, f) is None for f in (*FIELDS, "status_override")}
    except PermissionError:
        can = dict.fromkeys((*FIELDS, "status_override"), False)
    at = r.get("pricing_comments_at")
    return jsonify({"values": {f: r["owner" if f == "assigned_by" else f] for f in FIELDS}, "pricing_comments_at": at.isoformat() if at else None, "can": can, "linked": True,
                    "status": r["status"], "cancelled_on": r["cancelled_on"], "manual_statuses": tracker.MANUAL_STATUSES})


@bp.put("/<ref>/<field>")
@require_page("units")
def edit(ref: str, field: str):
    p = g.user["person"]
    if field not in FIELDS:
        return jsonify({"error": f"Invalid field: {field}"}), 400
    refusal = tracker.may(p, field)
    if refusal:
        return jsonify({"error": refusal}), 403
    try:
        t = tracker.target(p, ref)
    except PermissionError as e:
        return jsonify({"error": str(e)}), 403
    value = (request.get_json(silent=True) or {}).get("value")
    if field == "is_high_priority":
        new = value is True or value == "true"
    elif value is None or isinstance(value, str):
        new = value or ""
    else:
        return jsonify({"error": "value must be text"}), 400
    uid = t["uid"]
    if t["legacy"]:
        if field == "is_high_priority":
            new = True if new else ""                   # LEGACY: 'true' / '' as text, and the generic {field, old, new} log

        def write(cur):
            old = tracker.legacy_value(cur, uid, field, lock=True) or ""
            tracker.legacy_upsert(uid, field, "true" if new is True else new)(cur)     # updated_at = NOW() is pricing_comments' timestamp
            if entry := _entry(field, old, new, True):
                tracker.log(uid, *entry, p)(cur)

        writes.run("props", write, change=("F", uid))
    else:
        old = {}

        def guard(row):
            old["v"] = bool(row[field]) if field == "is_high_priority" else row[field] or ""

        def log(cur, saved):
            if entry := _entry(field, old["v"], new, False):
                tracker.log(uid, *entry, p)(cur)

        changes = {field: new, **({"pricing_comments_at": writes.NOW} if field == "pricing_comments" else {})}
        writes.update("props", "properties", {"uid": uid}, changes, guard=guard, logs=[log], guard_cols=(field,), change=("F", uid))
    return jsonify({"value": new})
