"""One flat's live detail: its source records, visits and the field visit report, Form 3 terms, what we know about the
society, and merged activity with calls.

Bank, KYC and loan fields are deliberately never selected: they stay in the Forms app and
Transaction Management.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time

from ..db import get_conn, get_cp_conn, get_props_conn
from .units import IST, aware, bhk, bucket, clean, norm, rupees

MAX_EVENTS = 200
TERMS = ("guaranteed_sale_price", "deal_token_amount", "performance_guarantee", "total_deposit", "refundable_deposit",
         "initial_period", "grace_period", "registry_status", "occupancy_status", "brokerage_ama_signed", "brokerage_registry", "total_cp_amount")
STEPS = (("Form 3", "Token request", "token_submitted_at"), ("Form 4", "Deal terms", "token_deal_submitted_at"),
         ("Form 5", "AMA documents", "ama_submitted_at"), ("Form 6", "AMA signed", "pending_request_submitted_at"),
         ("Form 7", "Listing details", "listing_submitted_at"), ("Form 9", "Key handover", "final_submitted_at"))
REPORT = ("bathrooms", "balconies", "balcony_details", "extra_area", "gas_pipeline", "parking", "furnishing", "furnishing_details", "total_lifts",
          "total_floors_tower", "total_flats_floor", "exit_facing", "carpet_area", "visit_remarks", "video_link")
PHOTOS = (("Exit Compass", "exit_compass_image"), ("Parking", "parking_image"), ("Lift Panel", "lift_panel_image"))   # the Tracker's captions
DIRECT_ACTIONS = ("create", "stage_change", "bulk_stage_change", "visit_scheduled", "visit_cancelled", "visit_rescheduled",
                  "auto_assign", "assigned_rms", "relisted", "recreated")


def _query(get, sql, params):
    conn = get()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()
    finally:
        conn.close()


def _words(s) -> str:
    return str(s or "").replace("_via_external", "").replace("_", " ").strip().capitalize().replace("Ama ", "AMA ").replace("Cp ", "CP ")


def _event(at, title, text=None, who=None, source=None):
    return {"at": at, "kind": "note" if title == "Note" else "stage", "title": title, "text": text or None, "who": who or None, "source": source}


def _direct_events(refs):
    rows = _query(get_conn, """
        SELECT a.created_at, a.action, a.before_value, a.after_value, a.metadata, COALESCE(u.name, a.actor_email) AS who
        FROM activity_log a LEFT JOIN users u ON u.id = a.actor_user_id
        WHERE a.entity_type = 'inventory' AND a.entity_id = ANY(%s) AND (a.action = ANY(%s) OR a.field = 'assigned_rm_ids')
        ORDER BY a.created_at DESC LIMIT %s""", (refs, list(DIRECT_ACTIONS), MAX_EVENTS))
    out = []
    for r in rows:
        meta = r["metadata"] if isinstance(r["metadata"], dict) else {}
        if r["action"].endswith("stage_change"):
            title, text = f"Stage: {_words(r['before_value'])} → {_words(r['after_value'])}", None
        elif r["action"].startswith("visit_"):
            title, text = _words(r["action"]), " ".join(str(meta[k]) for k in ("schedule_date", "schedule_time", "reason") if meta.get(k))
        elif r["action"] == "create":
            title, text = "Lead created", None
        elif r["after_value"] and r["action"] not in ("relisted", "recreated"):
            title, text = "Assigned to " + r["after_value"].strip("[]"), None
        else:
            title, text = _words(r["action"]), None
        out.append(_event(r["created_at"], title, text, r["who"], "Direct"))
    for r in _query(get_conn, "SELECT note_thread FROM inventory WHERE oh_id = ANY(%s)", (refs,)):
        out += [_event(datetime.fromisoformat(n["created_at"]), "Note", n.get("body"), n.get("author_name"), "Direct")
                for n in r["note_thread"] or [] if n.get("created_at")]
    return out


def _call_events(refs, phones):
    """Direct's own rule for a lead's calls (its bonvoice.py lead_calls): Bonvoice by lead ID, the RMs' phones by the seller's
    number. `phones` = real sellers' only (matches.seller_phones): a CP's number would bring in every call about their other flats."""
    rows = _query(get_conn, """
        SELECT * FROM (
          SELECT c.start_at AS at, c.direction ILIKE 'in%%' AS incoming, c.status = 'ANSWERED' AS ok, extract(epoch FROM c.end_at - c.start_at)::int AS secs, COALESCE(u.name, c.placed_by) AS who
          FROM call_logs c LEFT JOIN users u ON u.email = lower(COALESCE(c.placed_by, c.raw->'callBackParams'->>'actor')) WHERE c.oh_id = ANY(%s) AND c.leg = 'A' AND c.start_at IS NOT NULL
          UNION ALL
          SELECT m.started_at, m.call_type <> 'out', m.call_type IN ('in', 'out') AND m.duration_seconds > 0, m.duration_seconds, COALESCE(u.name, m.rm_email)
          FROM meeting_app_calls m LEFT JOIN users u ON u.id = m.rm_user_id WHERE m.other_number10 = ANY(%s)) x
        ORDER BY at DESC LIMIT %s""", (refs, phones, MAX_EVENTS))
    return [{**_event(r["at"], "Incoming call" if r["incoming"] else "Call", f"Connected, {r['secs'] // 60}:{r['secs'] % 60:02d}" if r["ok"] and r["secs"] else "Connected" if r["ok"] else "Not connected",
                      r["who"], "Direct"), "kind": "call", "ok": r["ok"]} for r in rows]


def _cp_events(sub_ids):
    rows = _query(get_cp_conn, """
        SELECT e.created_at, e.kind, e.from_status, e.to_status, e.text, COALESCE(r.name, c.name) AS who
        FROM submission_events e LEFT JOIN rms r ON r.id = e.actor_rm_id LEFT JOIN channel_partners c ON c.id = e.actor_cp_id
        WHERE e.submission_id = ANY(%s) ORDER BY e.created_at DESC LIMIT %s""", (sub_ids, MAX_EVENTS))
    out = []
    for r in rows:
        if r["kind"] == "comment":
            title = "Note"
        elif r["from_status"] and r["to_status"]:
            title = f"Stage: {r['from_status']} → {r['to_status']}"
        elif r["to_status"]:
            title = f"CP submission: {r['to_status']}"
        else:
            title = "CP submission update" if r["kind"] == "system" else _words(r["kind"])
        out.append(_event(r["created_at"], title, r["text"], r["who"], "CP"))
    return out


def _forms_events(uids):
    out = []
    for r in _query(get_props_conn, """
            SELECT created_at, action, category, actor_name, details FROM activity_logs
            WHERE uid = ANY(%s) AND category IN ('form', 'status', 'schedule', 'assignment', 'token_approval')
            ORDER BY created_at DESC LIMIT %s""", (uids, MAX_EVENTS)):
        d = r["details"] if isinstance(r["details"], dict) else {}
        if r["action"] == "status_changed":
            title, text = f"Status: {d.get('old') or '—'} → {d.get('new') or '—'}", None
        elif r["category"] == "schedule" and d.get("new_date"):
            title, text = _words(r["action"]), f"{str(d['new_date'])[:10]} {d.get('new_time') or ''}".strip()
        elif r["category"] == "assignment":
            title, text = _words(r["action"]), f"{d.get('old') or '—'} → {d.get('new') or '—'}"
        else:
            title, text = _words(r["action"]), d.get("cancel_reason") or d.get("remark")
        # activity_logs.created_at is IST wall-clock with no zone, unlike every other table here.
        out.append(_event(r["created_at"].replace(tzinfo=IST), title, text, r["actor_name"], "Forms"))
    for r in _query(get_props_conn, """
            SELECT COALESCE(note_date, created_at::date) AS day, note_date, created_at, note, author_name FROM property_notes
            WHERE uid = ANY(%s) AND deleted_at IS NULL ORDER BY created_at DESC LIMIT %s""", (uids, MAX_EVENTS)):
        # Imported notes carry only a date; created_at is the day they were imported.
        at = aware(r["created_at"])
        if r["note_date"] and r["note_date"] != at.astimezone(IST).date():
            at = datetime.combine(r["note_date"], time(), IST)
        out.append(_event(at, "Note", r["note"], r["author_name"], "Closure Tracker"))
    return out


def _form(uid):
    """The flat's Forms record: what the field exec filled in (once the visit is done) and the closure (once a token is asked for).
    None for a LEGACY-* row (the old sheet's flats aren't in properties)."""
    cols = ", ".join((*TERMS, *(s[2] for s in STEPS), *REPORT, *(c for _, c in PHOTOS), "token_approval", "token_approval_by", "token_approval_at",
                      "seller_location", "seller_residential_status", "visit_submitted_at"))
    rows = _query(get_props_conn, f"SELECT {cols} FROM properties WHERE uid = %s", (uid,))
    return rows[0] if rows else None


def _closure(uid, r):
    if not r or not r["token_submitted_at"]:
        return None
    return {"uid": uid, "steps": [{"form": f, "label": l, "at": r[c]} for f, l, c in STEPS],
            "terms": {**{k: r[k] for k in TERMS}, "guaranteed_sale_price": rupees(r["guaranteed_sale_price"])},
            "approval": {"decision": r["token_approval"], "by": r["token_approval_by"], "at": r["token_approval_at"]}}


def _report(uid, r):
    if not r or not r["visit_submitted_at"]:
        return None
    web = lambda v: str(v or "").startswith(("https://", "http://"))
    sides = [b for b in r["balcony_details"] or [] if isinstance(b, dict)]
    # the Tracker's balcony caption (attached to · facing · view), view photo first; " · Compass" tells its second photo apart
    cap = lambda b: " · ".join(str(b[k]) for k in ("attached_to", "facing", "view") if b.get(k)) or "Balcony"
    photos = [(label, r[c]) for label, c in PHOTOS] + [(cap(b) + tail, b.get(k)) for b in sides for tail, k in (("", "view_image"), (" · Compass", "compass_image"))]
    return {"uid": uid, "at": r["visit_submitted_at"], **{k: r[k] for k in REPORT}, "video_link": r["video_link"] if web(r["video_link"]) else None,
            "balcony_details": [{k: b.get(k) for k in ("attached_to", "facing", "view")} for b in sides], "photos": [{"label": l, "url": v} for l, v in photos if web(v)]}


def _homes(city, name):
    """Our own homes in the society: Demand's list, dead ones left out."""
    rows = _query(get_props_conn, """
        SELECT p.city, p.uid, p.tower_no, p.unit_no, p.configuration, p.area_sqft AS area, p.floor, p.exit_facing, d.listing_price, d.availability_status AS status, p.listing_submitted_at AS listed_at
        FROM demand_details d JOIN properties p USING (uid) WHERE regexp_replace(lower(p.society_name), '[^a-z0-9]', '', 'g') = %s AND d.availability_status <> 'Dead'
        ORDER BY p.listing_submitted_at DESC NULLS LAST, p.uid""", (norm(name),))
    return [{"uid": h["uid"], "tower": clean(h["tower_no"]), "unit": clean(h["unit_no"]), "bhk": bhk(h["configuration"]), "area": h["area"], "floor": clean(h["floor"]), "facing": h["exit_facing"],
             "price": rupees(h["listing_price"]), "status": h["status"], "listed_at": h["listed_at"]} for h in rows if bucket(h["city"]) == city]


