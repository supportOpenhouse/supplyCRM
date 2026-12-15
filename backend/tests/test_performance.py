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


if __name__ == "__main__":
    test()
    print("ok")
