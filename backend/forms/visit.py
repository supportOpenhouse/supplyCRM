"""Form 2, Visit Form (Audit), and what can be done to a scheduled visit: cancel, reassign, reschedule (Forms routes/visit.js)."""
from __future__ import annotations

import json
import re

from flask import Blueprint, jsonify, request

from .. import writes
from ..api.auth import require_page
from . import auth, calendar, history, slots, store, whatsapp
from .schedule import db_refusals, number

bp = Blueprint("forms_visit", __name__, url_prefix="/api/forms/visit")
store.answers(bp)
db_refusals(bp)

FORM = ("source", "demand_price", "owner_broker_name", "first_name", "last_name", "contact_no", "city", "locality", "society_name", "unit_no", "tower_no",
        "floor", "configuration", "area_sqft", "extra_area", "bathrooms", "balconies", "gas_pipeline", "parking", "furnishing", "furnishing_details",
        "total_lifts", "total_floors_tower", "total_flats_floor", "exit_facing", "exit_compass_image", "video_link", "balcony_details",
        "additional_images", "visit_remarks", "parking_image", "lift_panel_image")
AS_SENT = ("source", "owner_broker_name", "contact_no", "city", "locality", "society_name", "unit_no", "configuration", "parking")   # "" stays ""
LISTS = ("extra_area", "furnishing_details", "balcony_details", "additional_images")
COUNTS = ("bathrooms", "balconies", "total_lifts", "total_floors_tower", "total_flats_floor")
MOVE = (*whatsapp.VISIT_COLS, "visit_date_history", "visit_submitted_at")


def _value(col: str, v):
    if col in ("demand_price", "area_sqft"):
        return number(v)
    if col in COUNTS:           # every one is required on the form; without it the save is refused, as in Forms
        m = re.match(r"\s*([+-]?[0-9]+)", str(v if v is not None else ""))
        return m[1] if m else "NaN"
    if col in LISTS:
        return json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v or "[]"
    return v if col in AS_SENT else v or None


@bp.get("/uids")
@require_page("forms_visit")
def uids():
    clause, params = auth.visible_sql(auth.me())
    return jsonify(store.query("SELECT uid, city, society_name, unit_no, tower_no, owner_broker_name FROM properties"
                               f" WHERE schedule_submitted_at IS NOT NULL AND {slots.LIVE}{clause} ORDER BY created_at DESC", params))


@bp.get("/prefill/<uid>")
@require_page("forms_visit")
def prefill(uid):
    return jsonify(store.read(uid, (*FORM, "schedule_date", "schedule_time", "schedule_submitted_at", "visit_submitted_at", "is_dead"), auth.me()))


@bp.post("/submit")
@require_page("forms_visit")
def submit():
    user, d = auth.me(), request.get_json(silent=True) or {}
    uid = d.get("uid")
    if not uid:
        raise store.Stop("UID required")
    cols = (*FORM, "visit_submitted_at")

    def write(cur):
        old = store.lock(cur, uid, cols, user)
        store.save(cur, uid, {**{c: _value(c, d.get(c)) for c in FORM}, "visit_submitted_at": writes.NOW, "updated_at": writes.NOW})
        new = store.lock(cur, uid, cols, None)
        store.note_submit(cur, uid, "visit_submitted", 2, user, old=old if old["visit_submitted_at"] else None, new=new)
        return new
    row = store.run(uid, write)
    store.later(whatsapp.visit_completed, row, user)
    store.later(calendar.sync, uid, "done", user["id"])
    return jsonify({"success": True, "uid": uid})


def cancel(cur, p: dict, cancel_reason: str | None) -> None:
    """`p` = the locked row with visit_date_history and schedule_date. No reason (only the external API) keeps the one already there."""
    store.save(cur, p["uid"], {"is_dead": True, **({"cancel_reason": cancel_reason} if cancel_reason else {}),
                               "visit_date_history": history.cancelled(p["visit_date_history"], p["schedule_date"]), "updated_at": writes.NOW})


@bp.post("/dead/<uid>")
@require_page("forms_visit")
def dead(uid):
    user = auth.me()
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()

    def write(cur):
        p = store.lock(cur, uid, (*MOVE, "is_dead", *history.AMA_COLS), user)
        if p["is_dead"]:
            raise store.Stop({"success": True, "uid": uid, "already_cancelled": True}, 200)
        if history.ama_signed(p):
            raise store.Stop({"error": history.AMA_LOCK_MSG, "ama_locked": True}, 409)
        if p["visit_submitted_at"]:
            raise store.Stop("Visit already completed, cannot cancel. To drop this property, cancel the deal instead.")
        if not reason:
            raise store.Stop("Cancel reason is required")
        cancel(cur, p, f"Cancelled : {reason}")
        store.note(cur, uid, "visit_cancelled", "status", user, {"old": False, "new": True, "cancel_reason": f"Cancelled : {reason}"})
        return p
    p = store.run(uid, write)
    store.later(whatsapp.visit_cancelled, p, user["name"] or user["email"], user)
    store.later(calendar.sync, uid, "delete", user["id"])
    return jsonify({"success": True, "uid": uid})


