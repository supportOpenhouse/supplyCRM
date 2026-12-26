"""Multi-row + admin assignment endpoints: bulk-update, assigned-rms."""
from __future__ import annotations

import json

from flask import g, jsonify, request

from ...db import get_conn
from ...services.activity import log as log_activity, log_many, bind_assigned_mgr
from ..auth import require_auth
from ._common import (
    BULK_ALLOWED_FIELDS,
    ONE_WITH_RMS_SQL,
    PRIORITY_ROLES,
    VALID_REJECT_REASONS,
    VALID_STAGES,
    _city_bucket,
    _expand_cities,
    _society_master,
    bp,
)


@bp.put("/<oh_id>/assigned-rms")
@require_auth("admin")
def set_assigned_rms(oh_id: str):
    """Admin-only: replace the RM(s) assigned to one property.

    Body: { "rm_ids": [int, int, ...] }   (empty array = unassign)

    Validates that every id refers to an active rm. Logs an `assigned_rms`
    activity entry with before / after.
    """
    body = request.get_json(silent=True) or {}
    raw = body.get("rm_ids")
    if not isinstance(raw, list):
        return jsonify({"error": "rm_ids must be a list of integers"}), 400
    try:
        rm_ids = [int(x) for x in raw]
    except (TypeError, ValueError):
        return jsonify({"error": "rm_ids must be integers"}), 400
    # Dedup, then cap to a SINGLE RM — leads can't hold multiple RMs.
    seen = set()
    rm_ids = [x for x in rm_ids if not (x in seen or seen.add(x))][:1]

    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT oh_id, assigned_rm_ids, consider_deleted FROM inventory "
                "WHERE oh_id = %s FOR UPDATE",
                (oh_id,),
            )
            existing = cur.fetchone()
            if not existing:
                return jsonify({"error": "not found"}), 404
            # An archived (soft-deleted) lead is read-only — restore it first.
            if existing.get("consider_deleted"):
                return jsonify({"error": "This lead is archived — restore it before changing its RM."}), 409
            before_ids = existing.get("assigned_rm_ids") or []

            if rm_ids:
                cur.execute(
                    "SELECT id, manager_ids FROM users "
                    "WHERE id = ANY(%s) AND role = 'rm' AND is_active = TRUE",
                    (rm_ids,),
                )
                rows = cur.fetchall()
                # assigned_mgr_id is a single id — take each RM's primary (first) manager.
                found = {r["id"]: (r["manager_ids"] or [None])[0] for r in rows}
                bad = [x for x in rm_ids if x not in found]
                if bad:
                    return jsonify({"error": f"invalid or inactive rm ids: {bad}"}), 400
                # Manager from the first assigned RM (lowest position in the list).
                new_mgr = found.get(rm_ids[0])
            else:
                new_mgr = None

            # A reassign = the lead HAD an RM and is moving to a different one
            # (first-time assignment of an unassigned lead doesn't count). Flag it
            # + bump priority so the new RM sees it; the star color comes from the
            # actor's role (resolved at read time via reassigned_by_id).
            is_reassign = bool(before_ids) and bool(rm_ids) and set(before_ids) != set(rm_ids)
            # assigned_at bumps on ANY change to a non-empty RM set — first
            # assignment included, not just reassignments (unlike the pink star).
            assignment_changed = bool(rm_ids) and set(before_ids or []) != set(rm_ids)
            # Admin-only endpoint → pink when it's a reassign.
            cur.execute(
                "UPDATE inventory SET "
                "  assigned_rm_ids = %s, "
                "  assigned_mgr_id = COALESCE(%s, assigned_mgr_id), "
                "  reassigned = CASE WHEN %s THEN TRUE ELSE reassigned END, "
                "  reassigned_by_id = CASE WHEN %s THEN %s ELSE reassigned_by_id END, "
                "  priority = CASE WHEN %s THEN TRUE ELSE priority END, "
                "  star_color = CASE WHEN %s THEN 'pink' ELSE star_color END, "
                "  assigned_at = CASE WHEN %s THEN NOW() ELSE assigned_at END "
                "WHERE oh_id = %s",
                (rm_ids, new_mgr, is_reassign, is_reassign, g.user["id"], is_reassign, is_reassign, assignment_changed, oh_id),
            )
            log_activity(
                cur,
                actor_user_id=g.user["id"],
                actor_email=g.user["email"],
                entity_type="inventory",
                entity_id=oh_id,
                action="assigned_rms",
                field="assigned_rm_ids",
                before_value=json.dumps(list(before_ids)),
                after_value=json.dumps(rm_ids),
            )

            # Return the full row in the same shape the list endpoint emits.
            cur.execute(ONE_WITH_RMS_SQL, (oh_id,))
            row = cur.fetchone()
        return jsonify({"item": row})
    finally:
        conn.close()


