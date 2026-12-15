"""CP payouts: where each sourcing brokerage payment stands. READ-ONLY: every query here is a SELECT.

The rules are Transaction Management's (read from its repo, Dec 2026): cpledger.py for what is owed and to whom,
routes/accounts.py + Finances.jsx for what is outstanding, cpsubmit.py for when a CP may bill, relay.py for the cutover.

One row = one deal at one milestone:
  ama        Form 3's total payable at AMA (brokerage share + visit / meeting incentives), else the AMA share alone
  registry   the registry share, when the terms have one
Deals whose first Token Request mail went on or after APP_ERA go through the CP app, step by step:
  upcoming   AMA not signed, or registry not done
  keys       AMA signed; the CP can't bill until the keys are handed over
  bill       the CP can bill now and hasn't, or the last bill was rejected
  approval   a bill is waiting for approval
  ready      the bill is approved and not paid
  paid       Accounts recorded the payment
Older deals were billed and paid offline, so a missing payment there says nothing about what is owed:
  offline    an older deal with neither a payment nor a CP-app bill on record
Amounts are after 2% TDS, as Accounts pays them. A cancelled or ended deal owes nothing; only money already paid stays.
"""
from __future__ import annotations

import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

from ..db import get_cp_conn, get_props_conn, get_tmd_conn
from .units import _fetch, bucket, phone10

STATUSES = ("ready", "approval", "bill", "keys", "upcoming", "paid", "offline")
APP_ERA = date(2026, 9, 18)                     # their RELAY_MIN_TOKEN_DATE
TDS = 0.02
TEST_SOCIETY = "dlf the camellias"              # their TEST_SOCIETIES: every unit in it is a test
CPS_SQL = "SELECT cp_code, name, phone FROM channel_partners WHERE phone IS NOT NULL ORDER BY id DESC"

# Transaction Management
DEALS_SQL = """
SELECT d.id, d.status, d.registry_done_date, r.completed_at AS registry_stage_at, u.property_uid AS uid, u.oh_id, u.name AS unit_name, u.city,
       EXISTS (SELECT 1 FROM property_exits x WHERE x.property_uid = u.property_uid AND x.status = 'active') AS exiting
FROM deals d JOIN units u ON u.id = d.unit_id
LEFT JOIN deal_stages r ON r.deal_id = d.id AND r.stage_key = 'registry' AND r.status = 'done'
WHERE u.property_uid IS NOT NULL ORDER BY d.id"""
PAID_SQL = """
SELECT deal_id, kind, amount, txn_date, reference, created_at FROM finance_entries
WHERE kind IN ('brokerage_sourcing', 'brokerage_sourcing_registry') ORDER BY id"""
BILLS_SQL = """
SELECT deal_id, milestone, invoice_no, amount, status, submitted_at, decided_at FROM cp_bill_submissions
WHERE milestone IN ('sourcing_ama', 'sourcing_registry') ORDER BY id"""
# Forms. No bank, KYC or document links: whether the signed AMA is there, not where.
TERMS_SQL = """
SELECT p.uid, p.society_name, p.tower_no, p.unit_no, p.cp_name, p.cp_phone, COALESCE(p.signed_ama_url, '') <> '' AS ama_uploaded, p.ama_date,
       p.is_dead::text AS is_dead, p.is_token_refunded::text AS is_token_refunded, dd.availability_status,
       p.total_cp_amount, p.brokerage_ama_signed_amount, p.brokerage_registry_amount,
       p.cp_sourcing_invoice_no, p.cp_sourcing_bill_at, p.cp_sourcing_registry_invoice_no, p.cp_sourcing_registry_bill_at, p.cp_bill_submitted_at,
       p.key_handover_date, p.final_submitted_at, p.final_email_sent, p.khd_projteam, p.occupancy_status, p.owner_will_vacate, m.mailed_at
FROM properties p LEFT JOIN demand_details dd ON dd.uid = p.uid
LEFT JOIN (SELECT uid, min(created_at) AS mailed_at FROM activity_logs WHERE action = 'email_token_request' GROUP BY uid) m ON m.uid = p.uid
WHERE COALESCE(p.cp_phone, '') <> ''"""
# milestone → (the payment's kind, its bill number, its bill date, the CP app's submission)
MILESTONES = {"ama": ("brokerage_sourcing", "cp_sourcing_invoice_no", "cp_sourcing_bill_at", "sourcing_ama"),
              "registry": ("brokerage_sourcing_registry", "cp_sourcing_registry_invoice_no", "cp_sourcing_registry_bill_at", "sourcing_registry")}


def fetch() -> dict:
    with ThreadPoolExecutor(3) as pool:
        tmd, forms, cp = pool.submit(_fetch, get_tmd_conn, DEALS_SQL, PAID_SQL, BILLS_SQL), pool.submit(_fetch, get_props_conn, TERMS_SQL), pool.submit(_fetch, get_cp_conn, CPS_SQL)
        (deals, paid, bills), (terms,), (cps,) = tmd.result(), forms.result(), cp.result()
    return {"lines": ledger(deals, paid, bills, terms), "cps": {phone10(c["phone"]): c for c in cps}}     # oldest account wins a shared phone


def _money(v) -> float | None:
    s = re.sub(r"[,₹\s]", "", str(v if v is not None else ""))
    try:
        return float(s) if s else None
    except ValueError:
        return None


