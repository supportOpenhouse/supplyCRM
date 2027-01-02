"""The Leads page (services/leads.py): the list with its stage funnel, one lead's detail, and a call's recording and transcript.
Read-only for now; each lead is read from the flats api/units.py already holds, limited to what the signed-in person sees."""
from __future__ import annotations

from collections import Counter

from flask import Blueprint, jsonify, request

from ..db import get_conn
from ..services import leads as svc, matches, unit_detail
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


@bp.get("")
@require_page("leads")
def listing():
    """?city= &q= &stage= &page=. The funnel counts ignore the stage pick, so each box says how many a click would show."""
    rows = _all()
    if (city := request.args.get("city")) and city != "All":
        rows = [x for x in rows if x["city"] == city]
    if (q := (request.args.get("q") or "").strip().lower()):
        rows = [x for x in rows if svc.matches(x, q)]
    counts = Counter(x["stage"] for x in rows)
    if (stage := request.args.get("stage")) and stage != "all":
        rows = [x for x in rows if x["stage"] == stage]
    rows.sort(key=svc.newest_first, reverse=True)
    page = max(1, request.args.get("page", 1, type=int))
    return jsonify({"items": rows[(page - 1) * PAGE_SIZE:page * PAGE_SIZE], "total": len(rows), "page": page,
                    "pages": max(1, -(-len(rows) // PAGE_SIZE)), "all": sum(counts.values()),
                    "stages": [{"key": k, "label": l, "count": counts[k]} for k, l in svc.STAGES],
                    "cities": sorted({x["city"] for x in _all() if x["city"]})})


def _calls(u: dict, r: dict, owner_phone) -> list[dict]:
    """The lead's calls, newest first: Meetings-app calls by the seller's phone (with recording and transcript), and Bonvoice calls by OH ID.
    A CP lead has no seller phone (CP numbers are the partner's), so only its Direct twin's calls can show."""
    refs = [x["ref"] for x in u["records"] if x["kind"] == "D"]
    phones = sorted({x["phone"] for x in u["records"] if x["phone"] and owner_phone(x["phone"])})
    if not refs and not phones:
        return []
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT * FROM (
                  SELECT 'meeting_app' AS source, m.id::text AS id, m.started_at AS at, m.call_type, m.call_type <> 'out' AS incoming,
                         (m.call_type IN ('in', 'out') AND m.duration_seconds > 0) AS ok, m.duration_seconds AS secs,
                         COALESCE(u.name, m.rm_email) AS who, m.recording_url, m.transcript IS NOT NULL OR m.transcript_turns IS NOT NULL AS has_transcript,
                         m.summary IS NOT NULL AS has_summary
                  FROM meeting_app_calls m LEFT JOIN users u ON u.id = m.rm_user_id WHERE m.other_number10 = ANY(%s) OR m.oh_id = ANY(%s)
                  UNION ALL
                  SELECT 'bonvoice', c.call_id, c.start_at, NULL, c.direction ILIKE 'in%%', c.status = 'ANSWERED',
                         extract(epoch FROM c.end_at - c.start_at)::int, COALESCE(u.name, c.placed_by), c.recording_url, FALSE, FALSE
                  FROM call_logs c LEFT JOIN users u ON u.email = lower(COALESCE(c.placed_by, c.raw->'callBackParams'->>'actor'))
                  WHERE c.oh_id = ANY(%s) AND c.leg = 'A' AND c.start_at IS NOT NULL) x
                ORDER BY at DESC LIMIT 200""", (phones, refs, refs))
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
    return jsonify({**svc.row(r, u), "phone": r.get("phone") or None, "flat": _row(u), "calls": _calls(u, r, d["owner_phone"]),
                    "activity": detail["activity"], "society_info": detail["society_info"], "sources": detail["sources"],
                    "occupancy": detail["occupancy"], "seller_lives": detail["seller_lives"]})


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