@bp.post("/bulk-update")
@require_auth("admin", "manager", "rm")
def bulk_update():
    """Update the same field(s) on many inventory rows in one call.

    Body: { oh_ids: [...], updates: { stage?, stage_reason?, assigned_rm_ids?,
            assigned_mgr_id?, follow_up_at?, priority? } }

    Returns: { requested, updated, skipped_forbidden: [oh_id...], not_found: [oh_id...] }

    Visibility rules apply (rm: own rows only; manager: own cities only).
    `stage=visit_scheduled` is rejected — that needs the per-row visit modal.
    """
    user = g.user
    body = request.get_json(silent=True) or {}
    oh_ids = body.get("oh_ids") or []
    updates = body.get("updates") or {}

    if not isinstance(oh_ids, list) or not oh_ids:
        return jsonify({"error": "oh_ids must be a non-empty array"}), 400
    if not isinstance(updates, dict) or not updates:
        return jsonify({"error": "updates must be a non-empty object"}), 400

    bad = [k for k in updates if k not in BULK_ALLOWED_FIELDS]
    if bad:
        return jsonify({"error": f"fields not allowed in bulk update: {bad}"}), 400

    # A lead can hold at most one RM — cap the array.
    if "assigned_rm_ids" in updates:
        updates["assigned_rm_ids"] = (updates["assigned_rm_ids"] or [])[:1]

    if "priority" in updates:
        if user["role"] not in PRIORITY_ROLES:
            return jsonify({"error": "only admin/manager can change priority"}), 403
        updates["priority"] = bool(updates["priority"])

    stage = updates.get("stage")
    if stage is not None and stage not in VALID_STAGES:
        return jsonify({"error": f"invalid stage: {stage}"}), 400
    if stage == "visit_scheduled":
        return jsonify({"error": "visit_scheduled requires the per-row schedule modal"}), 400
    if stage == "rejected" and not updates.get("stage_reason"):
        return jsonify({"error": "stage_reason required when stage=rejected"}), 400
    stage_reason = updates.get("stage_reason")
    if stage_reason and stage_reason not in VALID_REJECT_REASONS:
        return jsonify({"error": f"invalid stage_reason: {stage_reason}"}), 400

    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT oh_id, city, stage, assigned_rm_ids, follow_up_at, stage_reason, "
                "assigned_mgr_id, priority "
                "FROM inventory WHERE oh_id = ANY(%s) FOR UPDATE",
                (oh_ids,),
            )
            existing = {r["oh_id"]: r for r in cur.fetchall()}

            not_found = [oid for oid in oh_ids if oid not in existing]
            forbidden: list[str] = []
            allowed_ids: list[str] = []
            for oid, row in existing.items():
                if user["role"] == "rm" and user["id"] not in (row.get("assigned_rm_ids") or []):
                    forbidden.append(oid); continue
                if user["role"] == "manager" and row["city"] not in _expand_cities(user.get("cities") or []):
                    forbidden.append(oid); continue
                allowed_ids.append(oid)

            # When the caller updates assigned_rm_ids and didn't also send an
            # explicit assigned_mgr_id, re-derive the manager from the new
            # first RM's `users.manager`. Without this, a reassignment from
            # Arti -> Aanchal would silently keep Arti's manager attached.
            if "assigned_rm_ids" in updates and "assigned_mgr_id" not in updates:
                new_rm_ids = updates["assigned_rm_ids"] or []
                if new_rm_ids:
                    cur.execute(
                        "SELECT manager_ids FROM users WHERE id = %s",
                        (new_rm_ids[0],),
                    )
                    row = cur.fetchone()
                    updates["assigned_mgr_id"] = (row["manager_ids"] or [None])[0] if row else None
                else:
                    # Empty array (RM cleared) -> mgr also cleared.
                    updates["assigned_mgr_id"] = None

            updated_count = 0
            if allowed_ids:
                set_parts = []
                params: list = []
                for k, v in updates.items():
                    set_parts.append(f"{k} = %s")
                    params.append(v)
                # Stamp assigned_at on rows whose RM set actually changes. The CASE
                # compares the pre-update assigned_rm_ids (SET RHS sees the old row)
                # to the new value, so unchanged rows keep their date.
                if updates.get("assigned_rm_ids"):
                    set_parts.append("assigned_at = CASE WHEN assigned_rm_ids IS DISTINCT FROM %s THEN NOW() ELSE assigned_at END")
                    params.append(updates["assigned_rm_ids"])
                params.append(allowed_ids)
                cur.execute(
                    f"UPDATE inventory SET {', '.join(set_parts)} WHERE oh_id = ANY(%s)",
                    params,
                )
                updated_count = cur.rowcount

                # Flag rows MOVED to a different RM (had an RM, set changed) so the
                # new RM sees them as priority. First-time assignment of an
                # unassigned lead doesn't count. Star color = actor's role.
                if "assigned_rm_ids" in updates:
                    new_set = set(updates["assigned_rm_ids"] or [])
                    reassigned_ids = [
                        oid for oid in allowed_ids
                        if new_set and (existing[oid].get("assigned_rm_ids") or [])
                        and set(existing[oid]["assigned_rm_ids"]) != new_set
                    ]
                    if reassigned_ids:
                        # Store the star color by actor role (admin → pink,
                        # manager → blue); rm reassign leaves star_color as-is.
                        reassign_color = {"admin": "pink", "manager": "blue"}.get(user["role"])
                        cur.execute(
                            "UPDATE inventory SET reassigned = TRUE, reassigned_by_id = %s, "
                            "priority = TRUE, star_color = COALESCE(%s, star_color) "
                            "WHERE oh_id = ANY(%s)",
                            (user["id"], reassign_color, reassigned_ids),
                        )

                # One activity_log row per (entity, field changed), written in a
                # single batched INSERT — a per-row loop of INSERTs blows the
                # request timeout on large selections.
                log_rows = []
                for oid in allowed_ids:
                    before = existing[oid]
                    for k, v in updates.items():
                        # Same value re-submitted: skip everything except `stage`.
                        # Re-applying the current stage in bulk is a deliberate
                        # re-touch and logs a bulk_stage_change (counts as an
                        # action) even though the column is unchanged.
                        same = before.get(k) == v
                        if same and k != "stage":
                            continue
                        meta = {"bulk_batch_size": len(allowed_ids)}
                        if same and k == "stage":
                            meta["same_stage"] = True
                        log_rows.append({
                            "actor_user_id": user["id"], "actor_email": user["email"],
                            "entity_type": "inventory", "entity_id": oid,
                            "action": ("bulk_stage_change" if k == "stage" else "bulk_update"),
                            "field": k, "before_value": before.get(k), "after_value": v,
                            "metadata": meta,
                        })
                # Fold each row's auto-derived manager change into its
                # assigned_rm_ids entry — one audit row per uid, not two.
                log_rows = bind_assigned_mgr(log_rows)
                log_many(cur, log_rows)

        return jsonify({
            "requested": len(oh_ids),
            "updated": updated_count,
            "skipped_forbidden": forbidden,
            "not_found": not_found,
        })
    finally:
        conn.close()


