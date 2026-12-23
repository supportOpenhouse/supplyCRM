"""After a status change, copy the trigger's CP status onto the CP portal's card (plan ruling 2, spec §5b).

Source = Properties `cp_inventory_status` (filled by trg_cp_inventory_status inside our own transaction), key = CP
`submissions.forms_uid` (the Tracker's key) AND `public_id = cp_inventory_status.cp_id` (CP's own key: forms_uid isn't unique, public_id is). The rules are CP's own board sync (CP-Inventory-Portal backend/routes/admin.py
`_sync_status_from_cp_inventory`), so the two never undo each other:
- status <- cp_status (trimmed; 'Duplicate Rejected' = 'Rejected'), only for one of CP's VALID_STAGES and only when it differs;
  a card in 'Visit Cancelled' never moves; a blank cp_status leaves the status alone; deleted cards are skipped.
- status_reason <- supply_status: on a stage change it is mirrored, or cleared (NULL) when the source is blank;
  with no stage change it is overwritten only by a non-blank, different value.
- one submission_events 'status_change' row only when the stage moved.
Runs after our commit (another database): never raises; a failure is logged and CP's own sync heals it.
"""
from __future__ import annotations

import logging

from .. import writes
from ..db import get_cp_conn, get_props_conn

_log = logging.getLogger(__name__)
VALID_STAGES = {"Unapproved", "Submitted", "Visit Requested", "Offer", "Closure", "Visit Scheduled", "Visit Completed", "Visit Cancelled",
                "Price Rejected", "Rejected"}
FINAL = {"Visit Cancelled"}
EVENT_TEXT = "Status synced from cp_inventory_status."


def _read(get, q: str, params) -> list[dict]:
    conn = get()
    try:
        with conn.cursor() as cur:
            cur.execute(q, params)
            return cur.fetchall()
    finally:
        conn.close()


def plan(old_status: str, old_reason: str | None, cp_status: str | None, supply_status: str | None) -> dict:
    """The columns CP's sync would set on this card ({} = nothing to do). status_reason None = cleared."""
    cp, supply = (cp_status or "").strip(), (supply_status or "").strip()
    mapped = "Rejected" if cp == "Duplicate Rejected" else cp
    out = {}
    if cp and old_status not in FINAL and mapped not in VALID_STAGES:
        _log.warning("CP mirror: ignoring unrecognised cp_status=%r", cp)
    if cp and old_status not in FINAL and mapped in VALID_STAGES and mapped != old_status:
        out["status"] = mapped
        if supply and supply != (old_reason or ""):
            out["status_reason"] = supply
        elif not supply and old_reason:
            out["status_reason"] = None
    elif supply and supply != (old_reason or ""):
        out["status_reason"] = supply
    return out


def sync(uid: str) -> str:
    """'updated' | 'same' | 'kept_cancelled' | 'no_cp' | 'error'."""
    try:
        src = _read(get_props_conn, "SELECT cp_id, supply_status, cp_status FROM cp_inventory_status WHERE uid = %s AND valid_cp_id = true", (uid,))
        if not src:
            return "no_cp"
        subs = _read(get_cp_conn, "SELECT id, public_id, status, status_reason FROM submissions WHERE forms_uid = %s AND public_id = %s AND deleted_at IS NULL ORDER BY id",
                     (uid, src[0]["cp_id"]))
        if not subs:
            return "no_cp"
        results = []
        for s in subs:
            sets = plan(s["status"], s["status_reason"], src[0]["cp_status"], src[0]["supply_status"])
            if sets:
                logs = [writes.cp_event(s["id"], "status_change", s["status"], sets["status"], EVENT_TEXT, None, None)] if "status" in sets else []
                try:      # the status is re-asserted in the key, as CP does: a card moved meanwhile is left alone
                    writes.update("cp", "submissions", {"id": s["id"], "status": s["status"]}, sets, guard=None, logs=logs,
                                  change=("C", s["public_id"] or f"S{s['id']}"))
                except LookupError:
                    _log.info("CP mirror: card %s moved from %r meanwhile; left alone", s["id"], s["status"])
                    sets = {}
            results.append("kept_cancelled" if s["status"] in FINAL else "updated" if sets else "same")
        return next(r for r in ("updated", "kept_cancelled", "same") if r in results)
    except Exception:
        _log.exception("CP mirror for %s failed; CP's own board sync will catch up", uid)
        return "error"
