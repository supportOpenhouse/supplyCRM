"""Token requests, what was decided on them, and deciding (config.TOKEN_APPROVERS: super admins and Rahool; user, Dec 28 2026).
The record is the Supply Closure Tracker's own, properties.token_approval / _by / _at and a note when sending back, so a decision made there
and one made here are the same thing to both apps and to Transaction Management.
"""
from __future__ import annotations

from datetime import date, datetime

from .. import writes
from ..cached import Cached
from ..db import get_props_conn
from . import tracker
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
    out, requests = [], _requests.get()
    for r in requests:
        u = by_ref.get(r["uid"].upper())
        rec = next((x for x in u["records"] if x["ref"] == r["uid"]), None) if u else None
        if not rec or not rec["token_at"]:            # a test deal, or the request mail hasn't gone out
            continue
        tk = rec["tk"]
        if tk["token_at"] and tk["token_at"].timestamp() > _requests.read_at:      # decided here since: every worker already has the written record
            r = {**r, "token_approval": tk["token_approval"], "token_approval_by": tk["token_by"], "token_approval_at": tk["token_at"], "remark": None}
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


# ── deciding (the Tracker's api/token-approval.js) ────────────────────

CHANGED = "Someone has just decided this token. Reload to see it"


class NotYet(Exception):
    """There is nothing to decide on this flat (yet)."""


def decide(uid: str, decision: str, remark: str, seen: str | None, p: dict) -> None:
    """Approve the token (`decision` = approved) or send it back (not_approved, with a remark). `seen` = the decision on screen when they
    clicked, None = none yet. Checked on the locked row, never on the cached list: Transaction Management acts on an approval, and on a ₹0
    token it mails the seller the Deal Terms by itself."""
    old = {}

    def guard(row):
        if not row["token_submitted_at"]:
            raise NotYet("No token has been requested on this flat")
        if row["token_request_email_sent"] is not True:
            raise NotYet("The token request mail has not been sent yet")
        old["v"] = row["token_approval"] or None
        return None if old["v"] == seen else CHANGED

    email, name = tracker.actor(p)

    def note(cur, saved):
        if decision == "not_approved":
            cur.execute("""INSERT INTO property_notes (uid, note_date, note, author_email, author_name, source)
                           VALUES (%s, (now() AT TIME ZONE 'Asia/Kolkata')::date, %s, %s, %s, 'dashboard')""", (uid, REMARK_PREFIX + remark, email, name))

    def log(cur, saved):
        tracker.log(uid, "token_" + decision, "token_approval",
                    {"field": "token_approval", "old": old["v"] or "", "new": decision, **({"remark": remark} if remark else {})}, p)(cur)

    writes.update("props", "properties", {"uid": uid},
                  {"token_approval": decision, "token_approval_by": email, "token_approval_at": writes.NOW, "updated_at": writes.NOW},
                  guard=guard, guard_cols=("token_submitted_at", "token_request_email_sent"), logs=[note, log], change=("F", uid))
    _requests.refresh()