def _society(city, name, raw):
    """The society's facts and its price list by size, from what units.fetch already holds."""
    here, soc = (city, norm(name)), raw["societies"].get((city, norm(name)), {})
    sizes = [{"bhk": k[2], "area": a, "price": price, "acq_price": acq} for k, rows in raw["prices"].items() if k[:2] == here for a, acq, price in rows]
    return {"locality": soc.get("locality"), "possession_year": soc.get("possession_year"), "sizes": sorted(sizes, key=lambda s: (s["area"], s["bhk"]))}


def load(u: dict, raw: dict, owner_phone) -> dict:
    recs = u["records"]
    refs = {k: [r["ref"] for r in recs if r["kind"] == k] for k in "DCF"}
    main = refs["F"] and (u["id"] if u["id"] in refs["F"] else refs["F"][-1])
    phones = sorted({r["phone"] for r in recs if r["phone"] and owner_phone(r["phone"])})
    with ThreadPoolExecutor(6) as pool:      # three databases: wait for the slowest, not the sum
        jobs = [pool.submit(_call_events, refs["D"], phones)] if refs["D"] or phones else []
        if refs["D"]:
            jobs.append(pool.submit(_direct_events, refs["D"]))
        if refs["C"]:
            jobs.append(pool.submit(_cp_events, [r["sub_id"] for r in recs if r["kind"] == "C"]))
        if refs["F"]:
            jobs.append(pool.submit(_forms_events, refs["F"]))
        form = pool.submit(_form, main) if main else None
        homes = pool.submit(_homes, u["city"], u["society"])
        events = [e for j in jobs for e in j.result()]
        form, homes = form.result() if form else None, homes.result()
    events.sort(key=lambda e: e["at"], reverse=True)
    keep = ("kind", "ref", "channel", "at", "ask", "stage", "detail", "owner", "cp_code", "cp_name", "cp_phone", "dup")
    return {
        # Each source with the visits booked from it; the current link first (units.linked_source).
        "sources": sorted(({**{k: r.get(k) for k in keep}, "visits": [f["ref"] for f in recs if f["kind"] == "F" and f["lead_id"] == r["ref"]]}
                           for r in recs if r["kind"] != "F"), key=lambda r: r["ref"] != (u["linked"] or {}).get("ref")),
        "visits": [{k: r.get(k) for k in ("ref", "visit_date", "visit_time", "field_exec", "owner", "stage", "detail", "status")}
                   for r in reversed(recs) if r["kind"] == "F"],
        "closure": _closure(main, form), "report": _report(main, form),
        "seller_lives": " · ".join(x for x in (form["seller_location"], form["seller_residential_status"]) if x) if form else None,
        "occupancy": form and form["occupancy_status"] or next((r["occupancy"] for r in reversed(recs) if r.get("occupancy")), None),
        "registry": form and form["registry_status"], "cp_contact": bool(u["phone"]) and not owner_phone(u["phone"]),
        "society_info": {**_society(u["city"], u["society"], raw), "homes": homes},
        "activity": events[:MAX_EVENTS],
    }
