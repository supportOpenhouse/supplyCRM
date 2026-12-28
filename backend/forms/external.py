"""Visits booked, cancelled and moved by the portals: POST /api/external/{schedule,cancel,reschedule} with X-Internal-Key (Forms routes/external.js).
Same bodies, answers and status codes: Direct's backend/direct/api/visits.py and CP's backend/cp/routes/admin.py read them."""
from __future__ import annotations

import hmac
import re

from flask import Blueprint, jsonify, request

from .. import config, writes
from . import calendar, history, slots, store, whatsapp
from .schedule import db_refusals, new_visit, society_open
from .visit import MOVE, cancel, moved

bp = Blueprint("forms_external", __name__, url_prefix="/api/external")
store.answers(bp)
db_refusals(bp)

CITIES, SOURCES = ("Gurgaon", "Noida", "Ghaziabad"), ("CP", "Direct", "CP Listing")
REQUIRED = ("lead_id", "city", "source", "schedule_date", "schedule_time", "first_name", "contact_no", "society_name", "locality", "area_sqft",
            "configuration", "assigned_by", "field_exec")


@bp.before_request
def key():
    if not config.FORMS_OPEN:
        raise store.Stop("Supply Forms is not open in Supply CRM yet. Use the Forms app.", 503)
    if not config.FORMS_EXTERNAL_KEY:
        raise store.Stop("INTERNAL_API_KEY not configured on server", 500)
    if not hmac.compare_digest(request.headers.get("X-Internal-Key", "").encode(), config.FORMS_EXTERNAL_KEY.encode()):
        raise store.Stop("Invalid or missing X-Internal-Key", 401)


def _slot(cur, *visit) -> None:
    """slots.check in this API's documented 409 shape."""
    try:
        slots.check(cur, *visit)
    except store.Stop as e:
        if e.status != 409:
            raise
        raise store.Stop({**e.body, "error": "Slot conflict", "message": e.body["error"]}, 409)


def _actor(d: dict, name: str) -> dict:
    return {"email": d.get("actor_email") or None, "name": d.get("actor_name") or name}


def _latest(lead_id: str) -> str:
    found = store.query("SELECT uid FROM properties WHERE lead_id = %s ORDER BY created_at DESC LIMIT 1", (lead_id,))
    if not found:
        raise store.Stop(f"no visit found for lead_id {lead_id}", 404)
    return found[0]["uid"]


@bp.post("/schedule")
def schedule():
    d = request.get_json(silent=True) or {}
    missing = [f for f in REQUIRED if d.get(f) in (None, "")]
    if missing:
        raise store.Stop({"error": "Missing required fields", "missing": missing})
    if d["city"] not in CITIES:
        raise store.Stop(f"Unsupported city: {d['city']}. Allowed: {', '.join(CITIES)}")
    if d["source"] not in SOURCES:
        raise store.Stop(f"Unsupported source: {d['source']}. Allowed: {', '.join(SOURCES)}")
    society_open(d["society_name"], d["locality"])
    phone = re.sub(r"[^0-9]", "", str(d["contact_no"]))
    if len(phone) != 10 or phone[0] == "0":
        raise store.Stop("contact_no must be 10 digits with no leading 0")
    if str(d["schedule_date"]) < history.today():
        raise store.Stop("schedule_date cannot be in the past")
    asked = [str(d["assigned_by"]).lower(), str(d["field_exec"]).lower()]
    active = {r["name"].lower() for r in store.query("SELECT name FROM users WHERE LOWER(name) = ANY(%s) AND is_active", (asked,))}
    for field, name in zip(("assigned_by", "field_exec"), asked):
        if name not in active:
            raise store.Stop(f"{field} '{d[field]}' is not an active user in Forms app")
    lead, actor = str(d["lead_id"]), _actor(d, "CP Listings App")

    def write(cur):
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"lead:{lead}",))        # the same lead sent twice at once is one visit
        cur.execute(f"SELECT uid FROM properties WHERE lead_id = %s AND {slots.LIVE} ORDER BY created_at DESC LIMIT 1", (lead,))
        if live := cur.fetchone():
            raise store.Stop({"success": True, "uid": live["uid"], "already_existed": True}, 200)
        cur.execute("SELECT uid FROM properties WHERE lead_id = %s AND is_dead IS TRUE ORDER BY created_at DESC LIMIT 1", (lead,))
        before = (cur.fetchone() or {}).get("uid")          # a cancelled visit stays cancelled: this is a new flat, and the log links the two
        if slots.to_min(d["schedule_time"]) is None:
            raise store.Stop("schedule_time must be in HH:MM format")
        _slot(cur, d["field_exec"], d["schedule_date"], d["schedule_time"])
        row = new_visit(cur, {**d, "lead_id": lead, "contact_no": phone, "source": "CP" if d["source"] == "CP Listing" else d["source"]})
        store.note(cur, row["uid"], "schedule_submitted_via_external", "form", actor,
                   {"source_app": d.get("source_app") or "CP Listings", "lead_id": lead, "form": "schedule", "form_number": 1, "previous_cancelled_uid": before})
        return row, before
    row, before = writes.run("props", write, change=lambda r: ("F", r[0]["uid"]))
    store.later(whatsapp.visit_scheduled, row, actor)
    store.later(calendar.sync, row["uid"], "create")
    return jsonify({"success": True, "uid": row["uid"], "already_existed": False, "revived": False, "previous_cancelled_uid": before})


