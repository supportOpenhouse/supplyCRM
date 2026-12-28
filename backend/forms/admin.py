"""Supply Forms' admin panel and My Properties (server.js `/api/properties`, `/api/admin/*`, `/api/my-properties`).

No bank, KYC or loan column leaves here: those show only inside Form 3 / Form 5 (user, Dec 28). So the property editor has fewer fields than
Forms' own. Not ported: the user list (our Users page) and "Cancelled Pre Token" (done in Transaction Management's deal page)."""
from __future__ import annotations

import json
import math
import re
from datetime import date, datetime
from decimal import Decimal

import psycopg2
from flask import Blueprint, jsonify, request
from psycopg2 import sql

from .. import writes
from ..api.auth import require_page
from ..services.logs import hide
from . import auth, history, slots, store

bp = Blueprint("forms_admin", __name__, url_prefix="/api/forms")
store.answers(bp)

STAMPS = ("schedule_submitted_at", "visit_submitted_at", "token_submitted_at", "token_is_draft", "token_deal_submitted_at", "ama_submitted_at",
          "pending_request_submitted_at", "listing_submitted_at", "cp_bill_submitted_at", "final_submitted_at")
PANEL = ("uid", "lead_id", "city", "locality", "society_name", "unit_no", "tower_no", "configuration", "owner_broker_name", "first_name", "last_name",
         "contact_no", "assigned_by", "field_exec", "token_requested_by", "is_dead", "is_token_refunded", "replicated", "replicated_from",
         "schedule_date", "schedule_time", *STAMPS, "created_at")
MINE = ("uid", "city", "locality", "society_name", "unit_no", "tower_no", "floor", "area_sqft", "configuration", "demand_price", "source",
        "owner_broker_name", "contact_no", "assigned_by", "field_exec", "schedule_date", "schedule_time", "is_dead", "is_token_refunded", *STAMPS)
CANCELS = ("is_dead", "is_token_refunded")
# Every field Forms' editor can change (its ADMIN_EDITABLE, as far as its page has a box for it), less the bank, KYC and loan ones.
EDIT = ("city", "locality", "society_name", "unit_no", "tower_no", "floor", "area_sqft", "configuration", "demand_price", "source", "owner_broker_name",
        "first_name", "last_name", "contact_no", "assigned_by", "field_exec", "schedule_date", "schedule_time", "co_owner", "co_owner_number", "lead_id",
        "extra_area", "bathrooms", "balconies", "gas_pipeline", "parking", "furnishing", "total_lifts", "total_floors_tower", "total_flats_floor",
        "exit_facing", "video_link", "visit_remarks",
        "deal_model", "seller_brokerage_pct", "seller_brokerage_gst_inclusive", "token_requested_by", "registry_status", "occupancy_status",
        "key_handover_date", "guaranteed_sale_price", "performance_guarantee", "total_deposit", "refundable_deposit", "initial_period",
        "rent_payable_initial_period", "grace_period", "rent_payable_grace_period", "token_remarks", "token_remarks_printed", "deal_token_amount",
        "deal_transfer_date", "owner_email", "co_owner_email", "third_owner_email", "broker_email",
        "ama_pg_non_forfeitable", "ama_beta_max_pct", "ama_beta_min_pct", "ama_payment_structure", "ama_maint_alignment", "ama_elec_alignment",
        "ama_special_terms", "docs_verification_mode", "ama_date", "owner_will_vacate", "remaining_amount",
        "super_area", "carpet_area", "seller_residential_status", "sellers_available_on_registry", "listing_asking_price", "society_age_years",
        "total_units", "maintenance_charges", "society_move_in_charges", "electricity_charges", "water_supply", "dg_charges", "alpha_beta", "beta_pct",
        "seller_location", "club_facility", "circle_rate", "parking_number",
        "cp_code", "cp_name", "cp_phone", "cp_firm", "cp_email", "deal_type", "oh_acquired_model", "agreed_brokerage", "deal_value",
        "total_brokerage_amount", "to_be_released_now", "incentive_visit", "incentive_owner_meeting", "total_cp_amount", "gst_applicable", "cp_bill_remarks",
        *CANCELS, "token_request_email_sent", "token_deal_email_sent", "pending_request_email_sent", "cp_bill_email_sent", "final_email_sent")
SHOWN = (*EDIT, *STAMPS, "replicated", "replicated_from", "cancel_reason", "furnishing_details", "documents_available", "exit_compass_image",
         "ama_prop_docs", "signed_ama_url", "cp_ama_signed_url")


