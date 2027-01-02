"""The Leads page: one row per Direct or CP lead, in the lead stages of the Supply OS prototype (docs/leads-section-plan.md).

Built from the merged flats api/units.py already holds (services/units.py reads the portals). Read-only here: each portal keeps
its own stage rules, and this page only names its stages the same way.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

# Lead stages, in funnel order: (key, label)
STAGES = (("lead", "Lead"), ("active", "Active lead"), ("qualified", "Qualified"), ("cnr", "Call not received"),
          ("follow_up", "Follow up"), ("visit_scheduled", "Visit scheduled"), ("post_visit", "Post visit"),
          ("rejected", "Rejected"), ("visit_cancelled", "Visit cancelled"))
LABEL = dict(STAGES)

DIRECT = {
    "lead": "lead", "active": "active", "qualified": "qualified", "call_not_received": "cnr", "follow_up": "follow_up",
    "visit_scheduled": "visit_scheduled", "visit_cancelled": "visit_cancelled",
    "visit_completed": "post_visit", "offer_given": "post_visit", "pipeline": "post_visit", "token_to_ama": "post_visit", "onboarded": "post_visit",
    "rejected": "rejected", "rejected_post_visit": "rejected", "cancelled_post_token": "rejected", "unreachable": "rejected",
}
# CP submissions have no Active, Call not received or Follow up (plan D1).
CP = {
    "Submitted": "lead", "Unapproved": "lead", "Visit Requested": "qualified", "Visit Scheduled": "visit_scheduled",
    "Visit Completed": "post_visit", "Offer": "post_visit", "Closure": "post_visit",
    "Rejected": "rejected", "Price Rejected": "rejected", "Visit Cancelled": "visit_cancelled",
}
SOURCE = {"scraper": "Scraper", "manual": "Direct", "ai_call": "AI call", "meta": "Meta"}


def stage_of(r: dict) -> str:
    """A portal record's lead stage. Anything the maps don't know counts as rejected (closed)."""
    return (DIRECT if r["kind"] == "D" else CP).get(r.get("raw_stage") or "", "rejected")


def source_of(r: dict) -> str:
    return "CP" if r["kind"] == "C" else SOURCE.get(r.get("source") or "", "Direct")


def row(r: dict, u: dict) -> dict:
    """One lead as the table shows it. Price and society facts come from its flat (u)."""
    ask, oh = r.get("ask"), u.get("oh_price")
    others = sorted({x["ref"] for x in u["records"] if x["kind"] in "DC" and x is not r})
    return {
        "ref": r["ref"], "kind": r["kind"], "unit_id": u["id"], "source": source_of(r), "cp_name": r.get("cp_name"), "cp_code": r.get("cp_code"),
        "city": u["city"], "society": u["society"], "micro_market": u.get("micro_market"), "tier": u.get("tier"),
        "tower": r["tower"] or u["tower"], "unit": r["unit"] or u["unit"], "bhk": r["bhk"] or u["bhk"], "floor": r["floor"] or u["floor"],
        "area": r["area"] or u["area"], "ask": ask, "oh_price": oh,
        "variation": round((ask - oh) / oh * 100, 1) if ask and oh else None,
        "stage": stage_of(r), "portal_stage": r.get("raw_stage"), "reason": r.get("raw_reason"),
        "follow_up": r.get("follow_up"), "seller": r.get("seller"), "rm": (r.get("owner") or "").strip() or "Unallocated",
        "created": r.get("at"), "stage_at": r.get("stage_at"), "also": others,
        "visit_date": u.get("visit_date") if stage_of(r) == "visit_scheduled" else None,
    }


def leads(units: list[dict]) -> list[tuple[dict, dict]]:
    """Every Direct and CP record of these flats, with its flat. Test records are already gone (units.without_tests)."""
    return [(r, u) for u in units for r in u["records"] if r["kind"] in "DC"]


def matches(x: dict, q: str) -> bool:
    hay = " ".join(str(x.get(k) or "") for k in ("ref", "society", "city", "seller", "rm", "cp_name", "micro_market", "source"))
    return q in f"{hay} {x['tower'] or ''}-{x['unit'] or ''} {LABEL[x['stage']]}".lower()


def ist_day(v) -> date:
    """The IST calendar day of a timestamp, a date, or an ISO string of either."""
    if isinstance(v, str):
        v = datetime.fromisoformat(v) if "T" in v or " " in v else date.fromisoformat(v[:10])
    if isinstance(v, datetime):
        return (v if v.tzinfo else v.replace(tzinfo=timezone.utc)).astimezone(IST).date()
    return v


def newest_first(x: dict):
    return x["created"] or datetime.min.replace(tzinfo=timezone.utc)


# ── saving (step 2) ───────────────────────────────────────────────────
# What the Leads page writes, and where:
#   Direct lead: stage / follow-up on `inventory` and comments on its note_thread, logged in Direct's activity_log as Direct's own
#                PATCH and notes endpoints log them (direct/api/inventory/records.py), so Direct's reports and timeline count them.
#   CP lead:     status on `submissions` (CP write DB) with a submission_events row, comments as CP's own 'comment' events.
#   Both:        qualification answers and logged calls are rows in Direct's activity_log under entity_type 'supplycrm_lead'
#                (no new table, no migration; Direct's own screens and counts only read entity_type 'inventory').

QUESTIONS = {
    "ask": None,
    "loc": ("In the property", "Same city", "Other city", "NRI"),
    "urg": ("Immediate · within 30 days", "1–3 months", "3–6 months", "Just exploring"),
    "occ": ("Self-occupied", "Tenant", "Vacant"),
    "loan": ("No loan", "Loan · closure needed"),
    "why": ("Upgrading", "Relocating", "Investment exit", "Financial need", "Other"),
}
LOG_ENTITY = "supplycrm_lead"

# Lead stages a person may pick on this page, per portal (visits are booked and closed in their own flows).
DIRECT_PICK = {"lead": "lead", "active": "active", "qualified": "qualified", "cnr": "call_not_received", "follow_up": "follow_up", "rejected": "rejected"}
CP_PICK = {"lead": "Submitted", "qualified": "Visit Requested", "rejected": "Rejected"}
# Reject reasons: Direct's (direct/api/inventory/_common.py VALID_REJECT_REASONS); CP takes free text as status_reason.
REJECT_REASONS = {"not_interested": "Not interested", "future_prospect": "Future prospect", "sold": "Sold elsewhere", "oh_rejected": "Rejected by Openhouse",
                  "broker_listing": "Broker listing", "invalid_duplicate": "Duplicate", "number_not_found": "Number not found", "invalid_number": "Invalid number",
                  "ground_floor": "Ground floor", "listing_removed": "Listing removed"}
# A logged call's outcome → the stage it moves the lead to (None = stays)
CALL_OUTCOMES = {"active": ("Connected · interested", "active"), "follow_up": ("Connected · call back later", "follow_up"),
                 "cnr": ("Not connected / ringing", "cnr"), "rejected": ("Not interested", "rejected"), "other": ("Connected · no change", None)}


def clean_answers(given: dict) -> dict:
    """The six answers as stored: ask a number in lakhs (or None), the rest one of their options or None. Raises ValueError."""
    out = {}
    for k, opts in QUESTIONS.items():
        v = given.get(k)
        if v in (None, ""):
            out[k] = None
        elif opts is None:
            try:
                out[k] = round(float(v), 2)
            except (TypeError, ValueError):
                raise ValueError("Asking price must be a number in lakhs") from None
            if not 0 < out[k] < 100000:
                raise ValueError("Asking price must be in lakhs, e.g. 180 for ₹1.80 Cr")
        elif v in opts:
            out[k] = v
        else:
            raise ValueError(f"Unknown answer for {k}: {v}")
    return out


def answered(answers: dict | None) -> int:
    return sum(1 for v in (answers or {}).values() if v not in (None, ""))
