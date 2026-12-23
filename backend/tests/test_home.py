"""Self-check for Home's month comparison and queues. Run: python -m backend.tests.test_home"""
from datetime import date, datetime, timezone

from backend.services import home as h

TODAY = date(2026, 12, 15)
at = lambda m, d, hour=8: datetime(2026, m, d, hour, tzinfo=timezone.utc)
FLAT = {"society": "S", "tower": "A", "unit": "1", "partial": False, "city": "Noida", "micro_market": None}


def unit(opened, first="Direct", linked=None, state="open"):
    return {**FLAT, "id": "X", "opened_at": opened, "state": state, "linked": linked, "records": [{"channel": first, "kind": "F"}], "stage": "New"}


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


def test_attention_counts_match_their_lists():
    """Every Needs-attention item counts with the filters its link opens. The Supply Tracker lists every supply flat when no
    status is picked (ALL), so the open-flats items name the open statuses."""
    from backend.api.home import ATTENTION
    from backend.api import units as api
    from backend.tests.test_units import tflat
    open_, lost = tflat("a", "Negotiation", poc=""), tflat("b", "Dead - Sold", poc="")
    for f in (open_, lost):
        f.update(priority_request=True, ask_conflict=True)
    lost["state"] = "lost"
    units = [open_, lost, tflat("c", "Negotiation", poc="Ravi")]
    for key in ("unallocated", "priority", "conflict"):
        page, filters = ATTENTION[key]
        assert page == "units" and filters["status"] == api.OPEN_STATUSES and [u["id"] for u in api._filter(units, filters)] == ["a"], key
    assert ATTENTION["follow_ups"] == ("units", {"only": "overdue"}) and set(api.OPEN_STATUSES.split("|")) == set(api.TABS)
    # every key a Home link uses is one the list reads
    known = {"q", "city", "mm", "status", "token", "poc", "source", "affordable", "negfloor", "followup", "date", "from", "to",
             "only", "age", "var_max", "conflict", "priority_request"}
    assert all(set(f) <= known for _, f in ATTENTION.values())


if __name__ == "__main__":
    test()
    test_attention_counts_match_their_lists()
    print("ok")
