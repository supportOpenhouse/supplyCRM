"""AI-call leads (Bolna) — a separate lead source with its own admin page (/ai-calls).

  POST /api/ai-calls/ingest      token auth (AI_CALLS_TOKEN) — the provider pushes here
  GET  /api/ai-calls             admin — paged list + filters
  GET  /api/ai-calls/facets      admin — distinct campaign / tag / outcome / stage values
  GET  /api/ai-calls/<id>        admin — one call incl. transcript
  POST /api/ai-calls/convert     admin — turn calls into real inventory leads (bulk)

The convert logic (and the cron auto-push that reuses it) lives in
services/ai_call_push.py. Every received webhook writes an activity_log row
(entity ai_call/<call_id>, action ai_call_ingested).

Ingest token: header `X-AI-Calls-Token: <token>`, or `?token=<token>` for senders
that can't set headers (Bolna's own webhook can't). Compared in constant time.
"""
from __future__ import annotations

import hmac

from flask import Blueprint, g, jsonify, request
from psycopg2.extras import Json

from .. import config
from ..db import get_conn
from ..services.activity import log as log_activity
from ..services.ai_call_push import CONVERT_STAGES, convert_calls
from ..services.ai_calls import COLS, normalize, phone10
from .auth import require_auth

bp = Blueprint("direct_ai_calls", __name__, url_prefix="/api/direct/ai-calls")

# List payload — everything but transcript/raw, which can be large; the detail
# endpoint serves the transcript when a row is expanded.
LIST_COLS = (
    "id, call_id, source, campaign, called_at, phone, owner_name, society, city, "
    "outcome, outcome_detail, talk_seconds, lead_stage, call_tag, tag_confidence, "
    "configuration, size_sqft, asking_price_inr, asking_price_raw, facing, on_whatsapp, "
    "timeline, callback_at, summary, recording_url, converted_oh_id, converted_at, auto_push_skip"
)

# Upsert: only ever FILL fields (COALESCE keeps the stored value when the new event
# omits it), so Bolna's several webhooks per call — or one arriving out of order —
# can't blank data an earlier event delivered. raw = the latest payload as received.
_DATA = [c for c in COLS if c != "call_id"]
UPSERT_SQL = (
    f"INSERT INTO ai_calls ({', '.join(COLS)}, raw) VALUES ({', '.join(['%s'] * (len(COLS) + 1))}) "
    "ON CONFLICT (call_id) DO UPDATE SET "
    + ", ".join(f"{c} = COALESCE(EXCLUDED.{c}, ai_calls.{c})" for c in _DATA)
    + ", raw = EXCLUDED.raw, updated_at = NOW() "
    "RETURNING id, (xmax = 0) AS created"
)


def _token_ok() -> bool:
    got = request.headers.get("X-AI-Calls-Token") or request.args.get("token") or ""
    return hmac.compare_digest(got.encode(), config.AI_CALLS_TOKEN.encode())


@bp.post("/ingest")
def ingest():
    if not config.AI_CALLS_TOKEN:
        return jsonify({"error": "ingest not configured (AI_CALLS_TOKEN unset)"}), 503
    if not _token_ok():
        return jsonify({"error": "unauthorized"}), 401

    body = request.get_json(silent=True)
    items = body if isinstance(body, list) else [body]
    if not items or not all(isinstance(b, dict) for b in items):
        return jsonify({"error": "body must be a JSON object (or a list of them)"}), 400

    rows = [normalize(b) for b in items]
    missing = [i for i, r in enumerate(rows) if not r["call_id"]]
    if missing:
        return jsonify({"error": "call_id (or Bolna 'id') is required", "items": missing}), 400

    results = []
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            for row, raw in zip(rows, items):
                cur.execute(UPSERT_SQL, [row[c] for c in COLS] + [Json(raw)])
                r = cur.fetchone()
                results.append({"call_id": row["call_id"], "id": r["id"], "created": r["created"]})
                # One row per webhook received — Bolna sends several per call, so
                # `created` tells the first arrival from the updates.
                log_activity(
                    cur, actor_user_id=None, actor_email="system:ai-call-ingest",
                    entity_type="ai_call", entity_id=row["call_id"], action="ai_call_ingested",
                    metadata={"created": r["created"], "ai_call_id": r["id"], "source": row["source"],
                              "owner_name": row["owner_name"], "outcome": row["outcome"],
                              "lead_stage": row["lead_stage"], "call_tag": row["call_tag"]},
                )
    finally:
        conn.close()
    return jsonify({"ok": True, **results[0]} if not isinstance(body, list) else {"ok": True, "results": results})


def _filters(args) -> tuple[str, list]:
    where, params = ["TRUE"], []
    q = (args.get("q") or "").strip()
    if q:
        digits = "".join(ch for ch in q if ch.isdigit())
        like = f"%{q}%"
        clause = "(owner_name ILIKE %s OR society ILIKE %s OR campaign ILIKE %s"
        params += [like, like, like]
        if len(digits) >= 4:
            clause += " OR regexp_replace(phone, '\\D', '', 'g') LIKE %s"
            params.append(f"%{digits}%")
        where.append(clause + ")")
    for key in ("lead_stage", "call_tag", "outcome", "campaign"):
        vals = [v for v in (args.get(key) or "").split(",") if v]
        if vals:
            where.append(f"{key} = ANY(%s)")
            params.append(vals)
    status = args.get("status")
    if status == "new":
        where.append("converted_oh_id IS NULL")
    elif status == "added":
        where.append("converted_oh_id IS NOT NULL")
    elif status == "skipped":   # the cron tried it once and gave up (reason in auto_push_skip)
        where.append("converted_oh_id IS NULL AND auto_push_skip IS NOT NULL")
    # Calendar days in IST — the team's day, not UTC's (which rolls at 05:30 IST).
    if args.get("from"):
        where.append("(called_at AT TIME ZONE 'Asia/Kolkata')::date >= %s")
        params.append(args["from"])
    if args.get("to"):
        where.append("(called_at AT TIME ZONE 'Asia/Kolkata')::date <= %s")
        params.append(args["to"])
    return " AND ".join(where), params


