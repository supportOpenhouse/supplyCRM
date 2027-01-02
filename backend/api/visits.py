"""Visits screen (the Supply OS prototype's board, list and calendar): /board, one visit's drawer, the POC's review, the notes for the FE;
and the older /summary, list and /calendar.

Booking and cancelling are not written here: the page calls Direct's and CP's own endpoints (/api/direct/visits/*,
/api/cp/admin/submissions/<id>/schedule-visit | cancel-visit), which write the Forms row, move the lead and message the FE exactly as
the portals do. Here: the POC's approve / send back and the notes for the FE, as rows in Direct's activity_log (services/visits.py)."""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from flask import Blueprint, g, jsonify, request

from .. import writes
from ..db import get_conn, get_props_conn
from ..services import access, activity, leads as leads_svc, matches, unit_detail, visits as svc
from .auth import require_page
from .leads import _who
from .units import PAGE_SIZE, _data, _mine, _row, _today

bp = Blueprint("visits", __name__, url_prefix="/api/visits")


def _arg(k: str) -> str:
    return (request.args.get(k) or "").strip()


def _date(k: str) -> date | None:
    """The date in query param `k`, or None when it is absent. Raises ValueError when malformed."""
    try:
        return date.fromisoformat(_arg(k)) if _arg(k) else None
    except ValueError:
        raise ValueError("Dates must be YYYY-MM-DD") from None


@bp.errorhandler(ValueError)
def _bad(e):
    return jsonify({"error": str(e)}), 400


@bp.errorhandler(writes.Refused)
def _refused(e):
    return jsonify({"error": str(e)}), 400


def _visits(today: date) -> list[dict]:
    """Every visit matching the toolbar both views share: city and search."""
    terms, city = _arg("q").lower().split(), _arg("city")
    return [v for v in svc.from_units(_mine()["units"], today)
            if (not city or v["city"] == city) and all(t in v["hay"] or t in v["exec"].lower() for t in terms)]


@bp.get("/summary")
@require_page("visits")
def summary():
    """week = any day in the week (default: this week). by = 'booked' counts by booking day."""
    today = _today()
    visits = _visits(today)
    by = "booked_on" if _arg("by") == "booked" else "date"
    return jsonify({"today": today, "completion": svc.completion(visits, today),
                    "grid": svc.week_grid([v for v in visits if v["status"] != "cancelled"], svc.monday(_date("week") or today), by)})


@bp.get("/options")
@require_page("visits")
def options():
    visits = svc.from_units(_mine()["units"], _today())
    uniq = lambda f: sorted({v[f] for v in visits if v[f]}, key=str.lower)
    return jsonify({"execs": uniq("exec"), "owners": uniq("owner"), "micro_markets": uniq("micro_market"), "sources": uniq("channel")})


def _picked(visits: list[dict]) -> list[dict]:
    """exec, owner, mm and source take several values separated by '|'."""
    many = {f: {x for x in _arg(k).split("|") if x} for k, f in (("exec", "exec"), ("owner", "owner"), ("mm", "micro_market"), ("source", "channel"))}
    return [v for v in visits if all(not want or v[f] in want for f, want in many.items())]


@bp.get("/calendar")
@require_page("visits")
def calendar():
    """Every visit of one month (any day in it; default today's), cancelled ones too, by time."""
    today = _today()
    start, end = svc.date_range("month", _date("month") or today)
    rows = sorted((v for v in _picked(_visits(today)) if start <= v["date"] <= end), key=_SORTS["when"])
    return jsonify({"today": today, "month": start, "items": [
        {k: v[k] for k in ("id", "date", "time", "exec", "owner", "status", "society", "tower", "unit", "partial", "city")} for v in rows]})


_SORTS = {
    "when": lambda v: (v["date"], v["time"] or ""), "flat": lambda v: (v["society"] or "").lower(), "exec": lambda v: v["exec"].lower(),
    "owner": lambda v: v["owner"].lower(), "booked": lambda v: v["booked_on"], "moved": lambda v: v["moved"],
}


