"""The Leads page (services/leads.py): the list with its stage funnel, one lead's detail, a call's recording and transcript, and the
saves: qualification, stage, comments and logged calls (where each is written: services/leads.py "saving"). Each lead is read from the
flats api/units.py already holds, limited to what the signed-in person sees; saving needs Full on the page (require_page)."""
from __future__ import annotations

import json
import uuid
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, g, jsonify, request
from psycopg2.extras import Json

from .. import writes
from ..db import get_conn
from ..services import access, activity, leads as svc, matches, people, unit_detail
from .auth import require_page
from .units import _data, _mine, _row

bp = Blueprint("leads", __name__, url_prefix="/api/leads")

PAGE_SIZE = 100


def _all() -> list[dict]:
    return [svc.row(r, u) for r, u in svc.leads(_mine()["units"])]


def _find(ref: str):
    d = _data()
    u = _mine(d)["by_ref"].get(ref.upper())
    r = u and next((r for r in u["records"] if r["kind"] in "DC" and r["ref"].upper() == ref.upper()), None)
    return d, u, r


LIST = lambda v: [x for x in (v or "").split("|") if x]


def _day(v) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        raise ValueError("Dates must be YYYY-MM-DD") from None


def _lakhs(v) -> float | None:
    try:
        return float(v) * 1e5 if v not in (None, "") else None
    except ValueError:
        raise ValueError("Price range is in lakhs, e.g. 80") from None


def _filter(rows: list[dict], a) -> list[dict]:
    """Every filter but the stage (the funnel counts with each stage). a = request args."""
    today = datetime.now(svc.IST).date()
    if (city := a.get("city")) and city != "All":
        rows = [x for x in rows if x["city"] == city]
    for key, field in (("source", "source"), ("society", "society"), ("bhk", "bhk"), ("tier", "tier"), ("rm", "rm"), ("mm", "micro_market")):
        if (want := set(LIST(a.get(key)))):
            rows = [x for x in rows if str(x[field] or "—") in want]
    lo, hi = _lakhs(a.get("min")), _lakhs(a.get("max"))
    if lo is not None or hi is not None:
        rows = [x for x in rows if x["ask"] and (lo is None or x["ask"] >= lo) and (hi is None or x["ask"] <= hi)]
    if (created := a.get("created")):
        start, end = {"today": (today, today), "yesterday": (today - timedelta(1), today - timedelta(1)), "7d": (today - timedelta(6), today),
                      "30d": (today - timedelta(29), today), "month": (today.replace(day=1), today),
                      "custom": (_day(a.get("from")), _day(a.get("to")))}.get(created, (None, None))
        rows = [x for x in rows if x["created"] and (start is None or svc.ist_day(x["created"]) >= start) and (end is None or svc.ist_day(x["created"]) <= end)]
    if (fu := a.get("follow")):
        def bucket(x):
            d = x["follow_up"] and svc.ist_day(x["follow_up"])
            return "none" if not d else "overdue" if d < today else "today" if d == today else "upcoming"
        rows = [x for x in rows if bucket(x) == fu]
    if (q := (a.get("q") or "").strip().lower()):
        rows = [x for x in rows if svc.matches(x, q)]
    return rows


SORTS = {"created": lambda x: x["created"] or datetime.min.replace(tzinfo=timezone.utc), "ask": lambda x: x["ask"] or 0,
         "variation": lambda x: x["variation"] if x["variation"] is not None else -1e9, "society": lambda x: (x["society"] or "").lower(),
         "follow_up": lambda x: x["follow_up"] and str(x["follow_up"]) or "9999"}


