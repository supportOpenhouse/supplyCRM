"""Self-check for the one-row-per-flat rules. Run: python -m backend.tests.test_units"""
from datetime import date, datetime, timedelta, timezone

from backend.services import units as u

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)


def rec(kind, ref, stage, tower="A", unit="404", days=5, **kw):
    at = NOW - timedelta(days=days)
    base = {"kind": kind, "ref": ref, "lead_id": None, "city": "Gurgaon", "society": "Mapsko Paradise", "tower": tower, "unit": unit,
            "bhk": "3", "area": 1340, "floor": "4", "ask": 10_000_000, "offer": None, "stage": stage, "detail": None, "stage_at": at,
            "at": at, "owner": "RM", "follow_up": None, "channel": "CP" if kind == "C" else "Direct", "seller": None, "phone": "",
            "dup": False, "visit_date": None, "visit_time": None, "cp_code": ref if kind == "C" else None}
    return {**base, **kw}


def one(*recs):
    return u.merge(list(recs), {}, {}, NOW)


def test_normalising():
    k = u.unit_key("Gurgaon", "Mapsko Paradise", "A", "404")
    assert k == u.unit_key("gurgaon", "mapsko-paradise", "Tower A", "0404") == u.unit_key("Gurgaon", "Mapsko Paradise", "a", "A-404")
    assert u.unit_key("Noida", "X", "B", "12") == u.unit_key("Greater Noida", "X", "B", "12")
    assert u.unit_key("Noida", "X", "-", "12") is None and u.unit_key("Noida", "X", "B", "NA") is None
    assert u.unit_key("Noida", "X", "1", "1204") != u.unit_key("Noida", "X", "1", "204")   # numeric tower is never stripped
    assert u.rupees(165) == 16_500_000 and u.rupees("175 - RD") == 17_500_000 and u.rupees(9_500_000) == 9_500_000 and u.rupees("") is None
    assert u.bhk("3.0BHK") == "3" and u.bhk("2.5") == "2.5" and u.bhk(None) is None
    assert u.current_follow_up([{"date": "2026-12-01"}, {"date": ""}]) is None
    assert u.current_follow_up([{"date": "2026-12-01"}, {"date": "2026-12-20"}]) == date(2026, 12, 20)


def test_grouping():
    d, c = rec("D", "D1", "Qualified"), rec("C", "C1", "New", tower="Tower A")
    partial = rec("D", "D2", "New", tower="", unit="")
    visit = rec("F", "F1", "Visit scheduled", tower="", unit="", lead_id="D2")     # linked by lead_id only
    assert sorted(sorted(r["ref"] for r in g) for g in u.group([d, c, partial, visit])) == [["C1", "D1"], ["D2", "F1"]]

    # Match-review answers: 'same' joins two flats, a learned tower spelling joins every flat that uses it.
    a, b = rec("D", "D3", "New", tower="E", unit="1703"), rec("F", "F3", "Visit done", tower="Emerald", unit="1703")
    assert len(u.group([a, b])) == 2 and len(u.group([a, b], [("D3", "F3")])) == 1 and len(u.group([a, b], [("D3", "GONE")])) == 2
    alias = {("Gurgaon", u.norm("Mapsko Paradise"), "e"): "emerald"}
    assert len(u.group([a, b, rec("C", "C3", "New", tower="Tower E", unit="1703")], aliases=alias)) == 1


def test_stage_rules():
    # Forms decides from the visit on; the portals' copies of later stages are ignored.
    m = one(rec("D", "D1", "Negotiation"), rec("F", "F1", u.LOST, detail="Dead - Sold", days=1))
    assert (m["state"], m["detail"]) == ("lost", "Dead - Sold")
    # A lead put back to Qualified after a dead visit is open again.
    assert one(rec("D", "D1", "Qualified"), rec("F", "F1", u.LOST))["stage"] == "Qualified"
    # Furthest open stage wins, and a later CP submission does not pull it back.
    m = one(rec("F", "F1", "Token"), rec("C", "C1", "New", days=1))
    assert (m["stage"], m["id"], m["cp_count"]) == ("Token", "F1", 1)
    # A duplicate rejection never closes a flat that was closed for another reason.
    m = one(rec("C", "C1", u.FUTURE, days=30), rec("C", "C2", u.LOST, days=1, dup=True))
    assert m["state"] == "future"


def test_linked_source():
    d, c = rec("D", "D1", "Qualified"), rec("C", "C1", "New", cp_code="CP9")
    assert one(d, c)["linked"] is None                                                          # no visit yet
    assert one(d, c, rec("F", "F1", "Visit done", lead_id="C1"))["linked"] == {"visit": "F1", "ref": "C1", "kind": "CP", "cp_code": "CP9"}
    assert one(d, c, rec("F", "F1", "Visit done", lead_id="99acres"))["linked"]["ref"] is None   # Forms names something we don't have
    # A detail the visit record lacks comes from the linked source, not from the newest one.
    m = one(rec("D", "D1", "Qualified", days=90, ask=13_500_000), rec("C", "C1", "New", days=1), rec("F", "F1", "Visit done", lead_id="D1", ask=None))
    assert m["ask"] == 13_500_000
    # Two visits from different leads: the current one decides.
    assert one(d, c, rec("F", "F1", "Lost", lead_id="C1", days=40), rec("F", "F2", "Token", lead_id="D1"))["linked"]["ref"] == "D1"


def test_prices_and_flags():
    day = date(2026, 12, 1)
    assert one(rec("F", "F1", "Negotiation", follow_up=day))["follow_up"] == day
    assert one(rec("F", "F1", "AMA", follow_up=day))["follow_up"] is None       # left over from the negotiation
    key = ("Gurgaon", u.norm("Mapsko Paradise"))
    m = u.merge([rec("D", "D1", "New")], {}, {key: [(1300, 5), (1335, 9), (2000, 7)]}, NOW)
    assert m["oh_price"] == 9
    assert u.merge([rec("D", "D1", "New", area=1600)], {}, {key: [(1335, 9)]}, NOW)["oh_price"] is None
    assert one(rec("C", "C1", "New"), rec("C", "C2", "New", ask=12_000_000))["ask_conflict"]
    assert not one(rec("C", "C1", "New"), rec("C", "C2", "New", ask=12_000_000, days=200))["ask_conflict"]


def test_test_records_are_dropped():
    recs = [rec("D", "real", "New"), rec("F", "t1", "Token", tower="TEST"), rec("F", "t2", "Token", lead_id="test"), rec("C", "t3", "New", owner="Test Sahaj"),
            rec("F", "t4", "Visit scheduled", lead_id="t3"), rec("F", "ok", "Token", lead_id="real", owner="Testa")]
    assert [r["ref"] for r in u.without_tests(recs)] == ["real", "ok"]


if __name__ == "__main__":
    for f in (test_normalising, test_test_records_are_dropped, test_grouping, test_stage_rules, test_linked_source, test_prices_and_flags):
        f()
    print("ok")