def _day(v) -> date | None:
    """A date from a timestamp, a date, or the text Forms keeps."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date) or not v:
        return v or None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def net(gross: float) -> float:
    return round(gross - round(gross * TDS, 2), 2)


def handover(t: dict) -> date | None:
    """The day the keys came in: Form 9's date (before Form 9 the column is only a plan), else the projects team's,
    else the AMA date when the owner stays and never hands them over."""
    form9 = t["key_handover_date"] if t["final_submitted_at"] or t["final_email_sent"] else None
    stays = (t["occupancy_status"] or "").strip().lower() == "owner staying" and (t["owner_will_vacate"] or "").strip().lower() == "no"
    return _day(form9 or t["khd_projteam"] or (t["ama_date"] if stays else None))


def ledger(deals: list[dict], paid: list[dict], bills: list[dict], terms: list[dict]) -> list[dict]:
    terms = {t["uid"]: t for t in terms}
    payment = {(p["deal_id"], p["kind"]): p for p in paid}            # the latest of each wins
    bill = {(b["deal_id"], b["milestone"]): b for b in bills}
    yes = lambda v: (v or "").strip().lower() in ("true", "t", "yes")
    out = []
    for d in {d["uid"]: d for d in deals}.values():                   # a flat's latest deal
        t = terms.get(d["uid"])
        if not t or not phone10(t["cp_phone"]) or (t["society_name"] or "").strip().lower() == TEST_SOCIETY:
            continue
        ended = (d["status"] == "cancelled" or yes(t["is_dead"]) or yes(t["is_token_refunded"])
                 or (t["availability_status"] or "").strip().lower() == "dead" and not d["exiting"])
        in_app = bool(t["mailed_at"]) and _day(t["mailed_at"]) >= APP_ERA
        signed, keys = _day(t["ama_date"]) if t["ama_uploaded"] else None, handover(t)
        agreed = {"ama": _money(t["total_cp_amount"]) or _money(t["brokerage_ama_signed_amount"]), "registry": _money(t["brokerage_registry_amount"])}
        reached = {"ama": signed, "registry": _day(d["registry_done_date"]) or _day(d["registry_stage_at"])}
        for m, (kind, no_col, at_col, sub_key) in MILESTONES.items():
            pay, sub = payment.get((d["id"], kind)), bill.get((d["id"], sub_key))
            live = sub if sub and sub["status"] in ("pending", "approved") else None      # a rejected bill is not the bill
            billed = (_money(live["amount"]) if live else None) or agreed[m]
            if not pay and (ended or not billed):
                continue                                              # nothing is owed
            number = (t[no_col] or "").strip() or (live["invoice_no"] if live else None)
            if pay:
                status, since = "paid", None
            elif live and live["status"] == "pending":
                status, since = "approval", _day(live["submitted_at"])
            elif live or number:
                status, since = "ready", _day(live["decided_at"]) if live else _day(t[at_col])
            elif not in_app:
                status, since = "offline", reached[m]
            elif not reached[m]:
                status, since = "upcoming", None
            elif m == "ama" and not keys:
                status, since = "keys", reached[m]
            else:
                status, since = "bill", max(reached[m], keys) if m == "ama" else reached[m]
            out.append({
                "oh_id": d["oh_id"], "city": d["city"], "milestone": m, "status": status, "cp_phone": phone10(t["cp_phone"]), "cp_name": t["cp_name"],
                "society": (t["society_name"] or "").strip() or ", ".join((d["unit_name"] or "").split(", ")[1:]),
                "unit": "-".join(x for x in ((t["tower_no"] or "").strip(), (t["unit_no"] or "").strip()) if x) or (d["unit_name"] or "").split(", ")[0],
                "amount": (_money(pay["amount"]) or 0) if pay else net(billed), "agreed": net(agreed[m]) if agreed[m] else None, "since": since,
                "paid_on": (_day(pay["txn_date"]) or _day(pay["created_at"])) if pay else None, "reference": pay["reference"] if pay else None,
                "invoice_no": number, "rejected": not pay and bool(sub) and sub["status"] == "rejected", "form8": m == "ama" and bool(t["cp_bill_submitted_at"])})
    return out


def build(raw: dict, by_ref: dict) -> list[dict]:
    """Ledger lines with their flat (as Units shows it) and partner."""
    out = []
    for l in raw["lines"]:
        u, cp = by_ref.get((l["oh_id"] or "").upper()), raw["cps"].get(l["cp_phone"]) or {}
        society, city = (u["society"], u["city"]) if u else (l["society"], bucket(l["city"]))
        name = (cp.get("name") or l["cp_name"] or "").strip() or l["cp_phone"]
        out.append({
            **l, "id": l["oh_id"], "unit_id": u["id"] if u else None, "society": society, "city": city, "cp_code": cp.get("cp_code"), "cp_name": name,
            "hay": " ".join(str(x) for x in (l["oh_id"], society, l["unit"], name, cp.get("cp_code"), l["cp_phone"], l["invoice_no"], l["reference"]) if x).lower()})
    return out


def boxes(rows: list[dict]) -> list[dict]:
    return [{"status": s, "count": len(r := [x for x in rows if x["status"] == s]), "amount": sum(x["amount"] for x in r)} for s in STATUSES]


def partners(rows: list[dict]) -> list[dict]:
    """One row per partner: money at each step, deals, and the last payment."""
    by = defaultdict(list)
    for r in rows:
        by[r["cp_phone"]].append(r)
    return [{"cp_phone": k, "cp_code": rs[0]["cp_code"], "cp_name": rs[0]["cp_name"], "deals": len({r["id"] for r in rs}),
             **{b["status"]: b["amount"] for b in boxes(rs)}, "last_paid": max((r["paid_on"] for r in rs if r["paid_on"]), default=None)}
            for k, rs in by.items()]
