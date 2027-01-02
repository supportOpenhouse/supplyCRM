"""Self-check for the one-row-per-flat rules. Run: python -m backend.tests.test_units"""
from datetime import date, datetime, timedelta, timezone

from backend.services import units as u

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)


def forms(**kw):
    base = dict.fromkeys(("uid lead_id source city society tower unit_no configuration area_sqft floor demand_price offer_price guaranteed_sale_price contact_no owner_broker_name "
                          "assigned_by field_exec schedule_date schedule_time followup_dates created_at schedule_submitted_at visit_submitted_at token_submitted_at "
                          "token_deal_submitted_at ama_submitted_at pending_request_submitted_at cp_bill_submitted_at final_submitted_at listing_submitted_at status_override "
                          "status_override_at is_dead is_token_refunded poc_comments_at is_high_priority direct_demand_priority pricing_comments pricing_comments_at supply_dash_brokerage property_score price_score token_approval visit_date_history cancel_reason token_request_email_sent ama_date "
                          "ama_uploaded visit_first token_mailed locality first_name last_name cp_name exit_facing balcony_details balcony_view key_handover_date token_remarks "
                          "token_approval_by token_approval_at").split())
    return {**base, "uid": "F1", "schedule_submitted_at": NOW, **kw}


def rec(kind, ref, stage, tower="A", unit="404", days=5, tk=None, **kw):
    """A record as from_* makes it. A Forms one carries its Tracker row (`tk` overrides some of its values) and status."""
    at = NOW - timedelta(days=days)
    base = {"kind": kind, "ref": ref, "lead_id": None, "city": "Gurgaon", "society": "Mapsko Paradise", "tower": tower, "unit": unit,
            "bhk": "3", "area": 1340, "floor": "4", "ask": 10_000_000, "offer": None, "stage": stage, "detail": None, "stage_at": at,
            "at": at, "owner": "RM", "follow_up": None, "channel": "CP" if kind == "C" else "Direct", "seller": None, "phone": "",
            "dup": False, "visit_date": None, "visit_time": None, "cp_code": ref if kind == "C" else None}
    if kind == "F":
        base.update(status=None, tk={**u.tracker_row(forms(uid=ref, created_at=at), ""), **(tk or {})})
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
    # the Tracker's "Check Price" reasons
    check = lambda prices, **kw: u.merge([rec("D", "D1", "New", **kw)], {}, prices, NOW)["oh_check"]
    assert check({key: [(1335, 9)]}) == {"state": "match", "area": 1335} and check({key: [(1400, 9)]}) == {"state": "area_off", "off": 60}
    assert check({key: [(1335, 9)]}, area=None) == {"state": "no_area"} and check({two: [(1340, 4)]}) == {"state": "no_match"}
    assert one(rec("C", "C1", "New"), rec("C", "C2", "New", ask=12_000_000))["ask_conflict"]
    assert not one(rec("C", "C1", "New"), rec("C", "C2", "New", ask=12_000_000, days=200))["ask_conflict"]


def test_test_records_are_dropped():
    recs = [rec("D", "real", "New"), rec("F", "t1", "Token", tower="TEST"), rec("F", "t2", "Token", lead_id="test"), rec("C", "t3", "New", owner="Test Sahaj"),
            rec("F", "t4", "Visit scheduled", lead_id="t3"), rec("F", "ok", "Token", lead_id="real", owner="Testa")]
    assert [r["ref"] for r in u.without_tests(recs)] == ["real", "ok"]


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


