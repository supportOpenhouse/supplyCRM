"""Self-check for Home's month comparison and queues. Run: python -m backend.tests.test_home"""
from datetime import date, datetime, timezone

from backend.services import home as h

TODAY = date(2026, 12, 15)
at = lambda m, d, hour=8: datetime(2026, m, d, hour, tzinfo=timezone.utc)
FLAT = {"society": "S", "tower": "A", "unit": "1", "partial": False, "city": "Noida", "micro_market": None}


def unit(opened, first="Direct", linked=None, state="open"):
    return {**FLAT, "id": "X", "opened_at": opened, "state": state, "linked": linked, "records": [{"channel": first}], "stage": "New"}


def visit(i, day, status, done=None, token=None, channel="CP"):
    return {**FLAT, "id": i, "exec": "E", "date": day, "time": "11:00", "status": status, "stage": "Visit scheduled", "channel": channel, "done_at": done, "token_at": token}


def test():
    # A linked source beats whoever was first; a link that matches nothing does not.
    assert h.channel(unit(None, "Direct", {"kind": "CP"})) == "CP" and h.channel(unit(None, "Direct", {"kind": None})) == "Direct"
    assert h.same_day_last_month(date(2026, 3, 31)) == date(2026, 2, 28) and h.same_day_last_month(date(2026, 1, 5)) == date(2025, 12, 5)
    units = [unit(at(12, 1)), unit(at(11, 15)), unit(at(11, 16)), unit(at(11, 30, 20), "CP", state="lost")]     # the last is 1 Dec in India
    direct, cp, total = h.month(units, [visit("1", TODAY, "done", at(12, 2), at(11, 3))], TODAY)
    assert direct["new"] == [1, 1] and cp["new"] == [1, 0] and total["new"] == [2, 1] and (direct["open"], cp["open"]) == (3, 0)
    assert cp["visits"] == [1, 0] and cp["tokens"] == [0, 1] and direct["visits"] == [0, 0]
    q = h.queues([], [visit("a", TODAY, "scheduled"), visit("b", TODAY, "cancelled"), visit("c", date(2026, 12, 9), "overdue"), visit("d", date(2026, 12, 2), "overdue")], [], TODAY)
    assert [x["id"] for x in q["visits_today"]["items"]] == ["a"] and [x["id"] for x in q["visits_overdue"]["items"]] == ["d", "c"] and q["tokens"]["count"] == 0


def test_priority_attention():
    from backend.api.home import ATTENTION
    from backend.api.units import _filter
    page, filters = ATTENTION["priority"]
    flat = lambda ref, **kw: {**FLAT, "id": ref, "state": "open", "stage": "Negotiation", "follow_up": None, "owner": "R", "hay": "", "ask": None, "oh_price": None,
                              "ask_conflict": False, "micro_market": None, "tier": None, "bhk": "3", "stage_at": None, "starred": False, "priority_request": False, **kw}
    units = [flat("a", priority_request=True), flat("b"), flat("c", priority_request=True, state="lost")]
    # Home counts with the filter its link opens: same list, same number (the lost flat is in neither)
    assert page == "units" and filters == {"priority_request": "1"} and [u["id"] for u in _filter(units, filters)] == ["a"]


if __name__ == "__main__":
    test()
    test_priority_attention()
    print("ok")
