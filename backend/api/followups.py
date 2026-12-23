"""Follow-up dates on a flat: the Supply Closure Tracker's `properties.followup_dates` (spec docs/phase1-tracker-spec.md §2).

Entries {date, set_by, set_at}, latest = last. LEGACY-* rows keep the same array as JSON text in `legacy_edits`.
Each write (read, new array, change, log row) is ONE transaction on the locked row; a read that fails refuses the write.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request

from .. import db, writes
from ..services import access, tracker
from .auth import require_page

bp = Blueprint("followups", __name__, url_prefix="/api/followups")
WINDOW = 8     # seconds: the same person's second pick replaces their first (the Tracker's browser wait, enforced here)
MAX_BULK = 50
FIELD = "followup_dates"


class Unreadable(Exception):
    """The stored history is not a JSON text."""


@bp.errorhandler(writes.Refused)
def _refused(e):
    return jsonify({"error": str(e)}), 403


@bp.errorhandler(LookupError)
def _missing(e):
    return jsonify({"error": str(e)}), 404


@bp.errorhandler(Unreadable)
def _unreadable(e):
    return jsonify({"error": "Follow-up history unreadable"}), 409


def _array(v) -> list:
    """A stored value as the Tracker reads it: a string is JSON-parsed, anything that is not an array is []."""
    if isinstance(v, str):
        v = json.loads(v)
    return v if isinstance(v, list) else []


def _live(cur, uid: str, lock: bool = True) -> list:
    cur.execute("SELECT followup_dates FROM properties WHERE uid = %s" + (" FOR UPDATE" if lock else ""), (uid,))
    row = cur.fetchone()
    if not row:
        raise LookupError(f"No properties row for {uid}")
    return _array(row["followup_dates"])


def _legacy(cur, uid: str, lock: bool = True) -> list:
    v = tracker.legacy_value(cur, uid, FIELD, lock)       # an error here propagates: the write is refused, nothing changes
    if v is None or v == "":
        return []
    try:
        return _array(v)
    except ValueError as e:
        raise Unreadable from e


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(t: datetime) -> str:
    return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")     # JS toISOString: 2026-12-23T08:30:12.345Z


def _fresh(entry, email: str, now: datetime) -> bool:
    """True when `entry` is this person's own and under WINDOW seconds old."""
    try:
        at = datetime.fromisoformat(entry["set_at"].replace("Z", "+00:00"))
        return entry["set_by"] == email and 0 <= (now - at).total_seconds() < WINDOW
    except (KeyError, TypeError, AttributeError, ValueError):
        return False


def _latest(entries: list) -> str:
    last = entries[-1] if entries else None
    return (last.get("date") or "") if isinstance(last, dict) else ""


def _entry(date: str, email: str, now: datetime) -> dict:
    return {"date": date, "set_by": email, "set_at": _stamp(now)}


def _save_legacy(cur, uid: str, entries: list) -> None:
    tracker.legacy_upsert(uid, FIELD, json.dumps(entries, separators=(",", ":"), ensure_ascii=False))(cur)


def _flat(ref: str):
    try:
        return tracker.target(g.user["person"], ref), None
    except PermissionError as e:
        return None, (jsonify({"error": str(e)}), 403)
    except LookupError as e:
        return None, (jsonify({"error": str(e)}), 404)


@bp.get("/<ref>")
@require_page("units")
def history(ref: str):
    """The flat's follow-up history (oldest first), whether this person may change it, and whether it has a Forms record at all
    (without one there is nothing to show or edit here). Anyone who sees the flat can read it."""
    p = g.user["person"]
    from . import units as api_units
    flat = api_units._data()["by_ref"].get(ref.upper())
    if flat is None:
        return jsonify({"error": f"No flat {ref}"}), 404
    if not access.sees(p, flat):
        return jsonify({"error": f"Not your flat: {ref}"}), 403
    if not flat["linked"]:
        return jsonify({"history": [], "can_edit": False, "linked": False})
    rec = next(r for r in flat["records"] if r["kind"] == "F" and r["ref"] == flat["linked"]["visit"])
    try:
        tracker.target(p, ref)
        can_edit = tracker.may(p, "followup_date") is None
    except PermissionError:
        can_edit = False
    conn = db.get_props_conn()
    try:
        with conn.cursor() as cur:
            entries = _legacy(cur, rec["ref"], lock=False) if rec["legacy"] else _live(cur, rec["ref"], lock=False)
    finally:
        conn.close()
    return jsonify({"history": entries, "can_edit": can_edit, "linked": True})