def test_tracker_row():
    t = lambda **kw: u.from_forms(forms(**kw))["tk"]
    # Seller Name = first + last name, else the owner/broker name; Balcony View = the distinct views, else the sheet's balcony_view
    assert t(first_name="Asha", last_name="K", owner_broker_name="B")["seller"] == "Asha K" and t(owner_broker_name="B")["seller"] == "B"
    assert t(balcony_details=[{"view": "Park"}, {"view": "Road"}, {"view": "Park"}])["balcony_view"] == "Park, Road"
    assert t(balcony_view="Pool")["balcony_view"] == "Pool" and t()["balcony_view"] is None
    # Followup Date = the latest entry as stored (a POC comment clears the flat's follow-up, not this cell)
    row = t(followup_dates=[{"date": "2026-12-01", "set_at": "x"}, {"date": "2026-12-20"}], poc_comments_at=datetime(2026, 12, 21))
    assert row["followup"] == "2026-12-20" and len(row["followups"]) == 2 and t(followup_dates=[{"date": "2026-12-01"}, {"date": ""}])["followup"] == ""
    # Token sub-tab: no token = none; mail not sent and undecided = none; else the decision, or pending
    assert t()["token"] == "" and t(token_submitted_at=NOW)["token"] == "" and t(token_submitted_at=NOW, token_request_email_sent=True)["token"] == "pending"
    assert t(token_submitted_at=NOW, token_approval="not_approved")["token"] == "not_approved"
    # The date under the status: the hand-picked one's time, else the stage's own stamp
    assert u.from_forms(forms(visit_submitted_at=datetime(2026, 12, 2)))["tk"]["status_at"] == datetime(2026, 12, 2, tzinfo=timezone.utc)
    assert u.from_forms(forms(status_override="Negotiation", status_override_at=datetime(2026, 12, 3)))["tk"]["status_at"].day == 3
    # a LEGACY row: the sheet's own strings
    leg = u.from_legacy({"uid": "LEGACY-1", "scheduleSubmittedAt": "2026-11-02T10:00:00.000Z", "locality": "Sec 65", "keysHandoverDate": "2026-12-01"}, [])
    assert leg["tk"]["date_added"] == datetime(2026, 11, 2, 10, tzinfo=timezone.utc) and leg["tk"]["locality"] == "Sec 65" and leg["tk"]["key_handover"] == "2026-12-01"
    assert leg["tk"]["created_at"] is None


def tflat(ref, status="Negotiation", city="Gurgaon", mm=None, affordable=False, channel="Direct", **tk):
    f = one(rec("F", ref, u.FORMS_STAGE.get(status, (u.LOST,))[0], tower=ref, status=status, channel=channel, tk={"channel": channel, **tk}))
    return {**f, "hay": "", "city": city, "micro_market": mm, "affordable": affordable}


