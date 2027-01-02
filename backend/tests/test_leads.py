from datetime import datetime, timezone

from backend.services import leads

AT = datetime(2027, 1, 2, tzinfo=timezone.utc)


def rec(kind="D", ref="OHLND1", raw="lead", **kw):
    return {"kind": kind, "ref": ref, "raw_stage": raw, "raw_reason": None, "source": "scraper", "tower": "A", "unit": "101", "bhk": "3",
            "floor": "4", "area": 1500, "ask": 18_000_000, "follow_up": None, "seller": "Mr. X", "owner": "Jyoti", "at": AT, "stage_at": AT,
            "phone": "9800000000", **kw}


def flat(*recs, oh=16_400_000):
    return {"id": recs[0]["ref"], "city": "Noida", "society": "Lotus Boulevard", "micro_market": "Sector 100", "tier": "B", "tower": "A",
            "unit": "101", "bhk": "3", "floor": "4", "area": 1500, "oh_price": oh, "visit_date": None, "records": list(recs)}


def test_direct_stages():
    assert [leads.stage_of(rec(raw=s)) for s in ("lead", "active", "call_not_received", "follow_up", "pipeline", "visit_cancelled", "weird")] \
        == ["lead", "active", "cnr", "follow_up", "post_visit", "visit_cancelled", "rejected"]


def test_cp_stages():
    assert [leads.stage_of(rec("C", raw=s)) for s in ("Submitted", "Visit Requested", "Closure", "Price Rejected")] \
        == ["lead", "qualified", "post_visit", "rejected"]


def test_row():
    d, c = rec(), rec("C", "CP123", "Submitted", cp_name="Sharma Realty", source=None)
    u = flat(d, c)
    x = leads.row(d, u)
    assert x["source"] == "Scraper" and x["variation"] == 9.8 and x["also"] == ["CP123"] and x["tier"] == "B"
    y = leads.row(c, u)
    assert y["source"] == "CP" and y["cp_name"] == "Sharma Realty" and y["also"] == ["OHLND1"]
    assert leads.row(d, flat(d, oh=None))["variation"] is None
    assert [r["ref"] for r, _ in leads.leads([u, {**flat(rec("F", "F1")), "records": [rec("F", "F1")]}])] == ["OHLND1", "CP123"]
    assert leads.matches(x, "lotus") and leads.matches(x, "a-101") and leads.matches(x, "lead") and not leads.matches(x, "gaur")


def test_clean_answers():
    import pytest
    a = leads.clean_answers({"ask": "180", "loc": "NRI", "urg": "", "occ": "Tenant"})
    assert a == {"ask": 180.0, "loc": "NRI", "urg": None, "occ": "Tenant", "loan": None, "why": None} and leads.answered(a) == 3
    for bad in ({"ask": "abc"}, {"ask": "18000000"}, {"occ": "Empty"}):
        with pytest.raises(ValueError):
            leads.clean_answers(bad)
    assert set(leads.DIRECT_PICK.values()) <= {"lead", "active", "qualified", "call_not_received", "follow_up", "rejected"}
    assert all(stage in (None, *leads.DIRECT_PICK) for _, stage in leads.CALL_OUTCOMES.values())
