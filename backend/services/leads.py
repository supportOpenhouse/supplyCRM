"""The Leads page: one row per Direct or CP lead, in the lead stages of the Supply OS prototype (docs/leads-section-plan.md).

Built from the merged flats api/units.py already holds (services/units.py reads the portals). Read-only here: each portal keeps
its own stage rules, and this page only names its stages the same way.
"""
from __future__ import annotations

from datetime import datetime, timezone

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


def newest_first(x: dict):
    return x["created"] or datetime.min.replace(tzinfo=timezone.utc)