@bp.get("")
@require_page("leads")
def listing():
    """Filters: city, q, stage, source|society|bhk|tier|rm|mm ('|'-separated), min/max (asking, lakhs), created (today, yesterday, 7d, 30d,
    month, custom + from/to), follow (overdue, today, upcoming, none); sort (created, ask, variation, society, follow_up) + dir; page.
    The funnel counts ignore the stage pick, so each box says how many a click would show."""
    every = _all()
    rows = _filter(every, request.args)
    counts = Counter(x["stage"] for x in rows)
    if (stage := request.args.get("stage")) and stage != "all":
        rows = [x for x in rows if x["stage"] in stage.split("|")]
    key = SORTS.get(request.args.get("sort"), SORTS["created"])
    rows.sort(key=key, reverse=request.args.get("dir", "desc") != "asc")
    page = max(1, request.args.get("page", 1, type=int))
    return jsonify({"items": rows[(page - 1) * PAGE_SIZE:page * PAGE_SIZE], "total": len(rows), "page": page,
                    "pages": max(1, -(-len(rows) // PAGE_SIZE)), "all": sum(counts.values()),
                    "stages": [{"key": k, "label": l, "count": counts[k]} for k, l in svc.STAGES]})


@bp.get("/options")
@require_page("leads")
def options():
    """The filter bar's choices, from the leads this person sees."""
    every = _all()
    pick = lambda f: sorted({str(x[f]) for x in every if x[f]}, key=str.lower)
    mm = {}
    for x in every:
        if x["micro_market"]:
            mm.setdefault(x["city"], set()).add(x["micro_market"])
    return jsonify({"cities": pick("city"), "sources": pick("source"), "societies": pick("society"), "tiers": pick("tier"), "rms": pick("rm"),
                    "bhks": sorted({x["bhk"] for x in every if x["bhk"]}, key=lambda b: float(b) if b.replace(".", "", 1).isdigit() else 99),
                    "micro_markets": {c: sorted(v) for c, v in mm.items()}})


def _calls(u: dict, r: dict, owner_phone) -> list[dict]:
    """The lead's calls, newest first. Meetings app (the RMs' own phones, with recording and transcript): calls to the seller's number,
    and for a CP lead the RMs' calls with that channel partner (party 'cp': about this flat or their others). Bonvoice: by OH ID."""
    refs = [x["ref"] for x in u["records"] if x["kind"] == "D"]
    sellers = sorted({x["phone"] for x in u["records"] if x["phone"] and owner_phone(x["phone"])})
    cps = [r["cp_phone"]] if r["kind"] == "C" and r.get("cp_phone") else []
    if not refs and not sellers and not cps:
        return []
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM (
                  SELECT 'meeting_app' AS source, m.id::text AS id, m.started_at AS at, m.call_type, m.call_type <> 'out' AS incoming,
                         (m.call_type IN ('in', 'out') AND m.duration_seconds > 0) AS ok, m.duration_seconds AS secs,
                         COALESCE(u.name, m.rm_email) AS who, m.recording_url, m.transcript IS NOT NULL OR m.transcript_turns IS NOT NULL AS has_transcript,
                         m.summary IS NOT NULL AS has_summary, CASE WHEN m.other_number10 = ANY(%s) THEN 'cp' ELSE 'seller' END AS party
                  FROM meeting_app_calls m LEFT JOIN users u ON u.id = m.rm_user_id
                  WHERE m.other_number10 = ANY(%s) OR m.other_number10 = ANY(%s) OR m.oh_id = ANY(%s)
                  UNION ALL
                  SELECT 'bonvoice', c.call_id, c.start_at, NULL, c.direction ILIKE 'in%%', c.status = 'ANSWERED',
                         extract(epoch FROM c.end_at - c.start_at)::int, COALESCE(u.name, c.placed_by), c.recording_url, FALSE, FALSE, 'seller'
                  FROM call_logs c LEFT JOIN users u ON u.email = lower(COALESCE(c.placed_by, c.raw->'callBackParams'->>'actor'))
                  WHERE c.oh_id = ANY(%s) AND c.leg = 'A' AND c.start_at IS NOT NULL) x
                ORDER BY at DESC LIMIT 200""", (cps, sellers, cps, refs, refs))
            return cur.fetchall()
    finally:
        conn.close()


@bp.get("/<ref>")
@require_page("leads")
def one(ref: str):
    d, u, r = _find(ref)
    if not r:
        return jsonify({"error": f"No lead found for {ref}"}), 404
    if "owner_phone" not in d:
        d["owner_phone"] = matches.seller_phones(d["units"])
    detail = unit_detail.load(u, d["raw"], d["owner_phone"])
    q = _qualification(r["ref"])
    events = sorted(detail["activity"] + _log_events(q["log"]), key=lambda e: e["at"], reverse=True)
    return jsonify({**svc.row(r, u), "phone": r.get("phone") or None, "cp_phone": r.get("cp_phone") or None, "flat": _row(u),
                    "sub_id": r.get("sub_id"),   # a CP lead's submission: the Schedule visit modal books through it
                    "calls": _calls(u, r, d["owner_phone"]), "activity": events, "society_info": detail["society_info"], "sources": detail["sources"],
                    "occupancy": detail["occupancy"], "seller_lives": detail["seller_lives"],
                    "qualification": {k: q[k] for k in ("answers", "saved_by", "saved_at")},
                    "can_save": request.method == "GET" and access.level(g.user["person"], "leads") == "full" and not g.get("view_by"),
                    "picks": list(svc.CP_PICK if r["kind"] == "C" else svc.DIRECT_PICK), "reject_reasons": svc.REJECT_REASONS,
                    "call_outcomes": {k: v[0] for k, v in svc.CALL_OUTCOMES.items()}})


@bp.get("/<ref>/calls/<call_id>")
@require_page("leads")
def call(ref: str, call_id: str):
    """One Meetings-app call of this lead: recording, transcript, AI summary. Only a call that belongs to a lead this person sees."""
    d, u, r = _find(ref)
    if not r:
        return jsonify({"error": f"No lead found for {ref}"}), 404
    if "owner_phone" not in d:
        d["owner_phone"] = matches.seller_phones(d["units"])
    if not any(c["source"] == "meeting_app" and c["id"] == call_id for c in _calls(u, r, d["owner_phone"])):
        return jsonify({"error": "That call is not on this lead"}), 404
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT m.id::text AS call_id, m.call_type, m.started_at, m.duration_seconds, m.contact_name, m.recording_url,
                       m.transcript, m.transcript_turns, m.summary, COALESCE(u.name, m.rm_email) AS rm_name
                FROM meeting_app_calls m LEFT JOIN users u ON u.id = m.rm_user_id WHERE m.id::text = %s""", (call_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    return jsonify(row) if row else (jsonify({"error": "call not found"}), 404)


# ── saving ─────────────────────────────────────────────────────────────

@bp.errorhandler(writes.Refused)
def _refused(e):
    return jsonify({"error": str(e)}), 400


@bp.errorhandler(ValueError)
def _bad(e):
    return jsonify({"error": str(e)}), 400


def _body() -> dict:
    b = request.get_json(silent=True)
    if not isinstance(b, dict):
        raise ValueError("Send a JSON object")
    return b


def _lead_or_404(ref: str):
    d, u, r = _find(ref)
    if not r:
        return None, (jsonify({"error": f"No lead found for {ref}"}), 404)
    return r, None


def _who() -> dict:
    p = g.user["person"]
    return {"id": p["direct"]["id"] if p.get("direct") else None, "role": (p.get("direct") or {}).get("role") or ("admin" if people.is_admin(p) else "supplycrm"),
            "email": p["email"], "name": p["name"], "cp_rm": p["cp"]["id"] if p.get("cp") and p["cp"]["kind"] == "rm" else None}


def _note(cur, r: dict, action: str, meta: dict, w: dict) -> None:
    """A Leads-page log row (qualification, logged call) in Direct's activity_log."""
    activity.log(cur, actor_user_id=w["id"], actor_email=w["email"], entity_type=svc.LOG_ENTITY, entity_id=r["ref"], action=action,
                 metadata={**meta, "actor_name": w["name"], "lead_kind": r["kind"], "source": "supplycrm_leads"})


def _follow(v) -> str | None:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ValueError("Follow-up must be a date") from None


def _direct_stage(cur, r: dict, stage: str, w: dict, reason: str | None = None, follow_up: str | None = None) -> str:
    """Move a Direct lead as Direct's PATCH /inventory/<oh_id> does (its rules for rejecting, its activity rows). Returns the new stage."""
    new = svc.DIRECT_PICK.get(stage)
    if not new:
        raise ValueError("That stage can't be set from the Leads page")
    cur.execute("SELECT stage, stage_reason, follow_up_at, consider_deleted FROM inventory WHERE oh_id = %s FOR UPDATE", (r["ref"],))
    old = cur.fetchone()
    if not old:
        raise writes.Refused("This lead is no longer in Direct")
    if old["consider_deleted"]:
        raise writes.Refused("This lead is archived in Direct: restore it there first")
    if old["stage"] not in svc.DIRECT_PICK.values() and old["stage"] != new:
        raise writes.Refused(f"This lead is at {old['stage'].replace('_', ' ')} in Direct: change it in its own flow")
    if new == "rejected" and (reason or old["stage_reason"]) not in svc.REJECT_REASONS:
        raise ValueError("Pick a reason to reject")
    if new in ("call_not_received", "follow_up") and not follow_up:
        follow_up = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()
    meta = {"actor_role": w["role"], "cross_assignment": False, "via": "supplycrm_leads"}
    sets, rows = {}, []
    if new != old["stage"]:
        sets["stage"] = new
    if new == "rejected" and reason and reason != old["stage_reason"]:
        sets["stage_reason"] = reason
    if follow_up and str(old["follow_up_at"] or "")[:10] != follow_up:
        sets["follow_up_at"] = follow_up
    for k, v in sets.items():
        rows.append({"actor_user_id": w["id"], "actor_email": w["email"], "entity_type": "inventory", "entity_id": r["ref"],
                     "action": "stage_change" if k == "stage" else "update", "field": k, "before_value": old[k], "after_value": v, "metadata": meta})
    if "stage" not in sets:        # re-picking the current stage is a deliberate re-touch in Direct: logged, nothing updated
        rows.append({"actor_user_id": w["id"], "actor_email": w["email"], "entity_type": "inventory", "entity_id": r["ref"], "action": "stage_change",
                     "field": "stage", "before_value": new, "after_value": new, "metadata": {**meta, "same_stage": True}})
    activity.log_many(cur, rows)
    if sets:
        cols = ", ".join(f"{k} = %s" for k in sets)
        cur.execute(f"UPDATE inventory SET {cols}, updated_at = NOW() WHERE oh_id = %s", (*sets.values(), r["ref"]))
    return new


def _cp_stage(r: dict, stage: str, w: dict, reason: str | None = None) -> None:
    """Move a CP submission (CP write DB) with its submission_events row, as the CP mirror does. The old status is in the key: a card
    someone moved meanwhile is refused, not overwritten."""
    new = svc.CP_PICK.get(stage)
    if not new:
        raise ValueError("CP leads can only be set to Lead, Qualified or Rejected here")
    old = r["raw_stage"]
    if old not in ("Submitted", "Unapproved", "Visit Requested", "Rejected"):
        raise writes.Refused(f"This CP lead is at {old}: change it in its own flow")
    if new == "Rejected" and not (reason or "").strip():
        raise ValueError("Pick a reason to reject")
    sets = {"status": new, **({"status_reason": svc.REJECT_REASONS.get(reason, reason)} if new == "Rejected" else {})}
    if new == old and "status_reason" not in sets:
        return
    try:
        writes.update("cp", "submissions", {"id": r["sub_id"], "status": old}, sets, guard=None,
                      logs=[writes.cp_event(r["sub_id"], "status_change", old, new, f"Changed on the Supply CRM Leads page by {w['name']}", None, w["cp_rm"])],
                      change=("C", r["ref"]))
    except LookupError:
        raise writes.Refused("Someone moved this CP lead meanwhile: reload and try again") from None


def _comment(r: dict, text: str, w: dict) -> None:
    """A comment where the lead's own app keeps them: Direct's note_thread (as its POST /notes), CP's 'comment' event."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Write a comment first")
    if r["kind"] == "D":
        note = {"id": str(uuid.uuid4()), "author_id": w["id"], "author_name": w["name"], "author_email": w["email"], "body": text,
                "created_at": datetime.now(timezone.utc).isoformat()}

        def run(cur):
            cur.execute("UPDATE inventory SET note_thread = COALESCE(note_thread, '[]'::jsonb) || %s::jsonb WHERE oh_id = %s RETURNING oh_id",
                        (json.dumps([note]), r["ref"]))
            if not cur.fetchone():
                raise writes.Refused("This lead is no longer in Direct")
            activity.log(cur, actor_user_id=w["id"], actor_email=w["email"], entity_type="inventory", entity_id=r["ref"], action="note_added",
                         field="note", after_value=text, metadata={"note_id": note["id"], "author_name": w["name"], "via": "supplycrm_leads"})
        writes.run("direct", run, change=("D", r["ref"]))
    else:
        def run(cur):
            cur.execute("INSERT INTO submission_events (submission_id, actor_cp_id, actor_rm_id, kind, text) VALUES (%s, NULL, %s, 'comment', %s)",
                        (r["sub_id"], w["cp_rm"], text if w["cp_rm"] else f"{w['name']}: {text}"))
        writes.run("cp", run, change=("C", r["ref"]))


@bp.put("/<ref>/qualification")
@require_page("leads")
def save_qualification(ref: str):
    """{answers: {ask, loc, urg, occ, loan, why}, mark: bool}. mark = also move the lead to Qualified, once all six are answered."""
    r, err = _lead_or_404(ref)
    if err:
        return err
    b, w = _body(), _who()
    answers = svc.clean_answers(b.get("answers") or {})
    mark = bool(b.get("mark"))
    if mark and svc.answered(answers) < len(svc.QUESTIONS):
        raise ValueError(f"Answer all {len(svc.QUESTIONS)} questions to mark the lead qualified ({svc.answered(answers)} done)")
    before = _qualification(r["ref"])["answers"]
    changed = {k: {"old": before.get(k), "new": v} for k, v in answers.items() if before.get(k) != v}
    moves = mark and svc.stage_of(r) in ("lead", "active", "cnr", "follow_up")
    if r["kind"] == "D":
        def run(cur):
            _note(cur, r, "qualification_saved", {"answers": answers, "changed": changed, "marked_qualified": moves}, w)
            if moves:
                _direct_stage(cur, r, "qualified", w)
        writes.run("direct", run, change=("D", r["ref"]) if moves else None)
    else:
        writes.run("direct", lambda cur: _note(cur, r, "qualification_saved", {"answers": answers, "changed": changed, "marked_qualified": moves}, w))
        if moves:
            _cp_stage(r, "qualified", w)
    return jsonify({"ok": True, "answers": answers, "moved": moves})


@bp.post("/<ref>/stage")
@require_page("leads")
def set_stage(ref: str):
    """{stage: lead|active|qualified|cnr|follow_up|rejected, reason?, follow_up?: YYYY-MM-DD}"""
    r, err = _lead_or_404(ref)
    if err:
        return err
    b, w = _body(), _who()
    stage, reason, follow = b.get("stage"), b.get("reason"), _follow(b.get("follow_up"))
    if stage == "qualified" and svc.answered(_qualification(r["ref"])["answers"]) < len(svc.QUESTIONS):
        raise ValueError("Answer all six qualification questions first (Qualification tab)")
    if r["kind"] == "D":
        writes.run("direct", lambda cur: _direct_stage(cur, r, stage, w, reason, follow), change=("D", r["ref"]))
    else:
        _cp_stage(r, stage, w, reason)
    return jsonify({"ok": True})


@bp.post("/<ref>/comments")
@require_page("leads")
def add_comment(ref: str):
    r, err = _lead_or_404(ref)
    if err:
        return err
    _comment(r, _body().get("text"), _who())
    return jsonify({"ok": True})


@bp.post("/<ref>/calls")
@require_page("leads")
def log_call(ref: str):
    """{outcome: active|follow_up|cnr|rejected|other, follow_up?, reason?, note?}: the call is logged; a Direct lead moves to the outcome's
    stage (a CP lead only when rejected); the note also becomes a comment."""
    r, err = _lead_or_404(ref)
    if err:
        return err
    b, w = _body(), _who()
    outcome = b.get("outcome")
    if outcome not in svc.CALL_OUTCOMES:
        raise ValueError("Pick what happened on the call")
    label, stage = svc.CALL_OUTCOMES[outcome]
    follow, reason, note = _follow(b.get("follow_up")), b.get("reason"), (b.get("note") or "").strip()
    if stage == "rejected" and not reason:
        raise ValueError("Pick a reason to reject")
    meta = {"outcome": outcome, "label": label, "follow_up": follow, "reason": reason, "note": note or None}
    if r["kind"] == "D":
        def run(cur):
            _note(cur, r, "call_logged", meta, w)
            if stage:
                _direct_stage(cur, r, stage, w, reason, follow)
            elif follow:
                cur.execute("UPDATE inventory SET follow_up_at = %s, updated_at = NOW() WHERE oh_id = %s", (follow, r["ref"]))
        writes.run("direct", run, change=("D", r["ref"]))
    else:
        writes.run("direct", lambda cur: _note(cur, r, "call_logged", meta, w))
        if stage == "rejected":
            _cp_stage(r, "rejected", w, reason)
    if note:
        _comment(r, note, w)
    return jsonify({"ok": True})


def _qualification(ref: str) -> dict:
    """The latest saved answers (all keys, None = not asked yet) and the Leads-page log rows of this lead, newest first."""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT a.action, a.metadata, a.created_at, COALESCE(a.metadata->>'actor_name', u.name, a.actor_email) AS who
                           FROM activity_log a LEFT JOIN users u ON u.id = a.actor_user_id
                           WHERE a.entity_type = %s AND a.entity_id = %s ORDER BY a.created_at DESC LIMIT 200""", (svc.LOG_ENTITY, ref))
            rows = cur.fetchall()
    finally:
        conn.close()
    latest = next((x for x in rows if x["action"] == "qualification_saved"), None)
    answers = {k: None for k in svc.QUESTIONS} | ((latest["metadata"] or {}).get("answers") or {} if latest else {})
    return {"answers": answers, "saved_by": latest and latest["who"], "saved_at": latest and latest["created_at"], "log": rows}


def _log_events(log: list[dict]) -> list[dict]:
    """Leads-page log rows as timeline events."""
    out = []
    for x in log:
        m = x["metadata"] or {}
        if x["action"] == "qualification_saved":
            ch = m.get("changed") or {}
            text = ", ".join(f"{k}: {v['new'] if v['new'] is not None else '—'}" for k, v in ch.items()) or "no changes"
            out.append({"at": x["created_at"], "kind": "stage", "title": "Qualification saved" + (" · marked qualified" if m.get("marked_qualified") else ""),
                        "text": text, "who": x["who"], "source": "Leads"})
        elif x["action"] == "call_logged":
            text = " · ".join(s for s in (m.get("label"), m.get("follow_up") and f"follow-up {m['follow_up']}", m.get("reason") and svc.REJECT_REASONS.get(m["reason"], m["reason"])) if s)
            out.append({"at": x["created_at"], "kind": "logged_call", "title": "Call logged", "text": text, "who": x["who"], "source": "Leads"})
    return out
