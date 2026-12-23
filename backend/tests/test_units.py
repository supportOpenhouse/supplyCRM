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
    key, two = ("Gurgaon", u.norm("Mapsko Paradise"), "3"), ("Gurgaon", u.norm("Mapsko Paradise"), "2")
    m = u.merge([rec("D", "D1", "New")], {}, {key: [(1300, 5), (1335, 9), (2000, 7)], two: [(1340, 4)]}, NOW)
    assert m["oh_price"] == 9
    assert u.merge([rec("D", "D1", "New", area=1600)], {}, {key: [(1335, 9)]}, NOW)["oh_price"] is None
    assert u.merge([rec("D", "D1", "New")], {}, {two: [(1340, 4)]}, NOW)["oh_price"] is None       # right size, another BHK
    assert u.merge([rec("D", "D1", "New", bhk=None)], {}, {key: [(1340, 9)]}, NOW)["oh_price"] is None
    assert one(rec("C", "C1", "New"), rec("C", "C2", "New", ask=12_000_000))["ask_conflict"]
    assert not one(rec("C", "C1", "New"), rec("C", "C2", "New", ask=12_000_000, days=200))["ask_conflict"]


def test_test_records_are_dropped():
    recs = [rec("D", "real", "New"), rec("F", "t1", "Token", tower="TEST"), rec("F", "t2", "Token", lead_id="test"), rec("C", "t3", "New", owner="Test Sahaj"),
            rec("F", "t4", "Visit scheduled", lead_id="t3"), rec("F", "ok", "Token", lead_id="real", owner="Testa")]
    assert [r["ref"] for r in u.without_tests(recs)] == ["real", "ok"]


def forms(**kw):
    base = dict.fromkeys(("uid lead_id source city society tower unit_no configuration area_sqft floor demand_price offer_price guaranteed_sale_price contact_no owner_broker_name "
                          "assigned_by field_exec schedule_date schedule_time followup_dates created_at schedule_submitted_at visit_submitted_at token_submitted_at "
                          "token_deal_submitted_at ama_submitted_at pending_request_submitted_at cp_bill_submitted_at final_submitted_at listing_submitted_at status_override "
                          "status_override_at is_dead is_token_refunded poc_comments_at is_high_priority direct_demand_priority pricing_comments pricing_comments_at supply_dash_brokerage property_score price_score token_approval visit_date_history cancel_reason token_request_email_sent ama_date "
                          "ama_uploaded visit_first token_mailed").split())
    return {**base, "uid": "F1", "schedule_submitted_at": NOW, **kw}


def test_tracker_status():
    st = lambda **kw: u.tracker_status(forms(**kw))
    day = lambda n: datetime(2026, 12, n)
    assert st() == "Visit Scheduled" and st(visit_submitted_at=NOW, token_submitted_at=NOW) == "Token Requested"
    # An old hand-picked label never beats a refund, but does beat a lower automatic stage.
    assert st(status_override="Negotiation", token_submitted_at=NOW, is_token_refunded=True) == "Cancelled Post Token"
    assert st(status_override="Negotiation", visit_submitted_at=NOW) == "Negotiation" and st(status_override="Negotiation", token_submitted_at=NOW) == "Token Requested"
    assert st(status_override="Dead - Sold", listing_submitted_at=NOW) == "Dead - Sold"
    # Cancelled visit: dead, unless a status was picked after the cancellation.
    gone = {"is_dead": True, "visit_date_history": {"cancelled_on": "2026-12-05T10:00:00Z"}}
    assert st(**gone) == st(**gone, status_override="Followup", status_override_at=day(4)) == "Visit Cancelled"
    assert st(**gone, status_override="Followup", status_override_at=day(6)) == "Followup"


def test_forms_dates():
    early, late = datetime(2026, 10, 5, 8, tzinfo=timezone.utc), datetime(2026, 12, 5, 8, tzinfo=timezone.utc)
    r = u.from_forms(forms(visit_submitted_at=late, visit_first=early, token_submitted_at=late, token_mailed=early, token_request_email_sent=True,
                           pending_request_submitted_at=late, ama_date=date(2026, 11, 2), ama_uploaded=True))
    assert r["done_at"] == r["token_at"] == early and r["signed_at"].date() == date(2026, 11, 2)            # re-submitting moves nothing
    r = u.from_forms(forms(token_submitted_at=late, ama_date=date(2026, 11, 2)))
    assert r["token_at"] is None and r["signed_at"] is None                                                 # mail not sent; no signed copy
    r = u.from_forms(forms(is_high_priority=True, pricing_comments="c", offer_price="95", supply_dash_brokerage="1%", property_score="7", price_score="8"))
    assert (r["is_high_priority"], r["pricing_comments"], r["offer_price"], r["supply_dash_brokerage"], r["property_score"], r["price_score"]) == (True, "c", "95", "1%", "7", "8")
    follow = {"visit_submitted_at": NOW, "followup_dates": [{"date": "2026-12-10"}]}
    assert u.from_forms(forms(**follow))["follow_up"] == date(2026, 12, 10) == u.from_forms(forms(**follow, poc_comments_at=datetime(2026, 12, 9, 9)))["follow_up"]
    assert u.from_forms(forms(**follow, poc_comments_at=datetime(2026, 12, 10, 1)))["follow_up"] is None