def test_tracker_filters():
    from backend.api import units as api
    today = date(2026, 12, 23)          # a Wednesday
    real = api._today
    api._today = lambda: today
    try:
        ist = lambda d, h=12: datetime(2026, 12, d, h, tzinfo=u.IST)
        flats = [
            tflat("A", "Visit Scheduled", mm="Golf Course", poc="Asha K", channel="CP", floor="Top", followup="2026-12-22", date_added=ist(23, 1), starred=True),
            tflat("B", "Token Requested", mm=" ", poc="", source="Direct", floor="ground ", followup="2026-12-23", date_added=ist(22), token="approved"),
            tflat("C", "Token Requested", city="Noida", mm="Sec 150", poc="Ravi", followup="2026-12-24", date_added=ist(20), token="pending", affordable=True),
            tflat("D", "Dead - Sold", poc="Ravi", floor="13", followup="2026-12-30", date_added=ist(1), seller="Meena Rao", phone="98100 11111"),
            tflat("E", "Listed", followup="2026-12-31", date_added=datetime(2026, 11, 30, 20, tzinfo=timezone.utc)),     # 1 Dec in India
            tflat("G", "", followup="", date_added=None, locality="Sector 65"),
        ]
        assert sorted(f["id"] for f in api._filter(flats, {})) == ["A", "B", "C", "D", "E", "G"]   # nothing picked = ALL: every status, none too
        every = {"status": "|".join([*api.ALL_STATUSES, api.NOSTAGE])}                    # below: every status picked, unless a test picks
        ids = lambda **args: sorted(f["id"] for f in api._filter(flats, {**every, **args}))
        assert ids() == ["A", "B", "C", "D", "E", "G"] and ids(status="_nostage_") == ["G"]   # (No Stage / Other) = no status
        assert ids(status="Token Requested") == ["B", "C"] and ids(status="Token Requested", token="approved") == ["B"]
        assert ids(status="Token Requested|_priority_", token="pending") == ["A", "C"]      # a starred flat is never narrowed by the sub-tab
        assert ids(status="Token Requested", token="approved|pending") == ["B", "C"]
        assert ids(status="Dead - Sold|Listed") == ["D", "E"] and ids(status="_priority_") == ["A"]
        assert ids(starred="1") == ["A"] and ids(status="Token Requested", starred="1") == []
        assert ids(mm="_blank_") == ["B", "D", "E", "G"] and ids(mm="Golf Course|Sec 150") == ["A", "C"]
        assert ids(poc="_blank_") == ["B", "E", "G"] and ids(poc="Ravi") == ["C", "D"]
        assert ids(source="CP") == ["A"] and ids(source="Direct") == ["B", "C", "D", "E", "G"]   # the current Forms record's source
        first_direct = {**flats[0], "records": [{**flats[1]["records"][0], "kind": "D", "channel": "Direct"}, *flats[0]["records"]]}
        assert [f["id"] for f in api._filter([first_direct], {"source": "CP"})] == ["A"]     # a Direct lead came first: still CP
        assert ids(affordable="Yes") == ["C"] and len(ids(affordable="No")) == 5
        assert ids(negfloor="1") == ["A", "B", "D"] and ids(city="Noida") == ["C"]
        assert ids(negfloor="hide") == ["C", "E", "G"]                                  # the Closure dashboard's "Hide −ve value floors"
        # Followup buckets in IST days: past due / today / tomorrow / within 7 days (+2..+7) / later / none
        for bucket, want in (("past_due", ["A"]), ("today", ["B"]), ("tomorrow", ["C"]), ("week", ["D"]), ("future", ["E"]), ("none", ["G"])):
            assert ids(followup=bucket) == want, bucket
        assert ids(followup="today|none") == ["B", "G"]
        # DATE bar on Date Added (IST): this week starts on Sunday 20 Dec
        assert ids(date="today") == ["A"] and ids(date="yesterday") == ["B"] and ids(date="week") == ["A", "B", "C"]
        assert ids(date="month") == ["A", "B", "C", "D", "E"] and ids(date="custom", **{"from": "2026-12-01", "to": "2026-12-20"}) == ["C", "D", "E"]
        assert ids(date="custom") == ["A", "B", "C", "D", "E"]                              # no range: every flat with a date
        # search: a substring of one of the Tracker's fields, whole text
        assert ids(q="meena") == ["D"] and ids(q="98100 111") == ["D"] and ids(q="sector 6") == ["G"] and ids(q="meena rao x") == []
        # Home's hidden filters
        assert ids(priority_request="1") == []
        # the blue row: the current record's follow-up is due and no POC comment cleared it
        assert not api.pending(flats[0], today)
        flats[0]["records"][0]["follow_up"] = date(2026, 12, 22)
        assert api.pending(flats[0], today)
        # sorting: the Tracker's lowercased text, numbers as numbers, blanks first going up
        keys = sorted(["10", "9", "", "abc", None], key=api._tracker_key)
        assert keys[:2] in (["", None], [None, ""]) and keys[2:] == ["9", "10", "abc"]
        # date columns sort as dates: 2 Dec before 10 Nov would be wrong (parseFloat of "2026-…" is 2026 for both)
        early, late = tflat("X", date_added=datetime(2026, 11, 10, tzinfo=timezone.utc)), tflat("Y", date_added=datetime(2026, 12, 2, tzinfo=timezone.utc))
        assert sorted([late, early], key=lambda f: api._tracker_key(api._SORTS["date_added"](f)))[0] is early
        legacy = tflat("Z", key_handover="2026-01-05")
        dated = tflat("W", key_handover=date(2026, 3, 1))
        assert sorted([dated, legacy], key=lambda f: api._tracker_key(api._SORTS["key_handover"](f)))[0] is legacy
        # the Supply CRM's own filters and columns (the restored Filters box / table)
        for f in flats:
            f.update(society=None, bhk=None, tier=None, ask=None, oh_price=None)
        flats[0].update(society="Alpha", bhk="3", tier=1, ask=120, oh_price=100)
        flats[2].update(society="Beta", bhk="2.5", tier=None, ask=90, oh_price=100)
        assert ids(society="Alpha") == ["A"] and ids(bhk="2.5") == ["C"] and ids(tier="1") == ["A"]
        assert ids(oh_price="matched") == ["A", "C"] and ids(price_min="100") == ["A"] and ids(price_max="100") == ["C"]
        assert ids(var_min="0") == ["A"] and ids(var_max="0") == ["C"] and ids(var_min="-20", var_max="30") == ["A", "C"]
        assert ids(pending_followup="1") == ["A"]
        assert sorted(["A", "C"], key=lambda r: api._tracker_key(api._SORTS["status"](next(f for f in flats if f["id"] == r)))) == ["A", "C"]
        # the Source filter sees the record's channel (from_forms)
        assert u.from_forms(forms(source="CP"))["tk"]["channel"] == "CP" == u.from_forms(forms(source="CP"))["channel"]
    finally:
        api._today = real


