"""One flat's live detail: its source records, visits, Form 3 terms and merged activity.

Bank, KYC and loan fields are deliberately never selected: they stay in the Forms app and
Transaction Management.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time

from ..db import get_conn, get_cp_conn, get_props_conn
from .units import IST, aware, rupees

MAX_EVENTS = 200
TERMS = ("guaranteed_sale_price", "deal_token_amount", "performance_guarantee", "total_deposit", "refundable_deposit",
         "initial_period", "grace_period", "registry_status", "occupancy_status", "brokerage_ama_signed", "brokerage_registry", "total_cp_amount")
STEPS = (("Form 3", "Token request", "token_submitted_at"), ("Form 4", "Deal terms", "token_deal_submitted_at"),
         ("Form 5", "AMA documents", "ama_submitted_at"), ("Form 6", "AMA signed", "pending_request_submitted_at"),
         ("Form 7", "Listing details", "listing_submitted_at"), ("Form 9", "Key handover", "final_submitted_at"))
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
    return {"at": at, "title": title, "text": text or None, "who": who or None, "source": source}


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


def _closure(uid):
    cols = ", ".join((*TERMS, *(s[2] for s in STEPS), "token_approval", "token_approval_by", "token_approval_at"))
    r = _query(get_props_conn, f"SELECT {cols} FROM properties WHERE uid = %s", (uid,))[0]
    if not r["token_submitted_at"]:
        return None
    return {"uid": uid, "steps": [{"form": f, "label": l, "at": r[c]} for f, l, c in STEPS],
            "terms": {**{k: r[k] for k in TERMS}, "guaranteed_sale_price": rupees(r["guaranteed_sale_price"])},
            "approval": {"decision": r["token_approval"], "by": r["token_approval_by"], "at": r["token_approval_at"]}}


def load(u: dict) -> dict:
    recs = u["records"]
    refs = {k: [r["ref"] for r in recs if r["kind"] == k] for k in "DCF"}
    main = refs["F"] and (u["id"] if u["id"] in refs["F"] else refs["F"][-1])
    with ThreadPoolExecutor(4) as pool:      # three databases: wait for the slowest, not the sum
        jobs = []
        if refs["D"]:
            jobs.append(pool.submit(_direct_events, refs["D"]))
        if refs["C"]:
            jobs.append(pool.submit(_cp_events, [r["sub_id"] for r in recs if r["kind"] == "C"]))
        if refs["F"]:
            jobs.append(pool.submit(_forms_events, refs["F"]))
        closure = pool.submit(_closure, main) if main else None
        events = [e for j in jobs for e in j.result()]
        closure = closure.result() if closure else None
    events.sort(key=lambda e: e["at"], reverse=True)
    keep = ("kind", "ref", "channel", "at", "ask", "stage", "detail", "owner", "cp_code", "cp_name", "cp_phone", "dup")
    return {
        # Each source with the visits booked from it; the current link first (units.linked_source).
        "sources": sorted(({**{k: r.get(k) for k in keep}, "visits": [f["ref"] for f in recs if f["kind"] == "F" and f["lead_id"] == r["ref"]]}
                           for r in recs if r["kind"] != "F"), key=lambda r: r["ref"] != (u["linked"] or {}).get("ref")),
        "visits": [{k: r.get(k) for k in ("ref", "visit_date", "visit_time", "field_exec", "owner", "stage", "detail")}
                   for r in reversed(recs) if r["kind"] == "F"],
        "closure": closure,
        "activity": events[:MAX_EVENTS],
    }
