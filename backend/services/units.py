"""One row per flat, merged from the three places a flat can live (all read-only):

  D  Direct app DB   `inventory`    any Direct lead (crawled, AI call, Meta, manual)
  C  CP app DB       `submissions`  a channel partner's submission
  F  Properties DB   `properties`   the Forms record, created when a visit is booked

People can also say two flats are the same, or teach a tower spelling, on Match review
(services/matches.py finds the pairs, services/decisions.py stores the answers).

Records are the same flat when they share city + society + tower + unit, or when the Forms
record's lead_id names the lead it was booked from. A record without tower and unit stays
on its own (`partial`): CP seller phones are all '-', so there is nothing else to match on.

Stage rules
- Once a flat has a Forms record, that record decides everything from the visit onwards.
  The portals' own visit/offer/closure stages are copies of it and are ignored.
- A portal record still counts while it is before a visit (a lead put back to Qualified
  after a cancelled visit is open again).
- The flat shows the furthest OPEN stage of its records. With none open, the latest closed
  record decides: 'future' (price / future prospect) or 'lost'.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone

import requests

from .. import config
from ..db import get_conn, get_cp_conn, get_props_conn
from . import decisions

IST = timezone(timedelta(hours=5, minutes=30))
STAGES = ("New", "Contacted", "Qualified", "Visit scheduled", "Visit done", "Negotiation", "Token", "AMA", "Handover", "Listed")
RANK = {s: i for i, s in enumerate(STAGES)}
FUTURE, LOST = "Future prospect", "Lost"
PRE_VISIT = RANK["Qualified"]
OH_AREA_TOLERANCE = 50       # sqft. OH price = Direct's rule: same society, same BHK, nearest priced area within this
ASK_CONFLICT = 0.10          # asks further apart than this are flagged
ASK_WINDOW = timedelta(days=90)
MIN_FORMS_ASK = 1_000_000     # a Forms ask under ₹10 L is a typing slip ('1' for 1 Cr): use the lead's ask instead

# Closure Tracker status (see tracker_status) → (stage, detail)
FORMS_STAGE = {
    "Visit Scheduled": ("Visit scheduled", None), "Visit Completed": ("Visit done", None),
    "Negotiation": ("Negotiation", None), "Followup": ("Negotiation", "Follow-up"),
    "Token Requested": ("Token", "Token requested"), "Token Transferred": ("Token", "Token paid"),
    "AMA Req": ("AMA", "AMA requested"), "AMA Signed": ("AMA", "AMA signed"),
    "Key Handover": ("Handover", None), "Listed": ("Listed", None),
    "Future Prospect": (FUTURE, None), "Price High": (FUTURE, "Price high"),
}
DIRECT_STAGE = {
    "lead": ("New", None), "active": ("Contacted", None), "call_not_received": ("Contacted", "Call not received"),
    "qualified": ("Qualified", None), "follow_up": ("Qualified", "Follow-up"),
    "visit_scheduled": ("Visit scheduled", None), "visit_completed": ("Visit done", None),
    "pipeline": ("Negotiation", None), "offer_given": ("Negotiation", None),
    "token_to_ama": ("Token", "Token to AMA"), "onboarded": ("Handover", "Onboarded"),
}
CP_STAGE = {
    "Submitted": ("New", None), "Unapproved": ("New", "Needs approval"), "Visit Requested": ("Qualified", "Visit requested"),
    "Visit Scheduled": ("Visit scheduled", None), "Visit Completed": ("Visit done", None), "Offer": ("Negotiation", None),
    "Price Rejected": (FUTURE, None),
}
DUP_REASONS = {"Duplicacy", "Duplicate Rejected"}

DIRECT_SQL = """
SELECT i.oh_id, i.city, i.society, i.tower, i.unit_no, i.bedrooms, i.area_sqft, i.floor, i.price, i.seller_name,
       i.seller_phone, i.stage, i.stage_reason, i.lead_source, i.follow_up_at, i.created_at, i.assigned_rm_ids, u.name AS owner, s.at AS stage_at
FROM inventory i
LEFT JOIN users u ON u.id = i.assigned_rm_ids[1]
LEFT JOIN (SELECT entity_id, max(created_at) AS at FROM activity_log
           WHERE entity_type = 'inventory' AND field = 'stage' GROUP BY 1) s ON s.entity_id = i.oh_id
WHERE NOT i.consider_deleted AND i.oh_id IS NOT NULL"""
PRICE_SQL = "SELECT city, society, bhk, area_sqft, acq_price, price FROM oh_pricing WHERE acq_price IS NOT NULL AND area_sqft IS NOT NULL"
CP_SQL = """
SELECT s.id, s.public_id, COALESCE(s.city, ci.name) AS city, COALESCE(NULLIF(s.society, ''), s.society_name) AS society,
       s.tower, s.unit_no, s.bhk, s.sqft, s.floor, s.asking_price, s.status, s.status_reason, s.submitted_at, s.occupancy_status,
       cp.cp_code, cp.name AS cp_name, cp.phone AS cp_phone, COALESCE(s.listing_rm_id, cp.rm_id) AS rm_id, r.name AS owner, e.at AS stage_at