@bp.put("/<ref>")
@require_page("units")
def set_date(ref: str):
    p = g.user["person"]
    refusal = tracker.may(p, "followup_date")
    if refusal:
        return jsonify({"error": refusal}), 403
    t, err = _flat(ref)
    if err:
        return err
    date = (request.get_json(silent=True) or {}).get("date")
    if not isinstance(date, str) or (date and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date)):
        return jsonify({"error": "date must be YYYY-MM-DD, or empty to clear"}), 400
    uid, email = t["uid"], p["email"]

    def write(cur):
        entries = _legacy(cur, uid) if t["legacy"] else _live(cur, uid)
        now = _now()
        before = _latest(entries)
        if entries and _fresh(entries[-1], email, now):
            entries = entries[:-1]
        entries = [*entries, _entry(date, email, now)]
        if t["legacy"]:
            _save_legacy(cur, uid, entries)
        else:
            cur.execute("UPDATE properties SET followup_dates = %s::jsonb WHERE uid = %s", (json.dumps(entries), uid))
        tracker.log(uid, "followup_date_changed", "date", {"field": "followup_date", "old": before, "new": date}, p)(cur)
        return entries

    entries = writes.run("props", write, change=("F", uid))
    return jsonify({"history": entries})


@bp.post("/bulk")
@require_page("units")
def bulk():
    """Admins: one new date on up to 50 flats. Flats outside their scope or without a Forms record are skipped and listed."""
    p = g.user["person"]
    if tracker.role(p) != "admin":
        return jsonify({"error": "Access denied"}), 403
    body = request.get_json(silent=True) or {}
    refs = [r for r in (body.get("refs") or []) if isinstance(r, str) and r.strip()] if isinstance(body.get("refs"), list) else []
    date = body.get("date")
    if not refs:
        return jsonify({"error": "refs array is required"}), 400
    if len(refs) > MAX_BULK:
        return jsonify({"error": f"Max {MAX_BULK} refs per request"}), 400
    if not isinstance(date, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date):
        return jsonify({"error": "date must be YYYY-MM-DD"}), 400
    targets, skipped = {}, []
    for ref in dict.fromkeys(refs):
        try:
            t = tracker.target(p, ref)
        except (PermissionError, LookupError) as e:
            skipped.append({"ref": ref, "reason": str(e)})
            continue
        targets.setdefault(t["uid"], t)
    entry = _entry(date, p["email"], _now())

    def write(cur):
        done = []
        for uid, t in targets.items():
            try:
                entries = _legacy(cur, uid) if t["legacy"] else _live(cur, uid)
            except LookupError as e:                 # no properties row: skip it, keep the rest
                skipped.append({"ref": uid, "reason": str(e)})
                continue
            if t["legacy"]:
                _save_legacy(cur, uid, [*entries, entry])
            else:
                cur.execute("UPDATE properties SET followup_dates = COALESCE(followup_dates, '[]'::jsonb) || jsonb_build_array(%s::jsonb) WHERE uid = %s",
                            (json.dumps(entry), uid))
            tracker.log(uid, "followup_date_changed", "date", {"field": "followup_date", "old": _latest(entries), "new": date}, p, source="supply_crm_bulk")(cur)
            done.append(uid)
        return done

    done = writes.run("props", write, change=lambda uids: [("F", uid) for uid in uids])
    return jsonify({"updated": done, "skipped": skipped})