def _tag(rows: list[dict]) -> list[dict]:
    """society_category (1 / 2 / 3 or None) on each row, by society name; a name filed under two cities goes by the flat's city."""
    bucket = lambda c: "noida" if (b := (c or "").strip().lower()) == "greater noida" else b
    by_name: dict[str, dict] = {}
    for s in store.query("SELECT lower(trim(society_name)) AS name, city, category FROM master_societies WHERE COALESCE(trim(society_name), '') <> ''"):
        cities = by_name.setdefault(s["name"], {})
        if cities.get(bucket(s["city"])) is None:
            cities[bucket(s["city"])] = s["category"]
    for r in rows:
        cities = by_name.get((r["society_name"] or "").strip().lower(), {})
        r["society_category"] = cities.get(bucket(r["city"]), next(iter(cities.values())) if len(cities) == 1 else None)
    return rows


def _flats(cols) -> list[dict]:
    where, params = auth.visible_sql(auth.me())
    return _tag(store.query(f"SELECT {', '.join(cols)} FROM properties WHERE TRUE{where} ORDER BY created_at DESC", params))


@bp.get("/properties")
@require_page("forms_admin")
def panel():
    return jsonify(_flats(PANEL))


@bp.get("/my-properties")
@require_page("forms_my_properties")
def mine():
    return jsonify(_flats(MINE))


def _admin() -> dict:
    user = auth.me()
    if not user["is_admin"]:
        raise store.Stop("Admin access required", 403)
    return user


# ── Add society ──
LAT, LNG, MIN_YEAR = (27.8, 29.2), (76.3, 78.0), 1950       # the NCR box catches swapped and mistyped coordinates


@bp.get("/admin/society-options")
@require_page("forms_admin")
def society_options():
    _admin()
    lists = store.query("SELECT " + ", ".join(f"ARRAY(SELECT DISTINCT {c}::text FROM master_societies WHERE {c} <> '' ORDER BY 1) AS {name}" for c, name in
                                              (("city", "cities"), ("locality", "localities"), ("micro_market", "micro_markets"))))[0]
    return jsonify({**lists, "rules": {"minYear": MIN_YEAR, "maxYear": date.today().year, "latMin": LAT[0], "latMax": LAT[1], "lngMin": LNG[0], "lngMax": LNG[1]}})


def _number(v) -> float:
    try:
        return float(str(v).strip())
    except ValueError:
        return math.nan


@bp.post("/admin/society")
@require_page("forms_admin")
def add_society():
    user, b = _admin(), request.get_json(silent=True) or {}
    text = lambda k: str(b.get(k) or "").strip()
    city, locality, name = text("city"), text("locality"), text("society_name")
    if not (city and locality and name):
        raise store.Stop("City, Locality and Society Name are all required")
    year, lat, lng = (_number(b.get(k)) for k in ("possession_year", "latitude", "longitude"))
    if not (year.is_integer() and MIN_YEAR <= year <= date.today().year):
        raise store.Stop(f"Year of Possession must be a year between {MIN_YEAR} and {date.today().year}")
    lat_ok, lng_ok = LAT[0] <= lat <= LAT[1], LNG[0] <= lng <= LNG[1]
    if not (lat_ok and lng_ok):
        if LAT[0] <= lng <= LAT[1] and LNG[0] <= lat <= LNG[1]:
            raise store.Stop("Latitude and Longitude look swapped — latitude is ~28, longitude is ~77 in NCR")
        raise store.Stop(f"Longitude must be within NCR ({LNG[0]} to {LNG[1]}), e.g. 77.0266" if lat_ok else f"Latitude must be within NCR ({LAT[0]} to {LAT[1]}), e.g. 28.4595")
    row = {"city": city, "locality": locality, "society_name": name, "micro_market": text("micro_market") or locality, "possession_year": int(year),
           "latitude": lat, "longitude": lng}

    def write(cur):
        cur.execute("SELECT 1 FROM master_societies WHERE lower(city) = lower(%s) AND lower(locality) = lower(%s) AND lower(society_name) = lower(%s)", (city, locality, name))
        if cur.fetchone():
            raise store.Stop(f'"{name}" already exists in {locality}, {city}', 409)
        cur.execute(f"INSERT INTO master_societies ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))}) RETURNING id", list(row.values()))
        new = cur.fetchone()["id"]
        store.note(cur, None, "society_added", "master_data", user, row)
        return new
    return jsonify({"success": True, "id": writes.run("props", write), **row})