FROM submissions s
JOIN channel_partners cp ON cp.id = s.cp_id
LEFT JOIN cities ci ON ci.id = s.city_id
LEFT JOIN rms r ON r.id = COALESCE(s.listing_rm_id, cp.rm_id)
LEFT JOIN (SELECT submission_id, max(created_at) AS at FROM submission_events
           WHERE to_status IS NOT NULL GROUP BY 1) e ON e.submission_id = s.id
WHERE s.deleted_at IS NULL"""
FORMS_SQL = """
SELECT p.uid, p.lead_id, p.source, p.city, p.society_name AS society, p.tower_no AS tower, p.unit_no, p.configuration,
       p.area_sqft, p.floor, p.demand_price, p.offer_price, p.guaranteed_sale_price, p.contact_no, p.owner_broker_name, p.assigned_by, p.field_exec,
       p.is_high_priority, p.direct_demand_priority, p.pricing_comments, p.pricing_comments_at, p.supply_dash_brokerage, p.property_score, p.price_score,
       p.schedule_date, p.schedule_time, p.followup_dates, p.created_at, p.schedule_submitted_at, p.visit_submitted_at,
       p.token_submitted_at, p.token_deal_submitted_at, p.ama_submitted_at, p.pending_request_submitted_at, p.cp_bill_submitted_at,
       p.final_submitted_at, p.listing_submitted_at, p.status_override, p.status_override_at, p.is_dead, p.is_token_refunded, p.poc_comments_at,
       p.token_approval, p.visit_date_history, p.cancel_reason, p.token_request_email_sent, p.ama_date, COALESCE(p.signed_ama_url, '') <> '' AS ama_uploaded,
       p.locality, p.first_name, p.last_name, p.cp_name, p.exit_facing, p.balcony_details, NULL AS balcony_view, p.key_handover_date, p.token_remarks,
       p.token_approval_by, p.token_approval_at,
       l.visit_first, l.token_mailed
FROM properties p
LEFT JOIN (SELECT uid, min(created_at) FILTER (WHERE action <> 'email_token_request') AT TIME ZONE 'Asia/Kolkata' AS visit_first,
                  min(created_at) FILTER (WHERE action = 'email_token_request') AT TIME ZONE 'Asia/Kolkata' AS token_mailed
           FROM activity_logs WHERE action IN ('visit_submitted', 'visit_resubmitted', 'email_token_request') GROUP BY uid) l USING (uid)