@bp.post("/cancel")
def cancel_visit():
    d = request.get_json(silent=True) or {}
    if not d.get("lead_id"):
        raise store.Stop("lead_id required")
    uid, actor = _latest(str(d["lead_id"])), _actor(d, "External API")
    reason = str(d.get("reason") or "").strip()
    cancel_reason = f"Cancelled : {reason}" if reason else None

    def write(cur):
        p = store.lock(cur, uid, (*MOVE, "is_dead", *history.AMA_COLS), None)
        if p["is_dead"]:
            raise store.Stop({"success": True, "uid": uid, "already_cancelled": True}, 200)
        if history.ama_signed(p):
            raise store.Stop({"error": history.AMA_LOCK_MSG, "ama_locked": True}, 409)
        if p["visit_submitted_at"]:
            raise store.Stop("visit already completed, cannot cancel")
        cancel(cur, p, cancel_reason)
        store.note(cur, uid, "visit_cancelled_via_external", "status", actor,
                   {"old": False, "new": True, **({"cancel_reason": cancel_reason} if cancel_reason else {})})
        store.note(cur, uid, "visit_cancel_reason", "note", actor,
                   {"cancelled_from": d.get("cancelled_from") or d.get("source_app") or "External", "reason": reason or None})
        return p
    p = store.run(uid, write)
    store.later(whatsapp.visit_cancelled, p, actor["name"], actor)
    store.later(calendar.sync, uid, "delete")
    return jsonify({"success": True, "uid": uid, "already_cancelled": False})


@bp.post("/reschedule")
def reschedule():
    d = request.get_json(silent=True) or {}
    for field in ("lead_id", "schedule_date", "schedule_time"):
        if not d.get(field):
            raise store.Stop(f"{field} required")
    day, time = d["schedule_date"], d["schedule_time"]
    if slots.to_min(time) is None:
        raise store.Stop("schedule_time must be in HH:MM format")
    if str(day) < history.today():
        raise store.Stop("schedule_date cannot be in the past")
    uid, actor = _latest(str(d["lead_id"])), _actor(d, "External API")
    new_exec, moved_from = str(d.get("field_exec") or "").strip(), d.get("rescheduled_from") or d.get("source_app") or "External"

    def write(cur):
        p = store.lock(cur, uid, (*MOVE, "is_dead"), None)
        if p["is_dead"]:
            raise store.Stop("visit is cancelled, cannot reschedule")
        if p["visit_submitted_at"]:
            raise store.Stop("visit already completed, cannot reschedule")
        if new_exec:
            cur.execute("SELECT 1 FROM users WHERE LOWER(name) = LOWER(%s) AND is_active LIMIT 1", (new_exec,))
            if not cur.fetchone():
                raise store.Stop(f"field_exec '{new_exec}' is not an active user in Forms app")
        final = new_exec or p["field_exec"]
        _slot(cur, final, day, time, uid)
        store.save(cur, uid, {**moved(p, day, time), "field_exec": final})
        store.note(cur, uid, "visit_rescheduled_via_external", "schedule", actor,
                   {"old_date": p["schedule_date"], "new_date": day, "old_time": p["schedule_time"], "new_time": time,
                    "old_field_exec": p["field_exec"], "new_field_exec": final, "rescheduled_from": moved_from})
        reassigned = bool(new_exec) and new_exec.lower() != (p["field_exec"] or "").lower()
        if reassigned:
            store.note(cur, uid, "visit_reassigned_via_external", "assignment", actor, {"old": p["field_exec"] or None, "new": final, "source": moved_from})
        return {**p, "schedule_date": day, "schedule_time": time, "field_exec": final}, reassigned
    p, reassigned = store.run(uid, write)
    store.later(calendar.sync, uid, "update")
    if reassigned:
        store.later(whatsapp.visit_reassigned, p, p["field_exec"], actor)
    else:
        store.later(whatsapp.visit_scheduled, p, actor)
    return jsonify({"success": True, "uid": uid, "schedule_date": day, "schedule_time": time, "field_exec": p["field_exec"]})