def test_list_filters():
    from backend.api.units import _filter
    today = date.today()
    mk = lambda ref, tower, **kw: {**one(rec("F", ref, "Negotiation", tower=tower, **kw)), "hay": ""}
    star, ask, due, cleared, plain = (mk("F1", "A", is_high_priority=True), mk("F2", "B", direct_demand_priority=True),
                                      mk("F3", "C", follow_up=today), mk("F4", "D", follow_up=None), mk("F5", "E"))
    flats = [star, ask, due, cleared, plain]
    ids = lambda args: [f["id"] for f in _filter(flats, args)]
    assert ids({"starred": "1"}) == ["F1"] and ids({"priority_request": "1"}) == ["F2"] and ids({"pending_followup": "1"}) == ["F3"]
    assert len(ids({})) == 5 and ids({"starred": "1", "priority_request": "1"}) == []
    # a follow-up in the future is not pending; counts (boxes ignore the stage filter) leave out flats the new filters drop
    flats.append(mk("F6", "F", follow_up=today + timedelta(days=1)))
    assert ids({"pending_followup": "1"}) == ["F3"] and len(_filter(flats, {"starred": "1"}, skip=("stage",))) == 1
    flats.append(mk("F7", "G", follow_up=today - timedelta(days=3)))
    assert ids({"pending_followup": "1"}) == ["F3", "F7"]
    # the same record fields come from Forms rows (legacy rows carry no priority flag)
    assert u.from_forms(forms(direct_demand_priority=True))["direct_demand_priority"] is True and u.from_forms(forms())["direct_demand_priority"] is False
    assert star["starred"] and not star["priority_request"] and ask["priority_request"]


def test_patch_one():
    from backend.tests import throwaway
    throwaway.use(); throwaway.reset()                  # assemble() reads the match answers from the Direct DB
    raw = {"records": [rec("F", "R1", "Visit scheduled"), rec("D", "D9", "New", tower="B", unit="101"), rec("C", "R1", "New", tower="C", unit="7")],
           "prices": {"k": 1}, "societies": {}, "as_of": NOW}
    before = u.assemble(raw)
    patched = u.patch(raw, "F", "R1", [rec("F", "R1", "Token")])
    assert [r["stage"] for r in raw["records"]] == ["Visit scheduled", "New", "New"], "cached raw must not change"
    assert (patched["prices"], patched["societies"], patched["as_of"]) == (raw["prices"], raw["societies"], raw["as_of"])
    after = u.assemble(patched)
    stages = lambda a: sorted((x["tower"], x["stage"]) for x in a["units"])
    assert stages(before) == [("A", "Visit scheduled"), ("B", "New"), ("C", "New")]
    assert stages(after) == [("A", "Token"), ("B", "New"), ("C", "New")]            # the CP record with the same ref is another kind: kept
    gone = u.patch(raw, "D", "D9", [])
    assert [r["ref"] for r in gone["records"]] == ["R1", "R1"]                          # a row that no longer qualifies drops out


def test_fetch_one():
    from backend.tests import throwaway
    throwaway.use(); throwaway.reset()
    for uid in ("F7", "F8"):
        throwaway.seed("props", "properties", uid=uid, city="Noida", society_name="Ace", tower_no="A", unit_no=uid)
    got = u.fetch_one("F", "F7", {})
    assert [(r["kind"], r["ref"], r["unit"]) for r in got] == [("F", "F7", "F7")], got
    for oh in ("OH1", "OH2"):
        throwaway.seed("direct", "inventory", oh_id=oh, city="Noida", listing_link=oh, society="Ace", tower="B", unit_no=oh)
    assert [r["ref"] for r in u.fetch_one("D", "OH2", {})] == ["OH2"]
    cp = throwaway.seed("cp", "channel_partners", cp_code="CP1", name="P", phone="9999999999")
    a = throwaway.seed("cp", "submissions", cp_id=cp["id"], society_name="Ace", public_id="CP-1")
    b = throwaway.seed("cp", "submissions", cp_id=cp["id"], society_name="Ace")
    assert [r["ref"] for r in u.fetch_one("C", "CP-1", {})] == ["CP-1"]
    assert [r["sub_id"] for r in u.fetch_one("C", f"S{b['id']}", {})] == [b["id"]] and not u.fetch_one("C", f"S{a['id']}", {})
    assert u.fetch_one("F", "nope", {}) == []
    throwaway.reset()


def test_late_change_is_reread():
    """A lower change id that commits after a higher one is still re-read (ids are handed out at insert, not commit)."""
    from backend.api import units as api_units
    from backend.tests import throwaway
    throwaway.use(); throwaway.reset()
    api_units._flats.refresh()
    real, asked = u.fetch_one, []
    u.fetch_one = lambda kind, ref, raw: asked.append(ref) or []
    try:
        throwaway.seed("direct", "supplycrm_changes", id=6, kind="F", ref="X6")
        api_units._data()
        assert "X6" in asked and api_units._flats.get()["change_version"] == (1, 6)
        asked.clear()
        api_units._data()
        assert asked == []                                                     # nothing new: one query, no re-read
        throwaway.seed("direct", "supplycrm_changes", id=5, kind="F", ref="X5")   # commits late, below the max
        api_units._data()
        assert "X5" in asked and api_units._flats.get()["change_version"] == (2, 6), asked
    finally:
        u.fetch_one = real
        throwaway.reset()


if __name__ == "__main__":
    for f in (test_normalising, test_test_records_are_dropped, test_tracker_status, test_forms_dates, test_list_filters, test_grouping, test_stage_rules, test_linked_source, test_prices_and_flags, test_patch_one, test_fetch_one, test_late_change_is_reread):
        f()
    print("ok")