WHERE p.replicated IS NOT TRUE"""
LEGACY_EDITS_SQL = "SELECT uid, field, value, updated_at FROM legacy_edits"
SOCIETY_SQL = "SELECT city, society_name, micro_market, category, locality, possession_year, affordable FROM master_societies"


# ── normalising ──────────────────────────────────────────────────────

_BLANK = {"", "na", "none", "null", "nil", "unknown", "x", "xx", "xxx", "0", "00", "000"}


def norm(v) -> str:
    return re.sub(r"[^a-z0-9]", "", str(v or "").lower())


def clean(v) -> str:
    """Display value, or '' for placeholders such as '-', 'NA' and '0'."""
    s = str(v or "").strip()
    return "" if norm(s) in _BLANK else s


def bucket(city) -> str:
    """Noida and Greater Noida are one market: the portals file the same society under either."""
    return "Noida" if "noida" in (city or "").lower() else (city or "").strip().title()


def tower_token(v) -> str:
    return re.sub(r"^(tower|block)(?=.)", "", norm(clean(v)))


def unit_key(city, society, tower, unit, aliases: dict | None = None):
    """(city, society, tower, unit) or None when tower or unit is missing."""
    t, u = tower_token(tower), norm(clean(unit))
    if aliases:
        t = aliases.get((bucket(city), norm(society), t), t)
    if t and not t.isdigit() and u.startswith(t) and u[len(t):].isdigit():
        u = u[len(t):]                      # unit typed as 'A404' in tower A
    t, u = t.lstrip("0"), u.lstrip("0")
    return (bucket(city), norm(society), t, u) if t and u and norm(society) else None


def phone10(v) -> str:
    d = re.sub(r"\D", "", str(v or ""))
    return d[-10:] if len(d) >= 10 else ""


def rupees(lakhs):
    """Forms keeps prices in lakhs; a few rows were typed in rupees."""
    m = re.match(r"\s*(\d+(?:\.\d+)?)", str(lakhs if lakhs is not None else ""))
    v = float(m.group(1)) if m else 0
    return None if v <= 0 else round(v) if v >= 100_000 else round(v * 100_000)


def bhk(v) -> str | None:
    m = re.search(r"\d+(?:\.\d+)?", str(v if v is not None else ""))
    return f"{float(m.group()):g}" if m and float(m.group()) else None


def aware(v):
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    return datetime.combine(v, time(), IST) if isinstance(v, date) else None


# ── the Closure Tracker's status ─────────────────────────────────────

_AUTO = (("listing_submitted_at", "Listed"), ("final_submitted_at", "Key Handover"), ("cp_bill_submitted_at", "AMA Signed"),
         ("pending_request_submitted_at", "AMA Signed"), ("ama_submitted_at", "AMA Req"), ("token_deal_submitted_at", "Token Transferred"),
         ("token_submitted_at", "Token Requested"), ("visit_submitted_at", "Visit Completed"), ("schedule_submitted_at", "Visit Scheduled"))
_STATUS_RANK = {"Visit Scheduled": 1, "Visit Completed": 2, "Followup": 3, "Future Prospect": 3, "Price High": 3, "Negotiation": 4, "Token Requested": 5,
                "Token Transferred": 6, "AMA Req": 7, "AMA Signed": 9, "Key Handover": 10, "Listed": 11}
_TERMINAL = {"Dead - Legal", "Dead - Sold", "Dead - Not Interested", "Duplicacy", "OH Rejected", "Seller Rejected"}


def tracker_status(r) -> str:
    """What the Closure Tracker shows (getStatus in its public/helpers.js). Not cp_inventory_status: that copy lets an old
    'Negotiation' label win over a refunded token, and keeps a visit cancelled after someone revived the lead."""
    manual = r["status_override"] or ""
    if r["is_dead"] and not _revived(r, manual):
        return "Visit Cancelled"
    if r["is_token_refunded"] or manual == "Cancelled Post Token":
        return "Cancelled Post Token"
    auto = next((name for col, name in _AUTO if r[col]), "")
    return manual if manual in _TERMINAL or manual and _STATUS_RANK.get(manual, 0) >= _STATUS_RANK.get(auto, 0) else auto


def _revived(r, manual: str) -> bool:
    """A status picked by hand after the visit was cancelled puts the lead back in play."""
    if not manual or not r["status_override_at"]:
        return False
    try:
        cancelled = datetime.fromisoformat(str((r["visit_date_history"] or {}).get("cancelled_on") or "").replace("Z", "+00:00"))
    except ValueError:
        return True
    return aware(r["status_override_at"]) > aware(cancelled)


def current_follow_up(history):
    """The latest entry of followup_dates; an entry with a blank date clears it."""
    last = history[-1].get("date") if isinstance(history, list) and history else None
    try:
        return date.fromisoformat(str(last)[:10]) if last else None
    except ValueError:
        return None


_STATUS_AT = {"Listed": ("listing_submitted_at",), "Key Handover": ("final_submitted_at",), "AMA Signed": ("cp_bill_submitted_at", "pending_request_submitted_at"),
              "AMA Req": ("ama_submitted_at",), "Token Transferred": ("token_deal_submitted_at",), "Token Requested": ("token_submitted_at",),
              "Visit Completed": ("visit_submitted_at",), "Visit Scheduled": ("schedule_submitted_at",)}


def _when(v):
    """A timestamp as the Tracker reads it (new Date(v)): datetimes as they are, an ISO string parsed, anything else None."""
    if isinstance(v, str):
        try:
            return aware(datetime.fromisoformat(v.strip().replace("Z", "+00:00")))
        except ValueError:
            return None
    return aware(v)


def status_at(r, status: str):
    """The date under the status in the Tracker's table (getStatusTimestamp)."""
    if status and r["status_override"] == status and r["status_override_at"]:
        return _when(r["status_override_at"])
    if status == "Visit Cancelled":
        return _when((r["visit_date_history"] or {}).get("cancelled_on") or r["status_override_at"])
    cols = _STATUS_AT.get(status)
    return _when(next((r[c] for c in cols if r[c]), None) if cols else r["status_override_at"])


def token_bucket(r) -> str:
    """The Token Requested sub-tab (tokenApprovalBucket): approved / not_approved / pending, or '' when nobody can decide yet."""
    if not r["token_submitted_at"] or not r["token_approval"] and r["token_request_email_sent"] is not True:
        return ""
    return r["token_approval"] or "pending"