# ── One property ──
def _shown(uid: str, user: dict) -> dict:
    row = store.read(uid, SHOWN, user)
    row["ama_prop_docs"] = hide(row["ama_prop_docs"])
    return _tag([row])[0]


@bp.get("/admin/property/<uid>")
@require_page("forms_admin")
def property_detail(uid):
    return jsonify(_shown(uid, _admin()))


def _ticked(v) -> bool:
    """A cancel box. Anything unclear is refused: a wrong True cancels the deal in Transaction Management for good."""
    if v in (True, "true"):
        return True
    if v in (False, "false", "", None):
        return False
    raise store.Stop("A cancel box is either true or false")


def _same(old, new) -> bool:
    """Is the posted value (text, as a page sends it) what the column holds already?"""
    if new is None or old is None:
        return new is old or old == ""
    if isinstance(old, bool):
        return str(new).lower() == str(old).lower()
    if isinstance(old, (int, float, Decimal)):
        return _number(new) == float(old)
    if isinstance(old, (date, datetime)):
        return str(new)[:10] == old.isoformat()[:10]
    if isinstance(old, (list, dict)):
        try:
            return json.loads(new) == old
        except ValueError:
            return False
    return str(new) == old


@bp.post("/admin/property/<uid>")
@require_page("forms_admin")
def property_save(uid):
    """{column: new value, …, cancel_reason?}: only what the person changed. Compared with the locked row, and only what differs is written."""
    user, b = _admin(), request.get_json(silent=True) or {}
    reason = str(b.pop("cancel_reason", None) or "").strip()
    unknown = [k for k in b if k not in EDIT]
    if unknown:
        raise store.Stop(f"Can't be changed here: {', '.join(sorted(unknown))}")
    if not b:
        raise store.Stop("No valid fields to update")
    if any(isinstance(v, (list, dict)) for v in b.values()):
        raise store.Stop("A value must be text, a number or true / false")
    posted = {k: _ticked(v) if k in CANCELS else None if v == "" else v for k, v in b.items()}

    def write(cur):
        old = store.lock(cur, uid, (*EDIT, *history.AMA_COLS, "replicated", "cancel_reason", "visit_date_history"), user)
        ticks = {k: posted[k] for k in CANCELS if k in posted and posted[k] != bool(old[k])}
        if False in ticks.values():
            raise store.Stop({"error": history.UNCANCEL_LOCK_MSG, "uncancel_locked": True}, 409)
        if ticks:
            if history.ama_signed(old):
                raise store.Stop({"error": history.AMA_LOCK_MSG, "ama_locked": True}, 409)
            if not reason:
                raise store.Stop("Cancel reason is required")
        new = {k: v for k, v in posted.items() if k not in CANCELS and not _same(old[k], v)} | ticks
        if not new:
            return
        extra = {}
        if ticks:
            new["cancel_reason"] = extra["cancel_reason"] = f"{'Cancelled Post Token' if 'is_token_refunded' in ticks else 'Cancelled'} : {reason}"

        after = {**old, **new}
        text = lambda r, k: str(r[k] or "").strip()
        moved = (text(after, "field_exec").lower() != text(old, "field_exec").lower() or "schedule_date" in new
                 or text(after, "schedule_time") != text(old, "schedule_time"))
        if moved and not (after["is_dead"] or after["is_token_refunded"] or old["replicated"]):
            slots.check(cur, after["field_exec"], after["schedule_date"], after["schedule_time"], exclude_uid=uid)

        hist = {"visit_date_history": history.cancelled(old["visit_date_history"], old["schedule_date"])} if "is_dead" in ticks else {}
        store.save(cur, uid, {**new, **hist, "updated_at": writes.NOW})

        changes = {k: {"old": old[k], "new": v} for k, v in new.items()}
        for col, action in (("is_dead", "visit_cancelled"), ("is_token_refunded", "cancelled_post_token")):
            if col in ticks:
                store.note(cur, uid, action, "status", user, {**changes[col], **extra})
        for col, action in (("assigned_by", "assigned_by_changed"), ("field_exec", "assigned_to_changed")):
            if col in new:
                store.note(cur, uid, action, "assignment", user, {"old": old[col] or None, "new": new[col] or None, "source": "admin_edit"})
        store.note(cur, uid, "admin_edit", "admin", user, {"changes": changes})
    try:
        store.run(uid, write)
    except psycopg2.DataError as e:         # text in a number or date column
        raise store.Stop(str(e).split("\n")[0])
    return jsonify({"success": True, "property": _shown(uid, user)})


