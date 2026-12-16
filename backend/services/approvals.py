"""Token requests and what was decided on them. READ-ONLY: tokens are approved in the Supply Closure
Tracker, which writes properties.token_approval / _by / _at (and a note when sending back).
"""
from __future__ import annotations

from datetime import date, datetime

from ..cached import Cached
from ..db import get_props_conn
from .units import FORMS_STAGE, IST, LOST, _fetch, aware, rupees

DECISIONS = {"approved": "Approved", "not_approved": "Sent back"}
REMARK_PREFIX = "Token not approved: "
# The Tracker's first recorded approval. Before it, approvals were replies to an email.
BEGAN = date(2026, 11, 1)
QUEUES = ("waiting", "moved_on", "approved", "not_approved")

TERMS = ("deal_token_amount", "performance_guarantee", "total_deposit", "refundable_deposit", "initial_period", "grace_period",
         "registry_status", "occupancy_status", "brokerage_ama_signed", "brokerage_registry", "total_cp_amount")

# Papers are reported as present or not; the files, bank and KYC values are never read.
LIST_SQL = f"""
SELECT p.uid, p.token_requested_by, p.assigned_by, p.token_approval, p.token_approval_by, p.token_approval_at,
       p.demand_price, p.offer_price, p.guaranteed_sale_price, p.token_is_draft, p.cp_code, p.cp_name, {", ".join("p." + t for t in TERMS)},
       COALESCE(p.owner_pan_url, '') <> '' AND COALESCE(p.owner_aadhaar_front_url, '') <> '' AS kyc, COALESCE(p.cheque_image_url, '') <> '' AS cheque,
       p.has_loan, p.documents_available, p.token_remarks, n.note AS remark
FROM properties p
LEFT JOIN LATERAL (SELECT note FROM property_notes WHERE uid = p.uid AND deleted_at IS NULL AND note LIKE '{REMARK_PREFIX}%'
                   ORDER BY created_at DESC, id DESC LIMIT 1) n ON p.token_approval = 'not_approved'
WHERE p.token_submitted_at IS NOT NULL AND p.replicated IS NOT TRUE"""


def queue(decision: str | None, stage: str, detail: str | None, requested: date) -> str | None:
    """waiting: nobody has decided and the token isn't paid. moved_on: the deal went ahead (or fell through)
    without a recorded decision, since approvals began. Older undecided ones were approved by email: None."""
    if decision in DECISIONS:
        return decision
    if stage == "Token" and detail == "Token requested":
        return "waiting"
    return "moved_on" if requested >= BEGAN else None


def _fetch_requests() -> list[dict]:
    return _fetch(get_props_conn, LIST_SQL)[0]


_requests = Cached(_fetch_requests, minutes=1)


def rows(by_ref: dict) -> list[dict]:
    """Every token request in a queue, re-read every minute; flat details come from the merged flats."""
    out = []
    for r in _requests.get():
        u = by_ref.get(r["uid"].upper())
        rec = next((x for x in u["records"] if x["ref"] == r["uid"]), None) if u else None
        if not rec or not rec["token_at"]:            # a test deal, or the request mail hasn't gone out
            continue
        at = rec["token_at"]
        stage, detail = FORMS_STAGE.get(rec["status"], (LOST, rec["status"]))
        q = queue(r["token_approval"], stage, detail, at.astimezone(IST).date())
        if not q:
            continue
        remark = (r["remark"] or "").removeprefix(REMARK_PREFIX) or None
        out.append({
            "uid": r["uid"], "queue": q, "requested_at": at, "requested_by": r["token_requested_by"], "owner": r["assigned_by"], "draft": r["token_is_draft"],
            "stage": stage, "detail": detail, "decision": r["token_approval"], "decided_by": r["token_approval_by"], "decided_at": aware(r["token_approval_at"]),
            "remark": remark, "terms": {"guaranteed_sale_price": rupees(r["guaranteed_sale_price"]), **{t: r[t] for t in TERMS}},
            "papers": {"kyc": r["kyc"], "cheque": r["cheque"], "loan": r["has_loan"], "documents": r["documents_available"]},
            "token_remarks": r["token_remarks"], "ask": u["ask"], "offer": rupees(r["offer_price"]),
            **{k: u[k] for k in ("society", "tower", "unit", "partial", "city", "micro_market", "tier", "bhk", "area", "floor", "oh_price", "channels", "cp_count", "linked", "hay")},
            "cp_code": r["cp_code"] or u["cp_code"], "cp_name": r["cp_name"]})
    return out


def days_waiting(r: dict, now: datetime) -> int:
    return max(0, ((r["decided_at"] or now) - r["requested_at"]).days)

