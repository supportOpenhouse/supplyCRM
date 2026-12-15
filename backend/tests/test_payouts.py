"""Self-check for CP payouts: each step of the billing flow, then rows, boxes and partners. Run: python -m backend.tests.test_payouts"""
from datetime import date, datetime, timedelta, timezone

from backend.services import payouts as p

ago = lambda n: date(2026, 12, 15) - timedelta(days=n)
at = lambda d: datetime(d.year, d.month, d.day, 9, tzinfo=timezone.utc)


def deal(i, **kw):
    return {"id": i, "status": "active", "registry_done_date": None, "registry_stage_at": None, "uid": f"OH{i}", "oh_id": f"OH{i}", "unit_name": "A-1, S", "city": "Greater Noida", "exiting": False, **kw}


def terms(i, **kw):
    return {"uid": f"OH{i}", "society_name": "S", "tower_no": "A", "unit_no": str(i), "cp_name": "From deal", "cp_phone": "+91 98765 43210", "ama_uploaded": True, "ama_date": ago(9),
            "is_dead": None, "is_token_refunded": None, "availability_status": None, "total_cp_amount": "33,000", "brokerage_ama_signed_amount": "30000", "brokerage_registry_amount": "0",
            "cp_sourcing_invoice_no": None, "cp_sourcing_bill_at": None, "cp_sourcing_registry_invoice_no": None, "cp_sourcing_registry_bill_at": None, "cp_bill_submitted_at": None,
            "key_handover_date": ago(5), "final_submitted_at": at(ago(5)), "final_email_sent": None, "khd_projteam": None, "occupancy_status": "Vacant", "owner_will_vacate": None,
            "mailed_at": datetime(2026, 9, 18, 10), **kw}


def pay(i, **kw):
    return {"deal_id": i, "kind": "brokerage_sourcing", "amount": 32340, "txn_date": ago(2), "reference": "UTR", "created_at": None, **kw}


def sub(i, status, amount=None):
    return {"deal_id": i, "milestone": "sourcing_ama", "invoice_no": "B7", "amount": amount, "status": status, "submitted_at": at(ago(3)), "decided_at": at(ago(1))}


def one(d={}, t={}, paid=(), bills=()):
    return {x["milestone"]: x for x in p.ledger([deal(1, **d)], list(paid), list(bills), [terms(1, **t)])}


def step(*a, **k):
    return {m: (x["status"], x["amount"], x["since"]) for m, x in one(*a, **k).items()}


def test_steps():
    assert step() == {"ama": ("bill", 32340, ago(5))}                                   # 2% TDS off; waiting since the keys came in
    # Keys: before Form 9 the handover date is only a plan. The projects team's date, or an owner who stays, also count.
    plan = {"final_submitted_at": None}
    assert step(t=plan) == {"ama": ("keys", 32340, ago(9))}
    assert step(t={**plan, "khd_projteam": ago(4)})["ama"][::2] == ("bill", ago(4))
    assert step(t={**plan, "occupancy_status": "Owner Staying", "owner_will_vacate": "No"})["ama"][::2] == ("bill", ago(9))
    assert step(t={**plan, "occupancy_status": "Owner Staying", "owner_will_vacate": "Yes"})["ama"][0] == "keys"
    assert step(t={"ama_uploaded": False})["ama"][0] == step(t={"ama_date": None})["ama"][0] == "upcoming"
    # Bills: the CP's amount counts while it stands; a rejected one is as if none was sent.
    assert step(bills=[sub(1, "pending", 31000)])["ama"] == ("approval", 30380, ago(3))
    assert step(bills=[sub(1, "approved")])["ama"] == ("ready", 32340, ago(1))
    r = one(bills=[sub(1, "rejected", 31000)])["ama"]
    assert (r["status"], r["amount"], r["invoice_no"], r["rejected"]) == ("bill", 32340, None, True)
    assert step(paid=[pay(1)], bills=[sub(1, "approved")])["ama"] == ("paid", 32340, None)
    # Registry needs the registry, not the keys.
    reg = {"brokerage_registry_amount": "₹30,000"}
    assert step(t=reg)["registry"][0] == "upcoming"
    assert step({"registry_stage_at": at(ago(4))}, {**reg, **plan})["registry"] == ("bill", 29400, ago(4))
    # Before the CP app: no payment on record means nothing, whatever the stage. A CP-app bill or a payment still counts.
    for old in (datetime(2026, 9, 17, 23), None):
        assert {m: v[0] for m, v in step(t={**reg, "mailed_at": old}).items()} == {"ama": "offline", "registry": "offline"}
        assert step(t={"mailed_at": old}, paid=[pay(1)])["ama"][0] == "paid" and step(t={"mailed_at": old}, bills=[sub(1, "pending")])["ama"][0] == "approval"


def test_nothing_owed():
    for d, t in (({"status": "cancelled"}, {}), ({}, {"is_dead": "true"}), ({}, {"is_token_refunded": "true"}), ({}, {"availability_status": "Dead"})):
        assert step(d, t) == {} and step(d, t, [pay(1)])["ama"][0] == "paid"
    assert step({"exiting": True}, {"availability_status": "Dead"})["ama"][0] == "bill"
    assert step(t={"total_cp_amount": "0", "brokerage_ama_signed_amount": "0"}) == step(t={"cp_phone": "12"}) == step(t={"society_name": "DLF The Camellias"}) == {}
    assert step(t={"total_cp_amount": ""})["ama"][1] == 29400                            # falls back to the AMA share


def test_rows():
    raw = {"cps": {"9876543210": {"cp_code": "CP1", "name": "Asha "}}, "lines": p.ledger(
        [deal(1), deal(2)], [pay(1)], [sub(2, "pending")], [terms(1, brokerage_registry_amount="30000"), terms(2, cp_phone="9000000000")])}
    rows = p.build(raw, {"OH1": {"id": "OH1", "society": "Soc One", "city": "Noida"}})
    assert [(r["id"], r["milestone"], r["status"], r["cp_name"], r["cp_code"]) for r in rows] == [
        ("OH1", "ama", "paid", "Asha", "CP1"), ("OH1", "registry", "upcoming", "Asha", "CP1"), ("OH2", "ama", "approval", "From deal", None)]
    assert rows[0]["society"] == "Soc One" and rows[2]["unit_id"] is None and rows[2]["city"] == "Noida"
    assert {b["status"]: (b["count"], b["amount"]) for b in p.boxes(rows) if b["count"]} == {"approval": (1, 32340), "upcoming": (1, 29400), "paid": (1, 32340)}
    asha = next(x for x in p.partners(rows) if x["cp_code"] == "CP1")
    assert (asha["deals"], asha["paid"], asha["upcoming"], asha["ready"], asha["last_paid"]) == (1, 32340, 29400, 0, ago(2))


if __name__ == "__main__":
    test_steps()
    test_nothing_owed()
    test_rows()
    print("ok")