@bp.get("")
@require_page("visits")
def list_visits():
    """range: see svc.date_range (default this week), applied to the visit day, or the booking day when on = 'booked'.
    status takes several values separated by '|', as the picks do."""
    today = _today()
    start, end = svc.date_range(_arg("range") or "week", today, _date("from"), _date("to"))
    by = "booked_on" if _arg("on") == "booked" else "date"
    scope = [v for v in _picked(_visits(today))
             if (not start or v[by] >= start) and (not end or v[by] <= end) and (not _arg("moved") or v["moved"])]
    boxes = Counter(v["status"] for v in scope)
    picked = {s for s in _arg("status").split("|") if s in svc.STATUSES}
    # Like Units: with nothing picked, cancelled visits stay out of the list.
    rows = [v for v in scope if (v["status"] in picked if picked else v["status"] != "cancelled")]
    key, _, direction = (_arg("sort") or "when:asc").partition(":")
    rows.sort(key=_SORTS["when"])
    rows.sort(key=_SORTS.get(key, _SORTS["when"]), reverse=direction == "desc")
    page = max(1, request.args.get("page", 1, type=int))
    return jsonify({
        "start": start, "end": end,
        "boxes": [{"status": s, "count": boxes[s]} for s in svc.STATUSES], "active": sum(boxes[s] for s in svc.STATUSES if s != "cancelled"),
        "items": [{k: x for k, x in v.items() if k not in ("hay", "done_at", "token_at")} for v in rows[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]],
        "total": len(rows), "page": page, "pages": max(1, -(-len(rows) // PAGE_SIZE)), "page_size": PAGE_SIZE,
    })


# ── the board (Supply OS prototype) ──────────────────────────────────

RECENT_DAYS = 30        # the board's default range: visits from 30 days ago onwards


def _reviews(uids) -> dict:
    """uid -> the POC's latest decision {action, at, who, checks, notes}."""
    if not uids:
        return {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT DISTINCT ON (a.entity_id) a.entity_id, a.action, a.created_at, a.metadata,
                                  COALESCE(a.metadata->>'actor_name', u.name, a.actor_email) AS who
                           FROM activity_log a LEFT JOIN users u ON u.id = a.actor_user_id
                           WHERE a.entity_type = %s AND a.entity_id = ANY(%s) AND a.action IN ('visit_approved', 'visit_sent_back')
                           ORDER BY a.entity_id, a.created_at DESC""", (svc.REVIEW_ENTITY, list(uids)))
            rows = cur.fetchall()
    finally:
        conn.close()
    return {r["entity_id"]: {"action": r["action"], "at": r["created_at"], "who": r["who"], "checks": (r["metadata"] or {}).get("checks") or {},
                             "notes": (r["metadata"] or {}).get("notes") or {}} for r in rows}


def _fe_notes(leads) -> dict:
    """lead ref -> every note for the FE saved on it, newest first: [{at, access, info, who}]."""
    if not leads:
        return {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT a.entity_id, a.created_at, a.metadata, COALESCE(a.metadata->>'actor_name', a.actor_email) AS who
                           FROM activity_log a WHERE a.entity_type = %s AND a.entity_id = ANY(%s) AND a.action = 'visit_note'
                           ORDER BY a.created_at DESC""", (svc.REVIEW_ENTITY, list(leads)))
            rows = cur.fetchall()
    finally:
        conn.close()
    out: dict = {}
    for r in rows:
        m = r["metadata"] or {}
        out.setdefault(r["entity_id"], []).append({"at": r["created_at"], "access": m.get("access"), "info": m.get("info"), "who": r["who"]})
    return out


def _note_for(v: dict, notes: dict):
    """The note saved with this booking: the newest on its lead since 15 minutes before it was booked."""
    since = v["booked_at"] - timedelta(minutes=15) if v.get("booked_at") else None
    return next((n for n in notes.get(v["lead_id"]) or [] if not since or n["at"] >= since), None)


CARD = ("id", "unit_id", "society", "tower", "unit", "partial", "city", "micro_market", "date", "time", "exec", "owner", "channel", "status",
        "detail", "stage", "moved", "lead_id", "tier", "bhk", "area", "ask", "oh_price", "submitted_at")


def _card(v: dict, rv, notes) -> dict:
    n = _note_for(v, notes)
    return {**{k: v[k] for k in CARD}, "column": svc.column(v, rv), "note": n and n["info"], "access": n and n["access"],
            "review": rv and {k: rv[k] for k in ("action", "at", "who")}}


def _to_schedule() -> list[dict]:
    """Qualified leads (Direct 'qualified', CP 'Visit Requested') of the toolbar's city and search: the board's 'not yet scheduled'."""
    terms, city = _arg("q").lower().split(), _arg("city")
    out = []
    for r, u in leads_svc.leads(_mine()["units"]):
        if leads_svc.stage_of(r) != "qualified" or city and u["city"] != city:
            continue
        x = leads_svc.row(r, u)
        if all(t in u["hay"] or t in x["rm"].lower() for t in terms):
            out.append({**{k: x[k] for k in ("ref", "kind", "source", "cp_name", "society", "tower", "unit", "city", "bhk", "area", "ask", "oh_price",
                                             "tier", "rm", "seller", "created")}, "sub_id": r.get("sub_id")})
    return sorted(out, key=lambda x: x["created"] or x["ref"], reverse=True)


@bp.get("/board")
@require_page("visits")
def board():
    """Every visit in range (cancelled too, column None), each with its board column; and the qualified leads still to book.
    range: 'recent' (default: from RECENT_DAYS ago, no end) or a name of svc.date_range, applied to the visit day."""
    today = _today()
    name = _arg("range") or "recent"
    start, end = (today - timedelta(days=RECENT_DAYS), None) if name == "recent" else svc.date_range(name, today, _date("from"), _date("to"))
    rows = [v for v in _picked(_visits(today)) if (not start or v["date"] >= start) and (not end or v["date"] <= end)]
    reviews, notes = _reviews({v["id"] for v in rows}), _fe_notes({v["lead_id"] for v in rows if v["lead_id"]})
    items = sorted((_card(v, reviews.get(v["id"]), notes) for v in rows), key=_SORTS["when"])
    return jsonify({"today": today, "start": start, "end": end, "items": items, "to_schedule": _to_schedule(),
                    "can_save": access.level(g.user["person"], "visits") == "full" and not g.get("view_by")})


def _forms_users() -> list[dict]:
    conn = get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT id, trim(name) AS name, phone, lower(email) AS email, can_visit FROM users
                           WHERE is_active AND COALESCE(trim(name), '') <> '' ORDER BY 2""")
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


@bp.get("/people")
@require_page("visits")
def people():
    """For the Schedule visit modal: field execs (Forms users who can visit; `cities` = where their visits were, busiest first) and who may be
    'assigned by' (active Forms users with an email: Direct books under that name)."""
    users = _forms_users()
    where: dict = {}
    for v in svc.from_units(_mine()["units"], _today()):
        where.setdefault(v["exec"].lower(), Counter())[v["city"]] += 1
    execs = [{"id": u["id"], "name": u["name"], "phone": u["phone"], "cities": [c for c, _ in where.get(u["name"].lower(), Counter()).most_common()]}
             for u in users if u["can_visit"]]
    return jsonify({"execs": execs, "assignees": [{"name": u["name"], "email": u["email"]} for u in users if u["email"]]})


@bp.get("/slots")
@require_page("visits")
def slots():
    """A field exec's live visits on one day (the Forms slot rule: a visit holds 30 minutes), to grey out the modal's taken hours."""
    who, day = _arg("exec"), _date("date")
    if not who or not day:
        raise ValueError("exec and date are required")
    conn = get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT schedule_time AS time, society_name AS society, tower_no AS tower, unit_no AS unit FROM properties
                           WHERE LOWER(TRIM(field_exec)) = LOWER(TRIM(%s)) AND schedule_date = %s
                             AND is_dead IS NOT TRUE AND is_token_refunded IS NOT TRUE AND replicated IS NOT TRUE""", (who, day))
            rows = [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()
    return jsonify({"busy": [{**r, "time": str(r["time"] or "")[:5]} for r in rows if r["time"]]})


def _visit(uid: str):
    """(data, flat, the visit's record, its board row) of a visit this person sees, or Nones."""
    d = _data()
    u = _mine(d)["by_ref"].get(uid.upper())
    r = u and next((x for x in u["records"] if x["kind"] == "F" and x["ref"].upper() == uid.upper()), None)
    v = r and next((x for x in svc.from_units([u], _today()) if x["id"] == r["ref"]), None)
    return d, u, r, v


@bp.get("/<uid>")
@require_page("visits")
def one(uid: str):
    """The drawer: the visit, its flat, the journey step, the FE's visit report, the POC's decisions, the note for the FE and the flat's activity."""
    d, u, r, v = _visit(uid)
    if not v:
        return jsonify({"error": f"No visit found for {uid}"}), 404
    if "owner_phone" not in d:
        d["owner_phone"] = matches.seller_phones(d["units"])
    detail = unit_detail.load(u, d["raw"], d["owner_phone"])
    form = unit_detail._form(r["ref"])
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT a.action, a.created_at AS at, a.metadata, COALESCE(a.metadata->>'actor_name', u.name, a.actor_email) AS who
                           FROM activity_log a LEFT JOIN users u ON u.id = a.actor_user_id
                           WHERE a.entity_type = %s AND a.entity_id = %s AND a.action IN ('visit_approved', 'visit_sent_back')
                           ORDER BY a.created_at DESC""", (svc.REVIEW_ENTITY, r["ref"]))
            history = [{"action": x["action"], "at": x["at"], "who": x["who"], "checks": (x["metadata"] or {}).get("checks") or {},
                        "notes": (x["metadata"] or {}).get("notes") or {}} for x in cur.fetchall()]
    finally:
        conn.close()
    notes = _fe_notes({v["lead_id"]} if v["lead_id"] else set())
    lead = next((x for x in u["records"] if x["kind"] in "DC" and x["ref"] == r["lead_id"]), None)
    step = svc.step_of(u["stage"])
    return jsonify({
        **_card(v, history[0] if history else None, notes), "flat": _row(u), "seller": r.get("seller") or u.get("seller"),
        "phone": r.get("phone") or None, "rm": u["owner"], "locality": (form or {}).get("locality"),
        "lead": lead and {"ref": lead["ref"], "kind": lead["kind"], "sub_id": lead.get("sub_id"), "raw_stage": lead.get("raw_stage")},
        "steps": [s for s, _ in svc.STEPS], "step": step, "closed": step < 0, "stage_label": u["stage"], "stage_detail": u["detail"],
        "report": unit_detail._report(r["ref"], form), "occupancy": detail["occupancy"], "history": history,
        "activity": detail["activity"], "sources": detail["sources"], "checks": list(svc.CHECKS),
        "can_save": access.level(g.user["person"], "visits") == "full" and not g.get("view_by"),
    })


def _body() -> dict:
    b = request.get_json(silent=True)
    if not isinstance(b, dict):
        raise ValueError("Send a JSON object")
    return b


@bp.post("/<uid>/review")
@require_page("visits")
def review(uid: str):
    """The POC's verification of the FE's visit form: {decision: approve | send_back, checks: {part: ok | issue}, notes: {part: text}}.
    Approve needs every part verified; send back needs at least one issue, each with what to fix."""
    _, u, r, v = _visit(uid)
    if not v:
        return jsonify({"error": f"No visit found for {uid}"}), 404
    b = _body()
    decision = b.get("decision")
    checks = {k: x for k, x in (b.get("checks") or {}).items() if k in svc.CHECKS and x in ("ok", "issue")}
    notes = {k: str(x).strip()[:1000] for k, x in (b.get("notes") or {}).items() if k in svc.CHECKS and str(x or "").strip()}
    if v["status"] != "done" or not v["submitted_at"]:
        raise ValueError("The FE hasn't submitted the visit form yet")
    if decision == "approve":
        if any(checks.get(k) != "ok" for k in svc.CHECKS):
            raise ValueError("Verify every part before approving")
        action = "visit_approved"
    elif decision == "send_back":
        issues = [k for k in svc.CHECKS if checks.get(k) == "issue"]
        if not issues:
            raise ValueError("Flag at least one part to send back")
        if any(k not in notes for k in issues):
            raise ValueError("Say what's wrong for each flagged part, so the FE knows what to fix")
        action = "visit_sent_back"
    else:
        raise ValueError("decision must be approve or send_back")
    w = _who()
    writes.run("direct", lambda cur: activity.log(
        cur, actor_user_id=w["id"], actor_email=w["email"], entity_type=svc.REVIEW_ENTITY, entity_id=r["ref"], action=action,
        metadata={"checks": checks, "notes": {k: notes[k] for k in notes if checks.get(k) == "issue"}, "actor_name": w["name"], "field_exec": v["exec"],
                  "submitted_at": v["submitted_at"].isoformat(), "lead_id": v["lead_id"], "source": "supplycrm_visits"}))
    return jsonify({"ok": True, "action": action})


@bp.post("/notes")
@require_page("visits")
def fe_note():
    """{lead, access, info}: the notes for the FE typed in the Schedule visit modal, saved once the portal has booked the visit."""
    b = _body()
    ref = str(b.get("lead") or "").strip().upper()
    access_, info = str(b.get("access") or "").strip()[:200], str(b.get("info") or "").strip()[:2000]
    if not ref or not (access_ or info):
        raise ValueError("lead and a note are required")
    if ref not in _mine()["by_ref"]:
        return jsonify({"error": f"No lead found for {ref}"}), 404
    w = _who()
    writes.run("direct", lambda cur: activity.log(cur, actor_user_id=w["id"], actor_email=w["email"], entity_type=svc.REVIEW_ENTITY, entity_id=ref,
                                                  action="visit_note", metadata={"access": access_, "info": info, "actor_name": w["name"], "source": "supplycrm_visits"}))
    return jsonify({"ok": True})