@bp.post("/bulk-unarchive")
@require_auth("admin", "manager")
def bulk_unarchive():
    """Restore many archived leads at once — the bulk form of POST /<oh_id>/unarchive (same scope rule, same log
    row per lead). Body {oh_ids}; leads that are already live are left alone. Returns bulk-update's shape."""
    user = g.user
    oh_ids = (request.get_json(silent=True) or {}).get("oh_ids")
    if not isinstance(oh_ids, list) or not oh_ids:
        return jsonify({"error": "oh_ids must be a non-empty array"}), 400

    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT oh_id, city, consider_deleted FROM inventory WHERE oh_id = ANY(%s) FOR UPDATE", (oh_ids,))
            rows = {r["oh_id"]: r for r in cur.fetchall()}
            mine = _expand_cities(user.get("cities") or [])
            forbidden = [o for o, r in rows.items() if user["role"] == "manager" and r["city"] not in mine]
            skip = set(forbidden)
            ids = [o for o, r in rows.items() if r["consider_deleted"] and o not in skip]
            cur.execute("UPDATE inventory SET consider_deleted = FALSE WHERE oh_id = ANY(%s)", (ids,))
            log_many(cur, [{
                "actor_user_id": user["id"], "actor_email": user["email"],
                "entity_type": "inventory", "entity_id": o, "action": "update",
                "field": "consider_deleted", "before_value": True, "after_value": False,
                "metadata": {"restored": True, "bulk_batch_size": len(ids)},
            } for o in ids])
        return jsonify({
            "requested": len(oh_ids), "updated": len(ids),
            "skipped_forbidden": forbidden, "not_found": [o for o in oh_ids if o not in rows],
        })
    finally:
        conn.close()


