"""Self-check for Performance. Run: python -m backend.tests.test_performance"""
from datetime import date, datetime, timezone

from backend.services import performance as p

TODAY = date(2026, 12, 15)
at = lambda m, d, hour=8: datetime(2026, m, d, hour, tzinfo=timezone.utc)


def flat(owner, *recs, city="Noida", follow=None, state="open"):
    return {"city": city, "micro_market": None, "owner": owner, "state": state, "follow_up": follow, "records": [
        {"kind": "F", "owner": owner, "channel": "CP", "done_at": None, "token_at": None, "signed_at": None, "sale_price": None, **r} for r in recs] or [{"kind": "D", "channel": "Direct"}]}


def test():
    assert p.spans(date(2026, 12, 1), TODAY) == ((date(2026, 12, 1), TODAY), (date(2026, 11, 1), date(2026, 11, 15)))
    assert p.spans(date(2026, 2, 1), TODAY) == ((date(2026, 2, 1), date(2026, 2, 28)), (date(2026, 1, 1), date(2026, 1, 31)))
    units = [flat("A", {"done_at": at(12, 1), "token_at": at(12, 5), "sale_price": 9_000_000}),
             flat("A", {"done_at": at(11, 10), "token_at": at(11, 30, 20)}, city="Gurgaon"),       # 1:30am on 1 Dec in India
             flat("B", {"done_at": at(11, 15), "signed_at": at(12, 2)}, {"done_at": at(11, 16)}, state="lost"),
             flat("C", follow=date(2026, 12, 14)), flat("Unallocated")]
    r = p.report(units, date(2026, 12, 1), TODAY, by_city=True, skip=set())
    assert r["total"] == {"name": "Total", "visits": [1, 2], "tokens": [2, 0], "signed": [1, 0], "value": [9_000_000, 0]}
    assert [x["name"] for x in r["places"]] == ["Noida", "Gurgaon"] and r["lag"] == [12, None]
    who = {x["name"]: x for x in r["people"]}
    assert set(who) == {"A", "B", "C"} and (who["C"]["open"], who["C"]["overdue"], who["C"]["team"], who["C"]["tokens"]) == (1, 1, "Direct", [0, 0])
    assert who["A"]["tokens"] == [2, 0] and who["B"]["open"] == 0 and sum(x["visits"][1] for x in who.values()) == r["total"]["visits"][1]
    # A manager leaves the list, not the totals.
    m = p.report(units, date(2026, 12, 1), TODAY, True, {"A"})
    assert {x["name"] for x in m["people"]} == {"B", "C"} and (m["total"], m["places"]) == (r["total"], r["places"])
    assert p.report([], date(2026, 12, 1), TODAY, True, set())["total"]["tokens"] == [0, 0]
    # Someone's names: only their records and flats count, in the totals, the places and the people.
    own = p.report(units, date(2026, 12, 1), TODAY, True, set(), {"B", "C"})
    assert own["total"] == {"name": "Total", "visits": [0, 1], "tokens": [0, 0], "signed": [1, 0], "value": [0, 0]} and own["lag"] == [None, None]
    assert [x["name"] for x in own["places"]] == ["Noida"] and {x["name"] for x in own["people"]} == {"B", "C"}


def test_whose_numbers():
    """An RM sees their own records, a manager their team's and their own, an admin all. Read from the API."""
    from psycopg2.extras import Json
    from backend.api import units as units_api
    from backend.app import create_app
    from backend.tests import throwaway
    from backend.tests.test_people import seed_forms_user
    throwaway.use(); throwaway.reset()
    for i, (poc, fe) in enumerate((("Asha", None), ("Asha", None), ("Ravi", "Asha"), ("Lead", None), ("Other", "Ravi"), (None, None))):
        throwaway.seed("props", "properties", uid=f"F{i}", city="Gurgaon", society_name="Soc", tower_no=f"T{i}", unit_no="1", assigned_by=poc, field_exec=fe,
                       source="Direct", schedule_date=TODAY, schedule_submitted_at=at(12, 1), created_at=at(12, 1), visit_submitted_at=at(12, 2))
    seed_forms_user("asha@openhouse.in", name="Asha")
    seed_forms_user("lead@openhouse.in", name="Lead", is_manager=True, managed_team=Json(["Ravi", " Asha "]))
    seed_forms_user("ad@openhouse.in", name="Ad", is_admin=True)
    real, units_api._today = units_api._today, lambda: TODAY
    p.managers.__self__.refresh()                      # Direct / CP managers' names: none here
    units_api._flats.refresh()
    try:
        client = create_app().test_client()
        for who, visits, people in (("asha", 2, {"Asha": 2}), ("lead", 4, {"Asha": 2, "Ravi": 1, "Lead": 1}), ("ad", 6, {"Asha": 2, "Ravi": 1, "Lead": 1, "Other": 1})):
            r = client.get("/api/performance?month=2026-12", headers=throwaway.bearer(f"{who}@openhouse.in")).get_json()
            assert r["total"]["visits"] == [visits, 0] and [(x["name"], x["visits"][0]) for x in r["places"]] == [("Gurgaon", visits)], (who, r)
            assert {x["name"]: x["visits"][0] for x in r["people"]} == people == {x["name"]: x["open"] for x in r["people"]}, (who, r["people"])
    finally:
        units_api._today = real
        throwaway.reset()


def test_people_counts_equal_their_links():
    """Open flats / Overdue follow-ups per person = the Supply Tracker list their link opens."""
    from backend.api import performance as api, units as units_api
    from backend.tests.test_units import tflat
    real = units_api._today
    units_api._today = lambda: TODAY
    try:
        units = [tflat("a", "Negotiation", poc="Asha", followup="2026-12-01"), tflat("b", "Visit Scheduled", poc="Asha", followup="2026-12-20"),
                 tflat("c", "Dead - Sold", poc="Asha", followup="2026-12-01"), tflat("d", "Listed", poc="Ravi"), tflat("e", "Negotiation", poc="")]
        people = api.with_links([{"name": "Asha"}, {"name": "Ravi"}, {"name": "Nobody"}], units, TODAY)
        for p in people:
            for k in ("open", "overdue"):
                assert p[k] == len(units_api._filter(units, p["links"][k])), (p, k)
        assert [(p["open"], p["overdue"]) for p in people] == [(2, 1), (1, 0), (0, 0)]
        assert people[0]["links"]["overdue"] == {"poc": "Asha", "status": units_api.OPEN_STATUSES, "followup": "past_due"}
    finally:
        units_api._today = real


if __name__ == "__main__":
    test()
    test_whose_numbers()
    test_people_counts_equal_their_links()
    print("ok")
