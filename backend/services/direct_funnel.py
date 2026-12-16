"""Direct Inventory lead funnel & TAT — live port of the "Lead Funnel and TAT Analysis.html".

One row per lead that entered the dashboard since 1 Jul 2026, in the same shape the
HTML embedded. The browser does the period/city/grouping maths (frontend
src/analytics/direct.js), exactly like the report did.

Calls are inferred from activity_log (the auto-dialer log is near-empty):
- first_assigned: first move from empty/Unallocated to a named person; leads that
  never had such a move were assigned on arrival → created_at.
- first_touch: current RM's first stage change or note since their assignment.
- first_connect: current RM's first move to a connected stage, or a rejection
  reason that needs a conversation (not_interested / sold / future_prospect).
- cnr: current RM's 'call not received' marks since their assignment.
Calibrated against the 3 Dec 2026 snapshot (same lead count, deleted count,
assignment and CNR totals within drift).
"""
from __future__ import annotations

from .units import forms_by_lead

SINCE = "2026-07-01"

LEADS_SQL = """
WITH inv AS (
  SELECT i.oh_id, i.city, i.posting_date, i.created_at, i.assigned_at, i.stage, i.stage_reason,
         i.consider_deleted, i.assigned_rm_ids[1] AS rm_id, u.name AS rm_name
  FROM inventory i LEFT JOIN users u ON u.id = i.assigned_rm_ids[1]
  WHERE i.created_at >= %(since)s AND i.oh_id IS NOT NULL
),
agg AS (
  SELECT a.entity_id,
    min(a.created_at) FILTER (WHERE a.field = 'assigned_rm_ids' AND a.before_value IN ('[]', '[Unallocated]')
                                AND a.after_value NOT IN ('[]', '[Unallocated]')) AS first_real_assign,
    min(a.created_at) FILTER (WHERE a.actor_user_id = inv.rm_id AND a.created_at >= inv.assigned_at
                                AND a.action IN ('stage_change', 'bulk_stage_change', 'note_added')) AS first_touch,
    min(a.created_at) FILTER (WHERE a.actor_user_id = inv.rm_id AND a.created_at >= inv.assigned_at
      AND ((a.field = 'stage' AND a.after_value IN ('qualified', 'follow_up', 'pipeline', 'visit_scheduled',
              'visit_cancelled', 'token_to_ama', 'onboarded', 'rejected_post_visit', 'cancelled_post_token'))
        OR (a.field = 'stage_reason' AND a.after_value IN ('not_interested', 'sold', 'future_prospect')))) AS first_connect,
    count(*) FILTER (WHERE a.field = 'stage' AND a.after_value = 'call_not_received'
                       AND a.actor_user_id = inv.rm_id AND a.created_at >= inv.assigned_at) AS cnr,
    bool_or(a.action = 'visit_scheduled') AS has_visit
  FROM activity_log a JOIN inv ON inv.oh_id = a.entity_id
  WHERE a.entity_type = 'inventory' AND a.created_at >= %(since)s
  GROUP BY a.entity_id
)
SELECT inv.oh_id, inv.city, inv.posting_date, inv.created_at AS created,
  COALESCE(agg.first_real_assign, inv.created_at) AS first_assigned,
  inv.assigned_at, COALESCE(inv.rm_name, 'Unallocated') AS rm, agg.first_touch, agg.first_connect,
  COALESCE(agg.cnr, 0) AS cnr, inv.stage, inv.stage_reason,
  COALESCE(agg.has_visit, FALSE) AS has_visit
FROM inv LEFT JOIN agg ON agg.entity_id = inv.oh_id
WHERE NOT inv.consider_deleted
"""


def add_forms(leads: list[dict], records: list[dict]) -> list[dict]:
    """`visited`: did Forms record the visit (None = no Forms record, so the stage decides). `cancelled`: the token was refunded
    and nothing else is live; Direct still shows these as pipeline. Test leads drop out."""
    real, forms = {r["ref"] for r in records if r["kind"] == "D"}, forms_by_lead(records)
    out = []
    for l in leads:
        if l["oh_id"] in real:
            f = forms.get(l["oh_id"])
            out.append({**{k: v for k, v in l.items() if k != "oh_id"}, "visited": f and f["visited"], "cancelled": bool(f) and f["cancelled"] and not f["live"]})
    return out


def extract(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(LEADS_SQL, {"since": SINCE})
        return cur.fetchall()