@bp.get("")
@require_auth("admin")
def list_calls():
    args = request.args
    limit = min(max(int(args.get("limit") or 50), 1), 200)
    offset = max(int(args.get("offset") or 0), 0)
    where, params = _filters(args)
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS n FROM ai_calls WHERE {where}", params)
            total = cur.fetchone()["n"]
            cur.execute(
                f"SELECT {LIST_COLS} FROM ai_calls WHERE {where} "
                "ORDER BY called_at DESC NULLS LAST, id DESC LIMIT %s OFFSET %s",
                params + [limit, offset],
            )
            items = cur.fetchall()
            # Flag calls whose number is already a live lead — "Add as lead" would
            # skip them anyway; showing it up front saves the round trip. One query
            # per page (inventory.seller_phone is stored as the bare 10 digits).
            phones = {p for p in (phone10(r["phone"]) for r in items) if p}
            existing = {}
            if phones:
                cur.execute(
                    "SELECT oh_id, seller_phone FROM inventory "
                    "WHERE NOT consider_deleted AND seller_phone = ANY(%s) ORDER BY id",
                    (list(phones),),
                )
                for r in cur.fetchall():
                    existing.setdefault(r["seller_phone"], r["oh_id"])
            for r in items:
                r["existing_oh_id"] = None if r["converted_oh_id"] else existing.get(phone10(r["phone"]))
    finally:
        conn.close()
    return jsonify({"items": items, "total": total, "limit": limit, "offset": offset})


@bp.get("/facets")
@require_auth("admin")
def facets():
    out = {}
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            for col in ("lead_stage", "call_tag", "outcome", "campaign"):
                cur.execute(
                    f"SELECT {col} AS v, COUNT(*) AS n FROM ai_calls WHERE {col} IS NOT NULL "
                    "GROUP BY 1 ORDER BY 2 DESC"
                )
                out[col] = [{"value": r["v"], "count": r["n"]} for r in cur.fetchall()]
            # Exact totals for the status filter's labels — COUNT(*), no cap.
            cur.execute("SELECT COUNT(*) AS all_, COUNT(*) FILTER (WHERE converted_oh_id IS NULL) AS new, "
                        "COUNT(*) FILTER (WHERE converted_oh_id IS NOT NULL) AS added, "
                        "COUNT(*) FILTER (WHERE converted_oh_id IS NULL AND auto_push_skip IS NOT NULL) AS skipped "
                        "FROM ai_calls")
            r = cur.fetchone()
            out["status"] = {"new": r["new"], "added": r["added"], "skipped": r["skipped"], "all": r["all_"]}
    finally:
        conn.close()
    return jsonify(out)


@bp.get("/<int:call_pk>")
@require_auth("admin")
def get_call(call_pk: int):
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"SELECT {LIST_COLS}, transcript, ring_seconds, caller_id, batch_id, "
                        "carrier_blocked, cost_usd, received_at FROM ai_calls WHERE id = %s", (call_pk,))
            row = cur.fetchone()
    finally:
        conn.close()
    return jsonify(row) if row else (jsonify({"error": "not found"}), 404)


# inventory's four cities — the only ones the OH-ID generator accepts.
CONVERT_CITIES = ("Gurgaon", "Noida", "Greater Noida", "Ghaziabad")


@bp.post("/convert")
@require_auth("admin")
def convert():
    """Body: {ids: [ai_calls.id, ...], stage?: lead|active|qualified, rm_id?: int, city?: str}.
    rm_id omitted → each lead is auto-assigned by society → micro-market → city, the
    same as a manual add. Returns {added: [{id, oh_id}], skipped: [{id, reason}]}."""
    body = request.get_json(silent=True) or {}
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids:
        return jsonify({"error": "ids must be a non-empty list"}), 400
    try:
        ids = [int(x) for x in ids]
    except (TypeError, ValueError):
        return jsonify({"error": "ids must be integers"}), 400
    stage = body.get("stage") or "qualified"
    if stage not in CONVERT_STAGES:
        return jsonify({"error": f"stage must be one of {list(CONVERT_STAGES)}"}), 400
    # "Choose city" pick for calls the AI didn't get a city for (fallback only).
    city = body.get("city") or None
    if city is not None and city not in CONVERT_CITIES:
        return jsonify({"error": f"city must be one of {list(CONVERT_CITIES)}"}), 400

    conn = get_conn()
    try:
        fixed_rm = None
        if body.get("rm_id") not in (None, "", 0):
            with conn, conn.cursor() as cur:
                cur.execute("SELECT id, manager_ids FROM users WHERE id = %s AND role = 'rm' AND is_active",
                            (int(body["rm_id"]),))
                rm = cur.fetchone()
            if not rm:
                return jsonify({"error": "invalid or inactive rm_id"}), 400
            fixed_rm = (rm["id"], (rm["manager_ids"] or [None])[0])
        result = convert_calls(conn, ids, stage=stage, fixed_rm=fixed_rm,
                               actor={"id": g.user["id"], "email": g.user["email"]}, via="manual",
                               city_fallback=city)
    finally:
        conn.close()
    return jsonify(result)
