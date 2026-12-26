"""AI calls → real inventory leads. Shared by the admin "Add as lead" action
(POST /api/ai-calls/convert) and the 10-minute cron auto-push
(scripts/run_ai_call_push.py), so both make identical leads and identical logs.

Logging (activity_log), per call:
  * ai_call_converted        entity ai_call/<call_id> — oh_id, stage, RM, via
  * inventory 'create'       entity inventory/<oh_id> — source ai_call (as a manual add logs)
  * ai_call_convert_skipped  entity ai_call/<call_id> — the reason, via
The cron also stamps ai_calls.auto_push_skip with the reason, so it tries each call
once instead of retrying (and re-logging) it every 10 minutes.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from ..db import get_props_conn
from .activity import log as log_activity
from .ai_calls import canon_city, parse_bhk, phone10
from .assignment import resolve_assignment
from .oh_id import next_oh_id

# Stages a call may become. The AI already captured the phone and intent, so the
# default is 'qualified' — what Active → "Add Phone No." does by hand.
CONVERT_STAGES = ("lead", "active", "qualified")

# Who the cron acts as in the logs.
CRON_ACTOR = {"id": None, "email": "system:ai-call-autopush"}

# Which calls the cron pushes on its own: the seller tags — want to sell now or
# later. Everything else waits for an admin. Tried once (see above).
AUTO_PUSH_TAGS = ("want_to_sell", "want_to_sell_later")
AUTO_PUSH_WHERE = (
    "converted_oh_id IS NULL AND auto_push_skip IS NULL "
    f"AND call_tag IN ({', '.join(repr(t) for t in AUTO_PUSH_TAGS)})"
)


def _city_for(row: dict) -> str | None:
    """The call's own city text first; master_societies (exact society name) only as
    a fallback — AI-heard society names rarely match the master list exactly."""
    city = canon_city(row["city"])
    if city or not row["society"]:
        return city
    try:
        pconn = get_props_conn()
        try:
            with pconn.cursor() as pcur:
                pcur.execute(
                    "SELECT city FROM master_societies WHERE LOWER(TRIM(society_name)) = LOWER(TRIM(%s)) LIMIT 1",
                    (row["society"],),
                )
                hit = pcur.fetchone()
        finally:
            pconn.close()
    except Exception:
        return None
    return canon_city(hit["city"]) if hit else None


def _call_note(row: dict) -> dict:
    """The AI's notes become the new lead's first note-thread entry, so the RM opens
    the lead already knowing what the owner said."""
    facts = [
        f"Stage: {row['lead_stage']}" if row["lead_stage"] else None,
        f"Asking: {row['asking_price_raw']}" if row["asking_price_raw"] else None,
        f"Timeline: {row['timeline']}" if row["timeline"] else None,
        f"Facing: {row['facing']}" if row["facing"] else None,
        ("WhatsApp: yes" if row["on_whatsapp"] else "WhatsApp: no") if row["on_whatsapp"] is not None else None,
    ]
    body = "\n".join(x for x in [
        row["summary"],
        " · ".join(f for f in facts if f),
        f"Recording: {row['recording_url']}" if row["recording_url"] else None,
    ] if x)
    return {
        "id": str(uuid.uuid4()), "author_id": None,
        "author_name": "AI call (Bolna)", "author_email": None,
        "body": body or "Added from an AI call.",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def convert_calls(conn, ids: list[int], *, stage: str = "qualified", fixed_rm: tuple | None = None,
                  actor: dict, via: str, city_fallback: str | None = None) -> dict:
    """Turn ai_calls rows into inventory leads. One transaction, each call its own
    savepoint so one bad row doesn't sink the batch.

    city_fallback = city to use ONLY when the call's own city can't be resolved (the
    admin's "Choose city" pick for an 'unknown city' skip); calls that resolve keep theirs.
    fixed_rm = (rm_id, mgr_id) to force an RM; None → auto by society → micro-market
    → city, the same as a manual add. via = 'manual' | 'cron' (logged; 'cron' also
    stamps auto_push_skip on a skip). Returns {added: [{id, oh_id}], skipped: [{id, reason}]}.
    """
    added, skipped = [], []
    with conn, conn.cursor() as cur:
        def skip(cid: int, row: dict | None, reason: str) -> None:
            skipped.append({"id": cid, "reason": reason})
            if row is None:
                return                                   # nothing to log against
            if via == "cron":
                cur.execute("UPDATE ai_calls SET auto_push_skip = %s WHERE id = %s", (reason, cid))
            log_activity(cur, actor_user_id=actor["id"], actor_email=actor["email"],
                         entity_type="ai_call", entity_id=row["call_id"], action="ai_call_convert_skipped",
                         metadata={"reason": reason, "via": via, "ai_call_id": cid, "owner_name": row["owner_name"]})

        cur.execute("SELECT * FROM ai_calls WHERE id = ANY(%s) FOR UPDATE", (ids,))
        by_id = {r["id"]: r for r in cur.fetchall()}
        for cid in ids:
            row = by_id.get(cid)
            if not row:
                skip(cid, None, "not found"); continue
            if row["converted_oh_id"]:
                skip(cid, None, f"already added as {row['converted_oh_id']}"); continue
            phone = phone10(row["phone"])
            if not phone:
                skip(cid, row, "no phone number"); continue
            city = _city_for(row) or city_fallback
            if not city:
                skip(cid, row, f"unknown city {row['city']!r}"); continue

            # The 053 trigger renames a known misspelling on INSERT; the RM is picked before that, so look it up here.
            # Outside the savepoint on purpose: a failure here must abort the run, not stamp the call as skipped.
            cur.execute("SELECT to_name FROM society_name_fixes "
                        "WHERE LOWER(TRIM(from_name)) = LOWER(TRIM(%s)) AND city = society_fix_city(%s)",
                        (row["society"], city))
            fix = cur.fetchone()
            society = fix["to_name"] if fix else row["society"]

            cur.execute("SAVEPOINT ai_convert")
            try:
                # Same number already a live lead → don't hand the RMs a duplicate.
                cur.execute("SELECT oh_id FROM inventory WHERE NOT consider_deleted AND seller_phone = %s LIMIT 1",
                            (phone,))
                dup = cur.fetchone()
                if dup:
                    cur.execute("RELEASE SAVEPOINT ai_convert")
                    skip(cid, row, f"phone already on lead {dup['oh_id']}"); continue

                rm_id, mgr_id = fixed_rm or resolve_assignment(cur, city=city, locality=None, society=society)
                oh_id = next_oh_id(cur, city)
                cur.execute(
                    """INSERT INTO inventory (
                           oh_id, source, lead_source, city, society, bedrooms, area_sqft, price,
                           seller_name, seller_phone, listing_link, stage,
                           assigned_rm_ids, assigned_mgr_id, follow_up_at, note_thread
                       ) VALUES (%s, 'AI Call', 'ai_call', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                 (NOW() AT TIME ZONE 'Asia/Kolkata')::DATE, %s::jsonb)""",
                    (oh_id, city, row["society"], parse_bhk(row["configuration"]), row["size_sqft"],
                     row["asking_price_inr"], row["owner_name"], phone,
                     # UNIQUE listing_link → the same call can never become two leads.
                     f"internal://ai-call/{row['call_id']}", stage,
                     [rm_id] if rm_id else [], mgr_id, json.dumps([_call_note(row)])),
                )
                cur.execute(
                    "UPDATE ai_calls SET converted_oh_id = %s, converted_at = NOW(), converted_by_id = %s "
                    "WHERE id = %s", (oh_id, actor["id"], cid),
                )
                meta = {"stage": stage, "assigned_rm": rm_id, "assigned_mgr": mgr_id,
                        "assign_source": "manual" if fixed_rm else "auto", "via": via}
                log_activity(cur, actor_user_id=actor["id"], actor_email=actor["email"],
                             entity_type="inventory", entity_id=oh_id, action="create",
                             metadata={"source": "ai_call", "ai_call_id": cid, "call_id": row["call_id"], **meta})
                log_activity(cur, actor_user_id=actor["id"], actor_email=actor["email"],
                             entity_type="ai_call", entity_id=row["call_id"], action="ai_call_converted",
                             metadata={"oh_id": oh_id, "ai_call_id": cid, "owner_name": row["owner_name"], **meta})
                cur.execute("RELEASE SAVEPOINT ai_convert")
                added.append({"id": cid, "oh_id": oh_id})
            except Exception as e:  # noqa: BLE001 — isolate the row, report it, keep going
                cur.execute("ROLLBACK TO SAVEPOINT ai_convert")
                cur.execute("RELEASE SAVEPOINT ai_convert")
                skip(cid, row, f"{type(e).__name__}: {e}"[:200])
    return {"added": added, "skipped": skipped}


def auto_push(conn, limit: int = 200) -> dict:
    """Cron: push every call matching AUTO_PUSH_WHERE into inventory, as 'qualified',
    auto-assigned. Oldest first; `limit` per run so a backlog drains over a few runs."""
    with conn, conn.cursor() as cur:
        cur.execute(f"SELECT id FROM ai_calls WHERE {AUTO_PUSH_WHERE} ORDER BY id LIMIT %s", (limit,))
        ids = [r["id"] for r in cur.fetchall()]
    if not ids:
        return {"candidates": 0, "added": [], "skipped": []}
    return {"candidates": len(ids), **convert_calls(conn, ids, stage="qualified", actor=CRON_ACTOR, via="cron")}
