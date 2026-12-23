"""Notes on a flat: the Supply Closure Tracker's thread (Properties DB `property_notes`), spec docs/phase1-tracker-spec.md §1.

A note, the POC's follow-up clearing (`poc_comments_at`, or the LEGACY `legacy_edits` row) and the log row are ONE transaction.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request

from .. import config, db, writes
from ..services import access, tracker
from ..services.units import IST
from .auth import require_page


bp = Blueprint("notes", __name__, url_prefix="/api/notes")


@bp.errorhandler(writes.Refused)
def _refused(e):
    return jsonify({"error": str(e)}), 403

COLS = "id, kind, note_date, note, author_name, author_email, source, author_source, created_at, updated_at, attachment"
RETURNING = tuple(COLS.split(", "))


def _flat(ref: str):
    """(target, None) or (None, error response): a flat the person may act on."""
    try:
        return tracker.target(g.user["person"], ref), None
    except PermissionError as e:
        return None, (jsonify({"error": str(e)}), 403)
    except LookupError as e:
        return None, (jsonify({"error": str(e)}), 404)


def _attachment(a) -> dict | None:
    """The stored attachment, or ValueError('Invalid attachment')."""
    if not a:
        return None
    url = str(a.get("url") or "") if isinstance(a, dict) else ""
    if not config.CLOUDINARY_CLOUD_NAME or not url.startswith(f"https://res.cloudinary.com/{config.CLOUDINARY_CLOUD_NAME}/"):
        raise ValueError("Invalid attachment")
    try:
        size = float(a.get("size") or 0)
    except (TypeError, ValueError):
        size = 0
    if not math.isfinite(size):
        size = 0
    return {"url": url, "name": str(a.get("name") or "file")[:200], "size": int(size) if size == int(size) else size, "image": a.get("image") is True}


@bp.get("/<ref>")
@require_page("units")
def thread(ref: str):
    """Readable by anyone who sees the flat; posting needs the Tracker's write rule on its current Forms record."""
    p = g.user["person"]
    from . import units as api_units    # the per-worker cache of merged flats
    flat = api_units._data()["by_ref"].get(ref.upper())
    if flat is None:
        return jsonify({"error": f"No flat {ref}"}), 404
    if not access.sees(p, flat):
        return jsonify({"error": f"Not your flat: {ref}"}), 403
    if not flat["linked"]:
        return jsonify({"notes": [], "can_post": False})
    uid = flat["linked"]["visit"]
    conn = db.get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {COLS} FROM property_notes WHERE uid = %s AND deleted_at IS NULL ORDER BY created_at, id", (uid,))
            notes = [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()
    try:
        tracker.target(p, ref)
        can_post = tracker.may(p, "notes") is None
    except PermissionError:
        can_post = False
    return jsonify({"notes": notes, "can_post": can_post})


@bp.post("/upload-ticket")
@require_page("units")
def upload_ticket():
    refusal = tracker.may(g.user["person"], "notes")
    if refusal:
        return jsonify({"error": refusal}), 403
    if not config.CLOUDINARY_CLOUD_NAME or not config.CLOUDINARY_UPLOAD_PRESET:
        return jsonify({"error": "File uploads are not configured"}), 500
    return jsonify({"url": f"https://api.cloudinary.com/v1_1/{config.CLOUDINARY_CLOUD_NAME}/auto/upload",
                    "fields": {"upload_preset": config.CLOUDINARY_UPLOAD_PRESET, "folder": "supply-notes"}})


@bp.post("/<ref>")
@require_page("units")
def add(ref: str):
    p = g.user["person"]
    refusal = tracker.may(p, "notes")
    if refusal:
        return jsonify({"error": refusal}), 403
    t, err = _flat(ref)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        attachment = _attachment(body.get("attachment"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    note = str(body.get("note") or "").strip() or (attachment["name"] if attachment else "")
    if not note:
        return jsonify({"error": "Note is empty"}), 400
    uid = t["uid"]
    email, name = tracker.actor(p)
    poc_touch = tracker.role(p) == "commenter"

    def log(cur, saved):
        details = {"field": "notes", "old": "", "new": note, "note_id": saved["id"], **({"attachment": attachment["url"]} if attachment else {})}
        tracker.log(uid, "note_added", "comment", details, p)(cur)

    def clear_followup(cur, saved):
        """A POC's comment clears the follow-up highlight: any commenter, or whoever's name is exactly the lead's POC."""
        if t["legacy"]:
            if poc_touch:
                cur.execute("""INSERT INTO legacy_edits (uid, field, value, updated_at) VALUES (%s, 'poc_comments', '', NOW())
                               ON CONFLICT (uid, field) DO UPDATE SET updated_at = NOW()""", (uid,))
        else:
            cur.execute("UPDATE properties SET poc_comments_at = NOW() WHERE uid = %s AND (%s OR LOWER(BTRIM(assigned_by)) = LOWER(BTRIM(%s)))",
                        (uid, poc_touch, name))

    saved = writes.insert("props", "property_notes",
                          {"uid": uid, "note_date": datetime.now(IST).date(), "note": note, "author_email": email, "author_name": name,
                           "source": "dashboard", "attachment": attachment},
                          returning=RETURNING, logs=[clear_followup, log], change=("F", uid))
    return jsonify(saved)


@bp.patch("/<int:note_id>")
@require_page("units")
def edit(note_id: int):
    p = g.user["person"]
    note = str((request.get_json(silent=True) or {}).get("note") or "").strip()
    if not note:
        return jsonify({"error": "Note is empty"}), 400
    conn = db.get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {COLS}, uid FROM property_notes WHERE id = %s AND deleted_at IS NULL", (note_id,))
            cur_row = cur.fetchone()
    finally:
        conn.close()
    if not cur_row:
        return jsonify({"error": "Note not found"}), 404
    if (cur_row["author_email"] or "").lower() != p["email"].lower() or not cur_row["author_email"]:
        return jsonify({"error": "You can only edit your own notes"}), 403
    _, err = _flat(cur_row["uid"])        # the flat must still be in scope; everything below uses the note's own uid
    if err:
        return err
    if cur_row["note"] == note:
        return jsonify({k: cur_row[k] for k in RETURNING})
    log = lambda cur, saved=None: tracker.log(cur_row["uid"], "note_edited", "comment", {"field": "notes", "old": cur_row["note"], "new": note, "note_id": note_id}, p)(cur)
    saved = writes.update("props", "property_notes", {"id": note_id}, {"note": note, "updated_at": datetime.now(timezone.utc)},
                          guard=lambda r: None if r["deleted_at"] is None and (r["author_email"] or "").lower() == p["email"].lower() else "You can only edit your own notes",
                          guard_cols=("deleted_at", "author_email"), logs=[log], change=("F", cur_row["uid"]))
    return jsonify({**cur_row, **saved})