def tracker_row(r, status: str) -> dict:
    """The Forms record as one row of the Tracker's table: its own values, as stored (api/properties.js transformRow)."""
    history = r["followup_dates"] if isinstance(r["followup_dates"], list) else []
    balconies = r["balcony_details"] if isinstance(r["balcony_details"], list) else []
    views = ", ".join(dict.fromkeys(str(b.get("view") or "") for b in balconies if isinstance(b, dict)))
    return {
        "uid": r["uid"], "lead_id": r["lead_id"], "date_added": _when(r["schedule_submitted_at"]), "created_at": aware(r["created_at"]),
        "society": r["society"], "city": r["city"], "locality": r["locality"], "tower": r["tower"], "unit": r["unit_no"], "config": r["configuration"],
        "ask": r["demand_price"], "area": r["area_sqft"], "floor": r["floor"], "source": r["source"], "cp_name": r["cp_name"],
        "channel": "CP" if r["source"] == "CP" else "Direct",
        "seller": " ".join(x for x in (r["first_name"], r["last_name"]) if x) or r["owner_broker_name"], "phone": r["contact_no"],
        "status_at": status_at(r, status), "token": token_bucket(r), "token_approval": r["token_approval"], "token_by": r["token_approval_by"],
        "token_at": _when(r["token_approval_at"]), "token_mail_sent": r["token_request_email_sent"] is True, "token_submitted": bool(r["token_submitted_at"]),
        "visit_history": r["visit_date_history"] if isinstance(r["visit_date_history"], dict) else None,
        "exit_facing": r["exit_facing"], "balcony_view": views or r["balcony_view"], "poc": (r["assigned_by"] or "").strip(), "field_exec": r["field_exec"],
        "followup": str(history[-1].get("date") or "") if history and isinstance(history[-1], dict) else "",
        "followups": [{"date": e.get("date"), "set_at": e.get("set_at")} for e in history if isinstance(e, dict)],
        "offer_price": r["offer_price"], "brokerage": r["supply_dash_brokerage"], "key_handover": r["key_handover_date"], "remarks": r["token_remarks"],
        "pricing_comments": r["pricing_comments"], "pricing_comments_at": _when(r["pricing_comments_at"]),
        "property_score": r["property_score"], "price_score": r["price_score"],
        "starred": bool(r["is_high_priority"]), "priority": bool(r["direct_demand_priority"]),
    }


# ── the three record shapes → one ────────────────────────────────────

def _forms_stage_at(r, stage, status):
    at = {"Visit scheduled": r["schedule_submitted_at"], "Visit done": r["visit_first"] or r["visit_submitted_at"],
          "Token": r["token_deal_submitted_at"] if status == "Token Transferred" else r["token_mailed"] or r["token_submitted_at"],
          "AMA": r["pending_request_submitted_at"] or r["cp_bill_submitted_at"] if status == "AMA Signed" else r["ama_submitted_at"],
          "Handover": r["final_submitted_at"], "Listed": r["listing_submitted_at"]}.get(stage)
    return aware(at or r["status_override_at"] or r["created_at"])


def from_direct(r) -> dict:
    stage, detail = DIRECT_STAGE.get(r["stage"], (LOST, None))
    reason = (r["stage_reason"] or r["stage"] or "").replace("_", " ")
    if stage == LOST:
        stage, detail = (FUTURE, None) if r["stage_reason"] == "future_prospect" else (LOST, reason.capitalize())
    return {"kind": "D", "ref": r["oh_id"], "lead_id": None, "city": r["city"], "society": r["society"],
            "tower": clean(r["tower"]), "unit": clean(r["unit_no"]), "bhk": bhk(r["bedrooms"]), "area": r["area_sqft"],
            "floor": clean(r["floor"]), "ask": r["price"], "offer": None, "stage": stage, "detail": detail,
            "stage_at": aware(r["stage_at"] or r["created_at"]), "at": aware(r["created_at"]),
            "owner": r["owner"], "channel": "Direct", "assigned_rm_ids": r["assigned_rm_ids"],
            # Direct fills this date on every lead; only these two stages are follow-ups.
            "follow_up": r["follow_up_at"] if r["stage"] in ("call_not_received", "follow_up") else None,
            "seller": r["seller_name"], "phone": phone10(r["seller_phone"]), "dup": r["stage_reason"] == "invalid_duplicate",
            # the portal's own stage and source, for the Leads page (api/leads.py)
            "raw_stage": r["stage"], "raw_reason": r["stage_reason"], "source": r.get("lead_source")}


def from_cp(r) -> dict:
    if r["status"] == "Closure":
        stage, detail = FORMS_STAGE.get(r["status_reason"], ("Token", None))
    else:
        stage, detail = CP_STAGE.get(r["status"], (LOST, r["status_reason"] or r["status"]))
    return {"kind": "C", "ref": r["public_id"] or f"S{r['id']}", "lead_id": None, "sub_id": r["id"], "city": r["city"],
            "society": r["society"], "tower": clean(r["tower"]), "unit": clean(r["unit_no"]), "bhk": bhk(r["bhk"]),
            "area": r["sqft"], "floor": clean(r["floor"]), "ask": r["asking_price"], "offer": None, "stage": stage,
            "detail": detail, "stage_at": aware(r["stage_at"] or r["submitted_at"]), "at": aware(r["submitted_at"]),
            "owner": r["owner"], "rm_id": r["rm_id"], "follow_up": None, "channel": "CP", "cp_code": r["cp_code"], "cp_name": r["cp_name"],
            "cp_phone": phone10(r["cp_phone"]), "occupancy": r["occupancy_status"], "seller": None, "phone": "",
            "dup": r["status"] == "Rejected" and r["status_reason"] in DUP_REASONS, "raw_stage": r["status"], "raw_reason": r["status_reason"]}