@bp.post("/society-fix")
@require_auth("admin", "manager")
def society_fix_all():
    """Rename a misspelled society on every live lead of that city bucket (the FIX NAME tag's "Fix all").
    Body {from, to, city}; `to` must be a master_societies name. Matches `from` case/space-insensitively.
    Logged per lead as bulk_update/society; CP match re-scan forced like a PATCH of society.
    Also saved in society_name_fixes, so a DB trigger (053) fixes the same spelling on every new lead."""
    user = g.user
    body = request.get_json(silent=True) or {}
    old, new, city = (str(body.get(k) or "").strip() for k in ("from", "to", "city"))
    if not (old and new and city):
        return jsonify({"error": "from, to and city are required"}), 400
    master = _society_master()["cat"]
    if new.lower() not in master:
        return jsonify({"error": f"not a master society: {new}"}), 400
    if old.lower() in master:   # it becomes a permanent rule — never rename a real society away
        return jsonify({"error": f"{old} is already a master society"}), 400
    cities = _expand_cities(["Noida"]) if _city_bucket(city) == "noida" else [city]
    if user["role"] == "manager" and not set(cities) & set(_expand_cities(user.get("cities") or [])):
        return jsonify({"error": "city outside your scope"}), 403

    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                """UPDATE inventory i SET society = %s, cp_match = NULL, cp_match_ids = NULL
                   FROM (SELECT id, society FROM inventory WHERE lower(trim(society)) = lower(%s)
                         AND city = ANY(%s) AND NOT coalesce(consider_deleted, FALSE) FOR UPDATE) o
                   WHERE i.id = o.id RETURNING i.oh_id, o.society AS before""",
                (new, old, cities))
            rows = cur.fetchall()
            log_many(cur, [{
                "actor_user_id": user["id"], "actor_email": user["email"],
                "entity_type": "inventory", "entity_id": r["oh_id"], "action": "bulk_update",
                "field": "society", "before_value": r["before"], "after_value": new,
                "metadata": {"actor_role": user["role"], "via": "society_fix_all"},
            } for r in rows])
            cur.execute(
                """INSERT INTO society_name_fixes (from_name, city, to_name, created_by_id)
                   VALUES (%s, society_fix_city(%s), %s, %s)
                   ON CONFLICT (LOWER(TRIM(from_name)), city) DO UPDATE
                     SET to_name = EXCLUDED.to_name, created_by_id = EXCLUDED.created_by_id, created_at = NOW()""",
                (old, city, new, user["id"]))
        return jsonify({"ok": True, "updated": len(rows)})
    finally:
        conn.close()


@bp.get("/society-fixes")
@require_auth("admin")
def list_society_fixes():
    """Saved spelling fixes, newest first (Users page → Society Name Fixes)."""
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "SELECT f.id, f.from_name, f.city, f.to_name, f.created_at, f.fixed_count, f.last_fixed_at, "
                "COALESCE(NULLIF(TRIM(u.name), ''), u.email) AS created_by "
                "FROM society_name_fixes f LEFT JOIN users u ON u.id = f.created_by_id ORDER BY f.created_at DESC, f.id DESC")
            return jsonify({"items": cur.fetchall()})
    finally:
        conn.close()


@bp.delete("/society-fixes/<int:fix_id>")
@require_auth("admin")
def delete_society_fix(fix_id: int):
    """Stop fixing a spelling on new leads. Leads already renamed keep their name."""
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM society_name_fixes WHERE id = %s RETURNING from_name, to_name, city", (fix_id,))
            row = cur.fetchone()
            if not row:
                return jsonify({"error": "not found"}), 404
            log_activity(cur, actor_user_id=g.user["id"], actor_email=g.user["email"],
                         entity_type="society_fix", entity_id=str(fix_id), action="delete", field="society",
                         before_value=row["from_name"], after_value=None,
                         metadata={"to_name": row["to_name"], "city": row["city"]})
        return jsonify({"ok": True})
    finally:
        conn.close()