# What a copy starts without, so that it is back at Visit Completed: the forms sent after the visit, mail flags and threads, the manual status, the
# cancel, and the records of the source's own deal. cancel_reason: ours (Forms left the source's reason on the copy).
RESET = ("is_dead", "is_token_refunded", "cancel_reason",
         "token_submitted_at", "token_is_draft", "token_deal_submitted_at", "ama_submitted_at", "pending_request_submitted_at", "listing_submitted_at",
         "cp_bill_submitted_at", "final_submitted_at",
         "token_request_email_sent", "token_deal_email_sent", "pending_request_email_sent", "cp_bill_email_sent", "final_email_sent",
         "email_thread_id", "email_message_id", "txn_mgmt_thread_id", "txn_mgmt_message_id", "status_override", "status_override_at",
         "token_approval", "token_approval_by", "token_approval_at",      # Forms copied the approval: the copy's token looked approved unasked
         "signed_ama_url", "ama_date", "deal_transfer_date", "deal_neft_reference", "key_handover_date", "core_home_id",
         "cp_sourcing_bill_url", "cp_sourcing_invoice_no", "cp_sourcing_bill_at", "cp_selling_bill_url", "cp_selling_invoice_no", "cp_selling_bill_at",
         "cp_selling_ats_bill_url", "cp_selling_ats_invoice_no", "cp_selling_ats_bill_at",
         "cp_sourcing_registry_bill_url", "cp_sourcing_registry_invoice_no", "cp_sourcing_registry_bill_at")
FRESH = ("uid", "source", "lead_id", "created_at", "updated_at", "replicated", "replicated_from", "gcal_event_id", "gcal_creator_id")


@bp.post("/admin/property/<uid>/replicate")
@require_page("forms_admin")
def replicate(uid):
    """{source: CP | Direct, lead_id?}: the flat again under a new OH ID, live; the old row is marked replicated."""
    user, b = _admin(), request.get_json(silent=True) or {}
    source = b.get("source")
    if source not in ("CP", "Direct"):
        raise store.Stop("source must be CP or Direct")
    lead_id = str(b.get("lead_id") or "").strip() or None

    def write(cur):
        old = store.lock(cur, uid, ("replicated", "schedule_date", "schedule_time", "visit_submitted_at"), user)
        if old["replicated"]:
            raise store.Stop("Already replicated", 409)
        m = re.fullmatch(r"OH([A-Z]+)[A-Z]\d+", uid)
        if not m:
            raise store.Stop(f"Cannot parse OH ID prefix from {uid}")
        prefix = f"OH{m[1]}{source[0]}"
        if not old["visit_submitted_at"]:       # a visit already done holds no slot; one still to come may have lost it since the cancel
            slots.check(cur, old["field_exec"], old["schedule_date"], old["schedule_time"], exclude_uid=uid)
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"uid:{prefix}",))
        cur.execute("SELECT COALESCE(max(replace(uid, %s, '')::int), 1000) + 1 AS n FROM properties WHERE uid LIKE %s", (prefix, prefix + "%"))
        new = f"{prefix}{cur.fetchone()['n']}"
        # The columns come from the database (other apps add theirs), and the values never leave it.
        cur.execute("SELECT column_name AS c FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'properties'"
                    " AND is_generated = 'NEVER' AND is_identity = 'NO' ORDER BY ordinal_position")
        cols = sql.SQL(", ").join(sql.Identifier(r["c"]) for r in cur.fetchall() if r["c"] not in FRESH + RESET)
        cur.execute(sql.SQL("INSERT INTO properties ({0}, uid, source, lead_id, replicated, replicated_from) "
                            "SELECT {0}, %s, %s, %s, FALSE, uid FROM properties WHERE uid = %s").format(cols), (new, source, lead_id, uid))
        # cancelled_on belongs to the source's cancellation, not to the copy's visit
        cur.execute("UPDATE properties SET visit_date_history = visit_date_history - 'cancelled_on' WHERE uid = %s", (new,))
        store.save(cur, uid, {"replicated": True, "updated_at": writes.NOW})
        store.note(cur, new, "replicate", "admin", user, {"source_uid": uid, "source": source, "lead_id": lead_id})
        return new
    new = writes.run("props", write, change=lambda n: [("F", uid), ("F", n)])
    return jsonify({"success": True, "uid": new})