def from_forms(r) -> dict:
    status = tracker_status(r)
    # Forms stamps its dates again on every re-submission, so what counts is the first time, from its log.
    # A token is requested when the mail goes out; an AMA is signed on the AMA's own date (both as Transaction Management counts them).
    done = r["visit_submitted_at"] and (r["visit_first"] or r["visit_submitted_at"])
    token = r["token_mailed"] or (r["token_submitted_at"] if r["token_request_email_sent"] else None)
    # The POC writing a comment on or after the follow-up day clears it.
    follow, commented = current_follow_up(r["followup_dates"]), aware(r["poc_comments_at"])
    if follow and commented and commented.astimezone(IST).date() >= follow:
        follow = None
    stage, detail = FORMS_STAGE.get(status, (LOST, status or None))
    tk = tracker_row(r, status)
    if status == "Token Requested":
        detail = {"approved": "Token approved", "not_approved": "Token not approved"}.get(r["token_approval"], "Approval pending")
    return {"kind": "F", "ref": r["uid"], "lead_id": r["lead_id"], "city": r["city"], "society": r["society"],
            "tower": clean(r["tower"]), "unit": clean(r["unit_no"]), "bhk": bhk(r["configuration"]), "area": r["area_sqft"],
            "floor": clean(r["floor"]), "ask": ask if (ask := rupees(r["demand_price"]) or 0) >= MIN_FORMS_ASK else None, "offer": rupees(r["offer_price"]),
            "stage": stage, "detail": detail, "stage_at": _forms_stage_at(r, stage, status), "at": aware(r["created_at"]),
            "owner": r["assigned_by"], "follow_up": follow,
            "channel": tk["channel"], "seller": r["owner_broker_name"], "phone": phone10(r["contact_no"]),
            "visit_date": r["schedule_date"], "visit_time": r["schedule_time"],
            "field_exec": (r["field_exec"] or "").strip() or None, "booked_at": aware(r["schedule_submitted_at"]),
            "done_at": aware(done), "submitted_at": aware(r["visit_submitted_at"]), "token_at": aware(token), "paid_at": aware(r["token_deal_submitted_at"]), "status": status,
            "signed_at": aware(r["ama_date"]) if r["ama_uploaded"] else None, "sale_price": rupees(r["guaranteed_sale_price"]),
            "moved": len((r["visit_date_history"] or {}).get("reschedules") or []),
            "cancelled_on": (r["visit_date_history"] or {}).get("cancelled_on") or None, "cancel_reason": r["cancel_reason"], "dup": status == "Duplicacy",
            "is_high_priority": bool(r["is_high_priority"]), "direct_demand_priority": bool(r["direct_demand_priority"]), "pricing_comments": r["pricing_comments"], "pricing_comments_at": aware(r["pricing_comments_at"]),
            "offer_price": r["offer_price"], "supply_dash_brokerage": r["supply_dash_brokerage"], "property_score": r["property_score"],
            "price_score": r["price_score"], "legacy": False, "tk": tk}


# ── LEGACY-* rows: the old sheet's flats, as the Tracker shows them (spec §7) ──

# legacy_edits.field → the sheet row's key (the Tracker's FIELD_TO_KEY), and the fields whose updated_at is a timestamp there
FIELD_TO_KEY = {
    "status_override": "statusOverride", "offer_price": "offerPrice", "property_score": "propertyScore", "price_score": "priceScore",
    "supply_dash_brokerage": "supplyDashBrokerage", "pricing_comments": "pricingComments", "society_name": "society", "locality": "locality",
    "tower_no": "towerNo", "unit_no": "unitNo", "configuration": "configuration", "demand_price": "demandPrice", "area_sqft": "areaSqft",
    "floor": "floor", "source": "source", "exit_facing": "exitFacing", "first_name": "ownerName", "contact_no": "contactNo",
    "assigned_by": "assignedBy", "field_exec": "fieldExec", "bathrooms": "bathrooms", "balconies": "balconies", "parking": "parking",
    "furnishing": "furnishing", "registry_status": "registryStatus", "occupancy_status": "occupancyStatus", "video_link": "videoLink",
    "guaranteed_sale_price": "guaranteedSalePrice", "performance_guarantee": "performanceGuarantee", "initial_period": "initialPeriod",
    "grace_period": "gracePeriod", "outstanding_loan": "outstandingLoan", "bank_name_loan": "bankNameLoan",
    "exit_compass_image": "exitCompassImage", "balcony_details": "balconyDetails", "followup_dates": "followupDates",
    "is_high_priority": "isHighPriority"}
COMMENT_TS_MAP = {"poc_comments": "pocCommentsAt", "rahool_comments": "rahoolCommentsAt", "prashant_comments": "prashantCommentsAt",
                  "manager_comments": "managerCommentsAt", "pricing_comments": "pricingCommentsAt", "status_override": "statusOverrideAt"}