def test_list_endpoint():
    from backend.api import auth, units as api
    from backend.app import create_app
    from backend.tests import throwaway
    from backend.tests.test_people import seed_forms_user
    throwaway.use(); throwaway.reset()
    seed_forms_user("ad@openhouse.in", is_admin=True)
    flats = [tflat("A", "Visit Scheduled", starred=True), tflat("B", "Token Requested", token="approved"), tflat("C", "Token Requested", token=""),
             tflat("D", "Dead - Sold", poc="Ravi"), tflat("G", "")]
    real = api._data
    api._data = lambda *a, **k: {"units": flats, "by_ref": {f["id"]: f for f in flats}, "as_of": NOW}
    try:
        client = create_app().test_client()
        h = {"Authorization": "Bearer " + auth._issue_jwt({"email": "ad@openhouse.in", "name": "x"})}
        r = client.get("/api/units?status=Token Requested&token=approved", headers=h).get_json()
        assert [i["id"] for i in r["items"]] == ["B"] and r["visible"] == 5
        # box counts ignore the status pick; the sub-tab counts only Token Requested flats
        assert r["statuses"] == {"Visit Scheduled": 1, "Token Requested": 2, "Dead - Sold": 1, "—": 1}
        assert r["token"] == {"approved": 1, "not_approved": 0, "pending": 0, "none": 1}      # 'none' = not sent for approval yet
        # the Closure dashboard's Token requested box: pending or not sent yet; its counts don't change with the pick
        r = client.get("/api/units?status=Token Requested&token=pending|none", headers=h).get_json()
        assert [i["id"] for i in r["items"]] == ["C"] and r["token"]["approved"] == 1
        # nothing picked = ALL (every status), In stage newest first; the tiles count as if no status were picked
        flats[0]["stage_at"], flats[1]["stage_at"], flats[2]["stage_at"] = NOW - timedelta(days=3), NOW, NOW - timedelta(days=1)
        flats[2]["partial"] = True
        r = client.get("/api/units?sort=stage_at:desc", headers=h).get_json()
        assert [i["id"] for i in r["items"]] == ["B", "C", "A", "D", "G"], [i["id"] for i in r["items"]]
        # no sort / an unknown sort = the default, by ID
        assert [i["id"] for i in client.get("/api/units?sort=bogus", headers=h).get_json()["items"]] == ["A", "B", "C", "D", "G"]
        assert [i["id"] for i in client.get("/api/units", headers=h).get_json()["items"]] == ["A", "B", "C", "D", "G"]
        # the table's own columns sort as the old list did: Next date puts blanks last going up; Society sorts on the name its cell shows
        order = lambda sort: [i["id"] for i in client.get(f"/api/units?sort={sort}", headers=h).get_json()["items"]]
        flats[1]["follow_up"], flats[3]["follow_up"] = api._today() + timedelta(days=2), api._today() + timedelta(days=1)
        assert order("follow_up:asc") == ["D", "B", "A", "C", "G"]
        names = ["3C Lotus Panache", "3C Lotus Boulevard", "alpha", "Beta", "Zeta"]
        for f, name, forms_name in zip(flats, names, reversed(names)):
            f["society"], f["tk"]["society"] = name, forms_name          # the Forms spelling can differ from the merged name
        assert order("society:asc") == ["B", "A", "C", "D", "G"]
        assert r["tiles"]["partial"] == 1 == client.get("/api/units?status=Visit Scheduled", headers=h).get_json()["tiles"]["partial"]
        assert [i["id"] for i in client.get("/api/units?only=partial", headers=h).get_json()["items"]] == ["C"]
        flats[2]["follow_up"] = flats[3]["follow_up"] = api._today() - timedelta(days=5)
        flats[3]["state"] = "open"          # a dead flat the merge still calls open: ALL lists it, but it is no follow-up work
        assert [i["id"] for i in client.get("/api/units?only=overdue", headers=h).get_json()["items"]] == ["C"]
        assert client.get("/api/units?poc=Ravi", headers=h).get_json()["statuses"] == {"Dead - Sold": 1}
        # CSV: the Tracker's header; Status = the status shown
        lines = client.get("/api/units/export.csv?status=Dead - Sold|Visit Scheduled", headers=h).get_data(as_text=True).splitlines()
        assert lines[0].split(",") == api.CSV_HEADER and len(lines) == 3
        assert {ln.split(",")[16] for ln in lines[1:]} == {"Dead - Sold", "Visit Scheduled"}
        opts = client.get("/api/units/options", headers=h).get_json()
        assert opts["pocs"] == ["Ravi"] and opts["cities"] == ["Gurgaon"]
    finally:
        api._data = real
        throwaway.reset()


