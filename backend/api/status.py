"""The Supply Closure Tracker's status override on a flat (spec docs/phase1-tracker-spec.md §5a, §5b; plan ruling 2).

PUT /api/status/<ref> {value}: value must be one of tracker.MANUAL_STATUSES ('Cancelled Post Token' never). The Cancelled Post Token lock is read
from the LOCKED row inside the write's transaction and fails CLOSED. Live rows: status_override, status_override_at = NOW() (naive UTC) and
is_token_refunded = false (value is never CPT after validation) in one UPDATE (trg_cp_inventory_status fires inside it), with the status_changed log; then the CP card is mirrored
(cp_mirror.sync, after the commit, never fails the request). LEGACY-* rows: legacy_edits, no mirror.
"""
from __future__ import annotations

import logging

from flask import Blueprint, g, jsonify, request

from .. import writes
from ..services import cp_mirror, tracker
from .auth import require_page

bp = Blueprint("status", __name__, url_prefix="/api/status")
LOCKED = "This lead is Cancelled Post Token — its stage is locked and cannot be changed."
_log = logging.getLogger(__name__)


@bp.errorhandler(writes.Refused)
def _refused(e):
    return jsonify({"error": str(e)}), 403


@bp.errorhandler(LookupError)
def _missing(e):
    return jsonify({"error": str(e)}), 404


def _locked(row: dict) -> bool:
    return row["is_token_refunded"] is True or row["status_override"] == tracker.CPT


@bp.put("/<ref>")
@require_page("units")
def change(ref: str):
    p = g.user["person"]
    value = (request.get_json(silent=True) or {}).get("value")
    if value not in tracker.MANUAL_STATUSES:
        return jsonify({"error": f"Invalid status: {value}"}), 400
    refusal = tracker.may(p, "status_override")
    if refusal:
        return jsonify({"error": refusal}), 403
    try:
        t = tracker.target(p, ref)
    except PermissionError as e:
        return jsonify({"error": str(e)}), 403
    uid = t["uid"]

    def entry(old: str):
        return tracker.log(uid, "status_changed", "status", {"field": "status", "old": old, "new": value}, p)

    if t["legacy"]:
        def write(cur):
            old = tracker.legacy_value(cur, uid, "status_override", lock=True) or ""
            if old == tracker.CPT:
                raise writes.Refused(LOCKED)
            tracker.legacy_upsert(uid, "status_override", value)(cur)
            if old != value:
                entry(old)(cur)

        writes.run("props", write, change=("F", uid))
        return jsonify({"ok": True, "mirror": None})

    old = {}

    def guard(row):
        try:
            locked = _locked(row)
        except Exception:       # the lock must fail closed: an unreadable row is treated as locked
            _log.exception("status lock check on %s failed; refused", uid)
            return LOCKED
        old["v"] = row["status_override"] or ""
        return LOCKED if locked else None

    def log(cur, saved):
        if old["v"] != value:
            entry(old["v"])(cur)

    writes.update("props", "properties", {"uid": uid},
                  {"status_override": value, "status_override_at": writes.NOW, "is_token_refunded": False},
                  guard=guard, logs=[log], guard_cols=("status_override", "is_token_refunded"), change=("F", uid))
    return jsonify({"ok": True, "mirror": cp_mirror.sync(uid)})