_camel = lambda col: re.sub(r"_(\w)", lambda m: m.group(1).upper(), col)
# FORMS_SQL column → sheet key; every other column is None for a legacy row
LEGACY_COLS = {**{c: _camel(c) for c in ("uid", "source", "city", "society", "configuration", "floor", "demand_price", "offer_price",
                                         "guaranteed_sale_price", "contact_no", "assigned_by", "field_exec", "schedule_date",
                                         "followup_dates", "status_override", "status_override_at", "poc_comments_at", "is_high_priority", "pricing_comments",
                                         "pricing_comments_at", "supply_dash_brokerage", "property_score", "price_score", "locality", "cp_name",
                                         "exit_facing", "balcony_details", "balcony_view", "token_remarks")},
               **{c: _camel(c) for c, _ in _AUTO}, "lead_id": "leadId", "tower": "towerNo", "unit_no": "unitNo",
               "owner_broker_name": "ownerName", "key_handover_date": "keysHandoverDate"}


def legacy_sheet() -> list[dict]:
    """The sheet's rows (a JSON array), or [] with no LEGACY_SHEET_URL. Any error fails the load."""
    if not config.LEGACY_SHEET_URL:
        return []
    res = requests.get(config.LEGACY_SHEET_URL, timeout=20)
    res.raise_for_status()
    return res.json()


def from_legacy(row: dict, edits: list[dict]) -> dict:
    """A sheet row with its legacy_edits applied (as the Tracker does), as a Forms record with legacy=True."""
    row = dict(row)
    for e in edits:
        key = FIELD_TO_KEY.get(e["field"])
        if key in ("balconyDetails", "followupDates"):
            try:
                row[key] = json.loads(e["value"])
            except ValueError:      # the Tracker shows a bad array as empty
                row[key] = []
        elif key == "isHighPriority":
            row[key] = e["value"] == "true"
        elif key:
            row[key] = e["value"]
        if e["field"] in COMMENT_TS_MAP and e["updated_at"]:
            row[COMMENT_TS_MAP[e["field"]]] = e["updated_at"]
    forms = defaultdict(lambda: None, {col: row.get(key) or None for col, key in LEGACY_COLS.items()})
    area = re.match(r"\s*(\d+(?:\.\d+)?)", str(row.get("areaSqft") or ""))
    forms["area_sqft"] = float(area.group(1)) if area else None
    return {**from_forms(forms), "legacy": True}


def legacy_records(sheet: list[dict], edits: list[dict]) -> list[dict]:
    by_uid = defaultdict(list)
    for e in edits:
        by_uid[e["uid"]].append(e)
    return [from_legacy(r, by_uid[r["uid"]]) for r in sheet]


def linked_source(visit: dict | None, recs: list[dict]) -> dict | None:
    """The one source the flat's current Forms record was booked from (its lead_id), or None before a visit.
    `ref` is None when Forms holds no lead_id, or one that matches no Direct lead or CP submission."""
    if not visit:
        return None
    src = next((r for r in recs if r["kind"] != "F" and r["ref"] == visit["lead_id"]), None)
    return {"visit": visit["ref"], "ref": src and src["ref"], "kind": src and src["channel"], "cp_code": src and src.get("cp_code")}


def without_tests(records: list[dict]) -> list[dict]:
    """Drop the records we make when testing the portals: tower or unit 'Test…', lead ID 'test', the 'Test …' RM,
    and any Forms record booked from one of those."""
    is_test = lambda r: any(str(r[k] or "").strip().lower().startswith("test") for k in ("tower", "unit", "lead_id")) or (r["owner"] or "").lower().startswith("test ")
    tests = {r["ref"] for r in records if is_test(r)}
    return [r for r in records if r["ref"] not in tests and r["lead_id"] not in tests]


# ── merging ──────────────────────────────────────────────────────────