def test_default_order():
    """List order (user, Dec 23): by default OH IDs ascending (prefix A-Z, then the number as a number); in EVERY sort the
    LEGACY-* rows come after all OH rows (a legacy row has no stage date, which used to float it to the top of In stage)."""
    from flask import Flask
    from backend.api import units as api
    ids = ["LEGACY-0010", "OHND1001", "OHGD10000", "LEGACY-0002", "OHGHC1095", "OHGD999", "OHGC2001"]
    flats = [{"id": i, "stage_at": None if i.startswith("LEGACY-") else NOW - timedelta(days=k)} for k, i in enumerate(ids)]
    def order(q):
        with Flask(__name__).test_request_context(q):
            return [u["id"] for u in api._sorted(flats)]
    assert order("/") == ["OHGC2001", "OHGD999", "OHGD10000", "OHGHC1095", "OHND1001", "LEGACY-0002", "LEGACY-0010"]
    assert order("/?sort=bogus") == order("/")
    assert order("/?sort=stage_at:desc") == ["OHND1001", "OHGD10000", "OHGHC1095", "OHGD999", "OHGC2001", "LEGACY-0010", "LEGACY-0002"]
    assert order("/?sort=stage_at:asc")[-2:] == ["LEGACY-0010", "LEGACY-0002"] and order("/?sort=id:desc")[-2:] == ["LEGACY-0010", "LEGACY-0002"]


def test_detail_without_forms_row():
    """A LEGACY-* uid has no properties row: the detail leaves the Forms part out instead of failing."""
    from backend.services import unit_detail
    real = unit_detail._query
    unit_detail._query = lambda *a: []
    try:
        assert unit_detail._form("LEGACY-1") is None and unit_detail._closure("LEGACY-1", None) is None and unit_detail._report("LEGACY-1", None) is None
    finally:
        unit_detail._query = real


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
    for f in (test_normalising, test_test_records_are_dropped, test_tracker_status, test_forms_dates, test_tracker_row, test_tracker_filters, test_list_endpoint, test_default_order, test_grouping, test_stage_rules, test_linked_source, test_prices_and_flags, test_detail_without_forms_row, test_patch_one, test_fetch_one, test_late_change_is_reread):
        f()
    print("ok")
