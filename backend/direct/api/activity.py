"""Read-only per-user reports (Direct's activity list endpoints are left out here, see below).

The user-report endpoints count every action — each 'stage_change',
'bulk_stage_change', and 'note_added' row is one action (no dedup, no
mid-step collapsing). note_added rows are mapped to a synthetic 'note' stage.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from flask import Blueprint, g, jsonify, request

from ..db import get_conn
from .auth import require_auth

IST = timezone(timedelta(hours=5, minutes=30))

bp = Blueprint("direct_activity", __name__, url_prefix="/api/direct/activity")


LEADS_LIMIT = 1000  # /user-report/leads cap; response sets capped=true when hit

# Supply CRM: Direct's activity list, its CSV export and its filter options (GET "", "/export", "/filters") are left out:
# Direct's Logs page was not ported, and our Logs page (backend/api/logs.py) is the one view of the log, admin-only and masked.


# ---------------------------------------------------------------------------
# User Report endpoints.
#
# All share the same base set (_WINNERS_CTE): one row per countable action —
# every stage_change / bulk_stage_change / note_added the user performed. No
# dedup, so each hop and each note counts. Three aggregations are exposed on
# top of that base set:
#
#   /user-report          aggregate over (date range, optional users) → per
#                         user summary across the whole range.
#   /user-report/days     aggregate over (date range, one user) → per day
#                         summary for that user.
#   /user-report/leads    one user + one IST day → full lead detail
#                         (powers the drill-down modal).
#
# Apps-Script sync and Forms webhook are excluded everywhere — they are not
# human actions.
# ---------------------------------------------------------------------------


def _parse_ist_range(default_to_today: bool = True):
    """Parse from/to query params into IST date objects + UTC datetime bounds.

    Returns (date_from, date_to, start_utc, end_utc).
    Raises ValueError on bad input.
    """
    today_ist = datetime.now(IST).date()
    from_str = (request.args.get("from") or "").strip()
    to_str = (request.args.get("to") or "").strip()
    if from_str:
        date_from = datetime.strptime(from_str, "%Y-%m-%d").date()
    elif default_to_today:
        date_from = today_ist
    else:
        raise ValueError("from is required")
    if to_str:
        date_to = datetime.strptime(to_str, "%Y-%m-%d").date()
    else:
        date_to = date_from
    if date_to < date_from:
        raise ValueError("to must be on or after from")
    start_ist = datetime(date_from.year, date_from.month, date_from.day, tzinfo=IST)
    end_ist = datetime(date_to.year, date_to.month, date_to.day, tzinfo=IST) + timedelta(days=1)
    return date_from, date_to, start_ist.astimezone(timezone.utc), end_ist.astimezone(timezone.utc)


# Base SELECT — one row per countable action. Every stage change (single-row
# 'stage_change' or bulk 'bulk_stage_change') AND every 'note_added' counts as a
# distinct action. There is intentionally NO dedup: a lead moved through three
# stages in a day is three actions, not one, and mid-steps are no longer
# collapsed. Moves to 'lead' are counted too (every stage change is an action).
#
# note_added rows carry the note text in after_value, not a stage — they are
# mapped to the synthetic 'note' stage so they count toward `total` and render
# as their own pill without polluting real stage counts.
#
# The CTE name and column shape (actor_email, day, oh_id, from_stage,
# final_stage, last_change_at) are unchanged so every endpoint stays consistent.
_WINNERS_CTE = """
    WITH winners AS (
        SELECT
            a.actor_email,
            (a.created_at AT TIME ZONE 'Asia/Kolkata')::DATE AS day,
            a.entity_id          AS oh_id,
            a.before_value       AS from_stage,
            CASE WHEN a.action = 'note_added' THEN 'note' ELSE a.after_value END AS final_stage,
            a.created_at         AS last_change_at
        FROM activity_log a
        WHERE a.action IN ('stage_change', 'bulk_stage_change', 'note_added')
          AND a.entity_type = 'inventory'
          AND a.created_at >= %s
          AND a.created_at <  %s
          AND a.actor_email IS NOT NULL
          AND a.actor_email NOT LIKE 'apps-script:%%'
          AND a.actor_email <> 'system:forms-webhook'
          {extra_where}
    )