@bp.post("/uncancel/<uid>")
@require_page("forms_visit")
def uncancel(uid):
    raise store.Stop({"error": history.UNCANCEL_LOCK_MSG, "uncancel_locked": True}, 409)


# The four below are buttons of My Properties, which every Forms person has, with or without Form 2 (Forms let them through too).

@bp.post("/reassign/<uid>")
@require_page("forms_my_properties")
def reassign(uid):
    user, field_exec = auth.me(), (request.get_json(silent=True) or {}).get("field_exec")
    if not field_exec:
        raise store.Stop("Select a person")

    def write(cur):
        p = store.lock(cur, uid, MOVE, user)
        slots.check(cur, field_exec, p["schedule_date"], p["schedule_time"], uid)
        store.save(cur, uid, {"field_exec": field_exec, "updated_at": writes.NOW})
        store.note(cur, uid, "visit_reassigned", "schedule", user, {"old_exec": p["field_exec"], "new_exec": field_exec})
        return p
    p = store.run(uid, write)
    store.later(whatsapp.visit_reassigned, p, field_exec, user)
    store.later(calendar.sync, uid, "update", user["id"])
    return jsonify({"success": True, "uid": uid, "field_exec": field_exec})


def moved(p: dict, day, time) -> dict:
    """The columns of a new date / time; the old date goes into the history only when the date really changes."""
    out = {"schedule_date": day, "schedule_time": time, "updated_at": writes.NOW}
    if history.date_str(p["schedule_date"]) != history.date_str(day):
        out["visit_date_history"] = history.rescheduled(p["visit_date_history"], p["schedule_date"], day)
    return out


@bp.post("/reschedule/<uid>")
@require_page("forms_my_properties")
def reschedule(uid):
    user, d = auth.me(), request.get_json(silent=True) or {}
    day, time = d.get("schedule_date"), d.get("schedule_time")
    if not day:
        raise store.Stop("Date is required")
    if not time:
        raise store.Stop("Time is required")
    if str(day) < history.today():
        raise store.Stop("Cannot schedule in the past")

    def write(cur):
        p = store.lock(cur, uid, MOVE, user)
        if p["visit_submitted_at"]:
            raise store.Stop("Visit already completed, cannot reschedule")
        slots.check(cur, p["field_exec"], day, time, uid)
        store.save(cur, uid, moved(p, day, time))
        store.note(cur, uid, "visit_rescheduled", "schedule", user,
                   {"old_date": p["schedule_date"], "new_date": day, "old_time": p["schedule_time"], "new_time": time})
    store.run(uid, write)
    store.later(calendar.sync, uid, "update", user["id"])
    return jsonify({"success": True, "uid": uid, "schedule_date": day, "schedule_time": time})


@bp.post("/update/<uid>")
@require_page("forms_my_properties")
def update(uid):
    """Reassign and reschedule in one save."""
    user, d = auth.me(), request.get_json(silent=True) or {}
    given = {k: d[k] for k in ("field_exec", "schedule_date", "schedule_time") if d.get(k)}

    def write(cur):
        p = store.lock(cur, uid, MOVE, user)
        if p["visit_submitted_at"]:
            raise store.Stop("Visit already completed")
        if given.get("schedule_date") and str(given["schedule_date"]) < history.today():
            raise store.Stop("Cannot schedule in the past")
        if not given:
            raise store.Stop("Nothing to update")
        new = {**{k: p[k] for k in ("field_exec", "schedule_date", "schedule_time")}, **given}
        slots.check(cur, new["field_exec"], new["schedule_date"], new["schedule_time"], uid)
        store.save(cur, uid, {**moved(p, new["schedule_date"], new["schedule_time"]), "field_exec": new["field_exec"]})
        if "field_exec" in given:
            store.note(cur, uid, "visit_reassigned", "schedule", user, {"old_exec": p["field_exec"], "new_exec": new["field_exec"]})
        if "schedule_date" in given or "schedule_time" in given:
            store.note(cur, uid, "visit_rescheduled", "schedule", user, {"old_date": p["schedule_date"], "new_date": new["schedule_date"],
                                                                         "old_time": p["schedule_time"], "new_time": new["schedule_time"]})
        return {**p, "schedule_date": new["schedule_date"], "schedule_time": new["schedule_time"]}   # Forms told the new person the OLD time
    p = store.run(uid, write)
    if "field_exec" in given:
        store.later(whatsapp.visit_reassigned, p, given["field_exec"], user)
    store.later(calendar.sync, uid, "update", user["id"])
    return jsonify({"success": True, "uid": uid, **given})


@bp.post("/notify/<uid>")
@require_page("forms_my_properties")
def notify(uid):
    user = auth.me()
    p = store.read(uid, (*whatsapp.VISIT_COLS, "schedule_submitted_at"), user)
    if not p["schedule_submitted_at"]:
        raise store.Stop("Schedule not submitted")
    whatsapp.visit_scheduled(p, user)
    return jsonify({"success": True, "uid": uid})