def group(records: list[dict], same: list[tuple[str, str]] = (), aliases: dict | None = None) -> list[list[dict]]:
    """Union records that share a unit key, a Forms → lead link, or a 'same flat' answer."""
    parent = list(range(len(records)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    by_ref = {r["ref"]: i for i, r in enumerate(records) if r["kind"] != "F"}
    by_key = {}
    for i, r in enumerate(records):
        links = [by_key.setdefault(k, i)] if (k := unit_key(r["city"], r["society"], r["tower"], r["unit"], aliases)) else []
        if r["lead_id"] in by_ref:
            links.append(by_ref[r["lead_id"]])
        for j in links:
            parent[find(i)] = find(j)
    if same:
        every = {r["ref"]: i for i, r in enumerate(records)}
        for a, b in same:
            if a in every and b in every:
                parent[find(every[a])] = find(every[b])
    out = defaultdict(list)
    for i, r in enumerate(records):
        out[find(i)].append(r)
    return list(out.values())


def merge(recs: list[dict], societies: dict, prices: dict, now: datetime) -> dict:
    """One flat from its records (see the module docstring for the stage rules)."""
    has_forms = any(r["kind"] == "F" for r in recs)
    newest = lambda r: r["stage_at"] or r["at"] or datetime.min.replace(tzinfo=timezone.utc)
    open_ = [r for r in recs if r["stage"] in RANK and (r["kind"] == "F" or not has_forms or RANK[r["stage"]] <= PRE_VISIT)]
    if open_:
        lead = max(open_, key=lambda r: (RANK[r["stage"]], newest(r)))
    else:
        closed = [r for r in recs if r["stage"] not in RANK]
        # A duplicate says nothing about the flat itself unless it is all we have.
        lead = max([r for r in closed if not r["dup"]] or closed or recs, key=newest)
    state = "open" if open_ else "future" if lead["stage"] == FUTURE else "lost"

    newest_first = [lead] + sorted((r for r in recs if r is not lead), key=newest, reverse=True)
    visit = next((r for r in newest_first if r["kind"] == "F"), None)
    linked = linked_source(visit, recs)
    if linked and linked["ref"]:            # whatever the visit record lacks comes from the source it was booked from
        newest_first.sort(key=lambda r: (r is not lead, r is not visit, r["ref"] != linked["ref"]))
    first = lambda f: next((r[f] for r in newest_first if r.get(f)), None)
    where = next((r for r in newest_first if r["tower"] and r["unit"]), lead)
    soc = societies.get((bucket(lead["city"]), norm(lead["society"])), {})
    area = first("area")
    size = first("bhk")
    priced = prices.get((bucket(lead["city"]), norm(lead["society"]), size), []) if size else []
    best = min(priced, key=lambda p: abs(p[0] - area), default=None) if area else None
    oh = best[1] if best and abs(best[0] - area) <= OH_AREA_TOLERANCE else None
    # Why there is no OH price, in the Tracker's words (its cell: no match / no area / area off)
    oh_check = ({"state": "match", "area": best[0]} if oh else {"state": "area_off", "off": round(abs(best[0] - area))} if best
                else {"state": "no_area" if priced else "no_match"})

    cps = sorted((r for r in recs if r["kind"] == "C"), key=lambda r: r["at"] or now)
    asks = [r["ask"] for r in recs if r["kind"] != "F" and r["ask"] and r["at"] and now - r["at"] <= ASK_WINDOW]
    # Follow-ups chase a seller. From Token on, the last one is left over from the negotiation;
    # while a visit is booked, the visit date is the next step.
    chasing = state == "open" and lead["stage"] != "Visit scheduled" and RANK[lead["stage"]] <= RANK["Negotiation"]
    follow = lead["follow_up"] if chasing else None
    # A Forms record repeats its lead's source, so it only speaks when no lead is linked.
    origin = [r for r in recs if r["kind"] != "F"] or recs
    channels = sorted({r["channel"] for r in origin} - {"CP"})
    opened = min((r["at"] for r in recs if r["at"]), default=None)
    partial = not (where["tower"] and where["unit"])
    return {
        "id": next((r["ref"] for r in newest_first if r["kind"] == "F"), lead["ref"]),
        "society": soc.get("name") or lead["society"], "tower": where["tower"], "unit": where["unit"], "partial": partial,
        "city": bucket(lead["city"]), "micro_market": soc.get("micro_market"), "tier": soc.get("tier"),
        "bhk": size, "area": area, "floor": first("floor"),
        "state": state, "stage": lead["stage"], "detail": lead["detail"], "stage_at": lead["stage_at"], "opened_at": opened,
        "channels": channels, "cp_count": len({r["cp_code"] for r in cps}) or int(not channels),
        "cp_code": cps[0]["cp_code"] if cps else None, "linked": linked,
        "owner": (lead["owner"] or "").strip() or "Unallocated",
        "ask": first("ask"), "oh_price": oh, "offer": visit["offer"] if visit else None,
        "ask_conflict": len(asks) > 1 and max(asks) > min(asks) * (1 + ASK_CONFLICT),
        "follow_up": follow,
        # Tracker flags: any Forms record of the flat (a flat can be the Tracker's row more than once)
        "starred": any(r.get("is_high_priority") for r in recs), "priority_request": any(r.get("direct_demand_priority") for r in recs),
        "visit_date": visit["visit_date"] if visit else None, "visit_time": visit["visit_time"] if visit else None,
        # The Supply Tracker's row = the current Forms record, as the Tracker shows it (api/units.py filters on these)
        "status": visit["status"] if visit else None, "tk": visit["tk"] if visit else None, "poc": visit["tk"]["poc"] if visit else None,
        "affordable": soc.get("affordable") is True, "oh_check": oh_check,
        "seller": first("seller"), "phone": first("phone"),
        "records": sorted(recs, key=lambda r: r["at"] or now),
    }


# ── loading ──────────────────────────────────────────────────────────

def _fetch(get, *sqls):
    conn = get()
    try:
        with conn.cursor() as cur:
            out = []
            for s in sqls:
                cur.execute(s)
                out.append(cur.fetchall())
            return out
    finally:
        conn.close()


def fetch() -> dict:
    """Everything read from the three portals' databases."""
    with ThreadPoolExecutor(4) as pool:
        d = pool.submit(_fetch, get_conn, DIRECT_SQL, PRICE_SQL)
        c = pool.submit(_fetch, get_cp_conn, CP_SQL)
        f = pool.submit(_fetch, get_props_conn, FORMS_SQL, SOCIETY_SQL, LEGACY_EDITS_SQL)
        s = pool.submit(legacy_sheet)
        (direct, price_rows), (subs,), (forms, society_rows, edits), sheet = d.result(), c.result(), f.result(), s.result()
    prices = defaultdict(list)
    for p in price_rows:
        prices[(bucket(p["city"]), norm(p["society"]), bhk(p["bhk"]))].append((p["area_sqft"], p["acq_price"], p["price"]))
    return {
        "records": without_tests([from_direct(r) for r in direct] + [from_cp(r) for r in subs] + [from_forms(r) for r in forms]
                                 + legacy_records(sheet, edits)), "prices": prices,
        "legacy_sheet": {r["uid"]: r for r in sheet},     # fetch_one rebuilds a LEGACY record from this row (no sheet download)
        "societies": {(bucket(s["city"]), norm(s["society_name"])): {
            "name": s["society_name"], "micro_market": s["micro_market"], "tier": s["category"],
            "locality": s["locality"], "possession_year": s["possession_year"], "affordable": s["affordable"] is True} for s in society_rows},
        "as_of": datetime.now(timezone.utc)}


def fetch_one(kind: str, ref: str, raw: dict) -> list[dict]:
    """One record's rows (usually one; none once it no longer qualifies), read with fetch()'s own SQL narrowed to its ref.
    A LEGACY record = its sheet row as fetch() loaded it (raw["legacy_sheet"]) + its legacy_edits, read now."""
    if kind == "F" and ref.startswith("LEGACY-"):
        sheet = [raw["legacy_sheet"][ref]] if ref in raw["legacy_sheet"] else []
        conn = get_props_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(LEGACY_EDITS_SQL + " WHERE uid = %s", (ref,))
                return without_tests(legacy_records(sheet, cur.fetchall()))
        finally:
            conn.close()
    if kind == "C":   # from_cp's ref: public_id, else 'S' + id
        where, params = "q.public_id = %(ref)s OR q.public_id IS NULL AND q.id = %(id)s", {"ref": ref, "id": int(ref[1:]) if re.fullmatch(r"S\d+", ref) else None}
    else:
        where, params = ("q.oh_id = %(ref)s" if kind == "D" else "q.uid = %(ref)s"), {"ref": ref}
    get, base, make = {"D": (get_conn, DIRECT_SQL, from_direct), "C": (get_cp_conn, CP_SQL, from_cp), "F": (get_props_conn, FORMS_SQL, from_forms)}[kind]
    conn = get()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT * FROM ({base}) q WHERE {where}", params)
            return without_tests([make(r) for r in cur.fetchall()])
    finally:
        conn.close()


def patch(raw: dict, kind: str, ref: str, fresh: list[dict]) -> dict:
    """A new raw (the cached one is left alone) with that record's rows swapped for `fresh`."""
    return {**raw, "records": [r for r in raw["records"] if not (r["kind"] == kind and r["ref"] == ref)] + fresh}


def forms_by_lead(records: list[dict]) -> dict[str, dict]:
    """What Forms knows about each lead, for the Analytics pages: the portals hear of a visit or a token, but never that
    a token was refunded. {lead_id: visited, paid (token), signed (AMA), live (still open), cancelled (after the token)}"""
    out = {}
    for r in records:
        if r["kind"] == "F" and r["lead_id"]:
            f = out.setdefault(r["lead_id"], dict.fromkeys(("visited", "paid", "signed", "live", "cancelled"), False))
            f["visited"] |= bool(r["done_at"])
            f["paid"] |= bool(r["paid_at"])
            f["signed"] |= bool(r["signed_at"])
            f["live"] |= r["stage"] in RANK
            f["cancelled"] |= r["status"] == "Cancelled Post Token"
    return out


def assemble(raw: dict) -> dict:
    """Merge the fetched records under the current match-review answers (about a second, no portal reads).
    {"units": [...], "by_ref": {any OH-ID / CP id / Forms uid (upper) → unit}, "different": pairs, "version": ...}"""
    version, answers = decisions.version(), decisions.standing()
    same = [(d["ref_a"], d["ref_b"]) for d in answers if d["verdict"] == "same"]
    aliases = {(bucket(a["city"]), norm(a["society"]), tower_token(a["from"])): tower_token(a["to"]) for d in answers if (a := d["alias"])}
    units = [merge(g, raw["societies"], raw["prices"], raw["as_of"]) for g in group(raw["records"], same, aliases)]
    for u in units:
        u["hay"] = " ".join(str(x) for x in (
            u["society"], f"{u['tower']}-{u['unit']}", u["tower"], u["unit"], u["phone"], u["seller"], u["owner"],
            *(r["ref"] for r in u["records"]), *(r.get("cp_code") for r in u["records"]), *(r.get("cp_name") for r in u["records"])) if x).lower()
    return {"units": units, "by_ref": {r["ref"].upper(): u for u in units for r in u["records"]}, "as_of": raw["as_of"],
            "different": {frozenset((d["ref_a"], d["ref_b"])) for d in answers if d["verdict"] == "different"}, "version": version}