"""


def _parse_users_param():
    """Comma-separated `users=` -> list[str] or None."""
    raw = (request.args.get("users") or "").strip()
    if not raw:
        return None
    return [s.strip() for s in raw.split(",") if s.strip()]


def _manager_rm_emails(cur, manager_id):
    """Lowercased emails of the RMs that report to this manager."""
    cur.execute("SELECT LOWER(email) AS email FROM users WHERE %s = ANY(manager_ids)", (manager_id,))
    return {r["email"] for r in cur.fetchall() if r.get("email")}


def _resolve_report_email(cur):
    """Resolve the report subject email for the current user, enforcing access.

    Returns (email, err) — exactly one is meaningful:
      admin   -> requested email (or self if none); err is None
      manager -> self, or one of their RMs; err set (403 tuple) otherwise
      rm      -> always self; err is None
    `err`, when set, is a (response, status) tuple the caller should return.
    """
    role = g.user["role"]
    own = (g.user["email"] or "").strip().lower()
    requested = (request.args.get("email") or "").strip().lower()
    if role == "admin":
        return (requested or own, None)
    if role == "manager":
        if not requested or requested == own:
            return (own, None)
        cur.execute(
            "SELECT 1 FROM users WHERE LOWER(email) = %s AND %s = ANY(manager_ids)",
            (requested, g.user["id"]),
        )
        if not cur.fetchone():
            return (None, (jsonify({"error": "you can only view your own RMs' reports"}), 403))
        return (requested, None)
    return (own, None)  # rm — always self


@bp.get("/user-report")
@require_auth("admin", "manager", "rm")
def user_report():
    """Per-user summary across an IST date range.

    Query: from=YYYY-MM-DD, to=YYYY-MM-DD (both default to today IST),
           users=email1,email2 (optional filter).
    Admin sees every user; a manager sees only their own RMs; an RM
    sees only themselves.
    """
    try:
        date_from, date_to, start_utc, end_utc = _parse_ist_range()
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    emails = _parse_users_param()

    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            if g.user["role"] == "manager":
                rm_emails = _manager_rm_emails(cur, g.user["id"])
                if emails:
                    emails = [e for e in emails if e.strip().lower() in rm_emails]
                else:
                    emails = list(rm_emails)
                if not emails:
                    return jsonify({
                        "from": date_from.isoformat(),
                        "to": date_to.isoformat(),
                        "users": [],
                    })
            elif g.user["role"] == "rm":
                emails = [(g.user["email"] or "").strip().lower()]

            extra_where = "AND a.actor_email = ANY(%s)" if emails else ""
            sql = (
                _WINNERS_CTE.format(extra_where=extra_where) +
                " SELECT w.actor_email, w.day, w.final_stage, w.oh_id, "
                "        u.name AS actor_name, u.role AS actor_role "
                " FROM winners w LEFT JOIN users u ON u.email = w.actor_email"
            )
            params: list = [start_utc, end_utc]
            if emails:
                params.append(emails)
            cur.execute(sql, params)
            rows = cur.fetchall()
    finally:
        conn.close()

    users: dict[str, dict] = {}
    for r in rows:
        email = r["actor_email"]
        bucket = users.get(email)
        if bucket is None:
            bucket = {
                "actor_email": email,
                "actor_name": r.get("actor_name"),
                "actor_role": r.get("actor_role"),
                "total": 0,
                "counts": {},
                "_days": set(),
                "_oh_ids": set(),
            }
            users[email] = bucket
        bucket["total"] += 1
        stage = r["final_stage"] or "(none)"
        bucket["counts"][stage] = bucket["counts"].get(stage, 0) + 1
        bucket["_days"].add(r["day"])
        if r.get("oh_id"):
            bucket["_oh_ids"].add(r["oh_id"])
    for u in users.values():
        u["days_active"] = len(u.pop("_days"))
        u["unique_leads"] = len(u.pop("_oh_ids"))

    ordered = sorted(
        users.values(),
        key=lambda u: (-u["total"], (u["actor_name"] or u["actor_email"]).lower()),
    )
    return jsonify({
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "users": ordered,
    })


@bp.get("/user-report/analytics")
@require_auth("admin", "manager", "rm")
def user_report_analytics():
    """Daily trend aggregated across all selected users (or all users in scope).

    Same filters as /user-report (from, to, users). Adds the cross-user daily
    series and a strict period-cohort funnel.

    Response: {
      from, to,
      daily_trend: [{ day, total, counts: {stage: n}, by_user: {email: n} }],
      funnel: { qualified, visit_scheduled, visit_completed, offer_given },
      user_names: { email: name },
    }
    """
    try:
        date_from, date_to, start_utc, end_utc = _parse_ist_range()
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    emails = _parse_users_param()

    rows: list = []
    funnel_rows: list = []
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            if g.user["role"] == "manager":
                rm_emails = _manager_rm_emails(cur, g.user["id"])
                if emails:
                    emails = [e for e in emails if e.strip().lower() in rm_emails]
                else:
                    emails = list(rm_emails)
                if not emails:
                    return jsonify({
                        "from": date_from.isoformat(),
                        "to": date_to.isoformat(),
                        "daily_trend": [],
                        "funnel": {},
                    })
            elif g.user["role"] == "rm":
                emails = [(g.user["email"] or "").strip().lower()]

            extra_where = "AND a.actor_email = ANY(%s)" if emails else ""
            sql = (
                _WINNERS_CTE.format(extra_where=extra_where) +
                " SELECT w.day, w.final_stage, w.actor_email, "
                "        u.name AS actor_name "
                " FROM winners w LEFT JOIN users u ON u.email = w.actor_email"
            )
            params: list = [start_utc, end_utc]
            if emails:
                params.append(emails)
            cur.execute(sql, params)
            rows = cur.fetchall()

            # Funnel — strict period-dependent cohort.
            #
            # Cohort = leads created during the selected period that are
            # assigned to the filtered users. Lead count comes from
            # inventory.created_at (the assignment time for the common case),
            # NEVER from activity_log — a user moving a lead back to the intake
            # stage must not bump the new-lead count. For each subsequent
            # pipeline stage we count how many cohort leads ever reached it
            # (strict cohort → no >100% conversions).
            #
            # Multi-RM: a lead is in the cohort if ANY of its assigned_rm_ids
            # belongs to a filtered user.
            if emails:
                cohort_user_clause = (
                    "AND EXISTS ("
                    "  SELECT 1 FROM users u "
                    "  WHERE u.id = ANY(i.assigned_rm_ids) "
                    "    AND LOWER(u.email) = ANY(%s)"
                    ")"
                )
                cohort_params: list = [
                    start_utc, end_utc, [e.lower() for e in emails],
                ]
            else:
                cohort_user_clause = ""
                cohort_params = [start_utc, end_utc]

            cur.execute(
                "SELECT COUNT(*) AS leads FROM inventory i "
                "WHERE i.created_at >= %s AND i.created_at < %s "
                "  AND NOT i.consider_deleted "
                f"  {cohort_user_clause}",
                cohort_params,
            )
            qualified_count = cur.fetchone()["leads"]

            cur.execute(
                "WITH cohort AS ("
                "  SELECT i.oh_id FROM inventory i "
                "  WHERE i.created_at >= %s AND i.created_at < %s "
                "    AND NOT i.consider_deleted "
                f"    {cohort_user_clause}"
                ") "
                "SELECT a.after_value AS stage, "
                "       COUNT(DISTINCT a.entity_id) AS leads "
                "FROM activity_log a "
                "WHERE a.action = 'stage_change' "
                "  AND a.entity_type = 'inventory' "
                "  AND a.after_value IN ('visit_scheduled', 'visit_completed', 'offer_given') "
                "  AND a.entity_id IN (SELECT oh_id FROM cohort) "
                "GROUP BY a.after_value",
                cohort_params,
            )
            funnel_rows = cur.fetchall()
    finally:
        conn.close()

    days: dict = {}
    user_names: dict = {}
    for r in rows:
        d = r["day"]
        bucket = days.get(d)
        if bucket is None:
            bucket = {"day": d.isoformat(), "total": 0, "counts": {}, "by_user": {}}
            days[d] = bucket
        bucket["total"] += 1
        stage = r["final_stage"] or "(none)"
        bucket["counts"][stage] = bucket["counts"].get(stage, 0) + 1
        email = r["actor_email"]
        bucket["by_user"][email] = bucket["by_user"].get(email, 0) + 1
        if r.get("actor_name"):
            user_names[email] = r["actor_name"]

    ordered = sorted(days.values(), key=lambda d: d["day"])
    funnel = {r["stage"]: r["leads"] for r in funnel_rows}
    funnel["qualified"] = qualified_count
    return jsonify({
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "daily_trend": ordered,
        "funnel": funnel,
        "user_names": user_names,
    })


@bp.get("/user-report/days")
@require_auth("admin", "manager", "rm")
def user_report_days():
    """Per-day summary for a single user across an IST date range.

    Query: email (required), from, to (both default to today IST).
    Access: admin → any user; manager → themselves or one of their RMs;
    rm → only themselves.
    """
    try:
        date_from, date_to, start_utc, end_utc = _parse_ist_range()
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    sql = (
        _WINNERS_CTE.format(extra_where="AND a.actor_email = %s") +
        " SELECT w.day, w.final_stage, w.oh_id, "
        "        u.name AS actor_name, u.role AS actor_role "
        " FROM winners w LEFT JOIN users u ON u.email = w.actor_email"
    )
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            email, err = _resolve_report_email(cur)
            if err:
                return err
            if not email:
                return jsonify({"error": "email is required"}), 400
            cur.execute(sql, (start_utc, end_utc, email))
            rows = cur.fetchall()
    finally:
        conn.close()

    days: dict = {}
    actor_name = None
    actor_role = None
    unique_oh_ids: set = set()
    for r in rows:
        actor_name = actor_name or r.get("actor_name")
        actor_role = actor_role or r.get("actor_role")
        d = r["day"]
        bucket = days.get(d)
        if bucket is None:
            bucket = {"day": d.isoformat(), "total": 0, "counts": {}}
            days[d] = bucket
        bucket["total"] += 1
        stage = r["final_stage"] or "(none)"
        bucket["counts"][stage] = bucket["counts"].get(stage, 0) + 1
        if r.get("oh_id"):
            unique_oh_ids.add(r["oh_id"])

    ordered = sorted(days.values(), key=lambda d: d["day"], reverse=True)
    return jsonify({
        "email": email,
        "actor_name": actor_name,
        "actor_role": actor_role,
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "unique_leads": len(unique_oh_ids),
        "days": ordered,
    })


@bp.get("/user-report/leads")
@require_auth("admin", "manager", "rm")
def user_report_leads():
    """Full lead detail for one user on one IST day. Powers the drill-down modal.

    Query: email (required), date=YYYY-MM-DD (required).
    Access: admin → any user; manager → themselves or one of their RMs;
    rm → only themselves.
    """
    date_str = (request.args.get("date") or "").strip()
    if not date_str:
        return jsonify({"error": "email and date are required"}), 400
    try:
        day_ist = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"error": "invalid date; expected YYYY-MM-DD"}), 400

    start_ist = datetime(day_ist.year, day_ist.month, day_ist.day, tzinfo=IST)
    end_ist = start_ist + timedelta(days=1)
    start_utc = start_ist.astimezone(timezone.utc)
    end_utc = end_ist.astimezone(timezone.utc)

    sql = (
        _WINNERS_CTE.format(extra_where="AND a.actor_email = %s") +
        " SELECT w.oh_id, w.from_stage, w.final_stage, w.last_change_at, "
        "        i.society, i.city, i.seller_name, "
        "        i.stage AS current_stage, i.stage_reason, "
        # Latest note authored ON this IST day (note_thread carries UTC
        # timestamps; the day's start/end UTC bounds delimit the IST calendar day).
        "        ( SELECT jsonb_build_object("
        "                   'body', n->>'body', 'author_name', n->>'author_name', "
        "                   'author_email', n->>'author_email', 'created_at', n->>'created_at') "
        "          FROM jsonb_array_elements(COALESCE(i.note_thread, '[]'::jsonb)) AS n "
        "          WHERE (n->>'created_at')::timestamptz >= %s "
        "            AND (n->>'created_at')::timestamptz <  %s "
        "          ORDER BY (n->>'created_at')::timestamptz DESC LIMIT 1 ) AS day_note "
        " FROM winners w LEFT JOIN inventory i ON i.oh_id = w.oh_id "
        " ORDER BY w.last_change_at DESC"
        # Safety cap — one user/day should never approach this, but a runaway
        # bulk action could. Fetch one extra row to detect truncation exactly.
        " LIMIT %s"
    )
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            email, err = _resolve_report_email(cur)
            if err:
                return err
            if not email:
                return jsonify({"error": "email and date are required"}), 400
            cur.execute(sql, (start_utc, end_utc, email, start_utc, end_utc, LEADS_LIMIT + 1))
            rows = cur.fetchall()
    finally:
        conn.close()
    capped = len(rows) > LEADS_LIMIT
    if capped:
        rows = rows[:LEADS_LIMIT]
    return jsonify({"email": email, "date": day_ist.isoformat(), "leads": rows, "capped": capped})
