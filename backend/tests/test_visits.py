"""Self-check for visit status, the week grid and completion. Run: python -m backend.tests.test_visits"""
from datetime import date, datetime, timedelta, timezone

from backend.services import visits as v

TODAY = date(2026, 12, 15)      # a Tuesday


def visit(ref, day, stage="Visit scheduled", done=False, token_after=None, who="A", city="Noida", booked=None):
    done_at = datetime(day.year, day.month, day.day, 8, tzinfo=timezone.utc) if done else None
    return {"kind": "F", "ref": ref, "tower": "A", "unit": "1", "visit_date": day, "visit_time": "11:00", "booked_at": booked, "field_exec": who, "owner": "O",
            "channel": "CP", "stage": stage, "detail": None, "cancel_reason": "x", "moved": 0, "done_at": done_at,
            "token_at": done_at + timedelta(days=token_after) if token_after is not None else None, "city": city}


def rows(*recs):
    return v.from_units([{"id": r["ref"], "society": "S", "tower": "A", "unit": "1", "city": r["city"], "micro_market": None,
                          "stage": r["stage"], "hay": "", "records": [r, {"kind": "C"}]} for r in recs], TODAY)


def test():
    d = lambda n: TODAY + timedelta(days=n)
    vs = rows(visit("1", d(0)), visit("2", d(-1)), visit("3", d(-1), "Lost"), visit("4", d(-1), "Lost", done=True), visit("5", d(1), "Negotiation", who="B"))
    assert [x["status"] for x in vs] == ["scheduled", "overdue", "cancelled", "done", "done"]
    g = v.week_grid(vs, v.monday(TODAY), "date")
    assert g["days"][0] == date(2026, 12, 14) and g["rows"][0] == {"exec": "A", "city": "Noida", "counts": [3, 1, 0, 0, 0, 0, 0], "total": 4} and g["totals"][2] == 1
    c = v.completion(vs, TODAY)          # today's open visit and tomorrow's are not due yet
    assert (c["due"], c["done"], c["cancelled"], c["pct"]) == (3, 1, 1, 33.3)
    # Token within 30 days counts; a later one, or a visit under 30 days old, does not.
    t = v.completion(rows(visit("1", d(-40), "Token", True, 10), visit("2", d(-45), "Token", True, 35), visit("3", d(-5), "Token", True, 1)), TODAY)["token"]
    assert (t["visits"], t["tokens"]) == (2, 1)
    assert v.date_range("week", TODAY) == (date(2026, 12, 14), date(2026, 12, 20)) and v.date_range("last_week", TODAY)[1] == date(2026, 12, 13)
    assert v.date_range("month", date(2026, 12, 31)) == (date(2026, 12, 1), date(2026, 12, 31)) and v.date_range("month", date(2028, 2, 5))[1] == date(2028, 2, 29)
    assert v.date_range("all", TODAY) == (None, None) and v.date_range("custom", TODAY, d(1), None) == (d(1), None) and v.date_range("junk", TODAY)[0] == date(2026, 12, 14)
    # 22:00 UTC is already the next day in India.
    assert rows(visit("1", d(0), booked=datetime(2026, 12, 10, 22, tzinfo=timezone.utc)))[0]["booked_on"] == date(2026, 12, 11)



def test_board():
    d = lambda n: TODAY + timedelta(days=n)
    sched, late, lost, done, moved = rows(visit("1", d(0)), visit("2", d(-1)), visit("3", d(-1), "Lost"), visit("4", d(-2), "Visit done", done=True),
                                          visit("5", d(-3), "Negotiation", done=True))
    at = done["submitted_at"]
    assert [v.column(x, None) for x in (sched, late, lost, done, moved)] == ["sched", "sched", None, "comp", "appr"]
    back = {"action": "visit_sent_back", "at": at + timedelta(hours=1)}
    assert v.column(done, back) == "sched"                                           # with the FE again
    assert v.column({**done, "submitted_at": at + timedelta(hours=2)}, back) == "comp"  # resubmitted since
    ok = {"action": "visit_approved", "at": at + timedelta(hours=1)}
    assert v.column(done, ok) == "appr" and v.column({**done, "submitted_at": at + timedelta(hours=2)}, ok) == "comp"
    assert [v.step_of(s) for s in ("New", "Qualified", "Visit done", "Negotiation", "Token", "Listed", "Lost")] == [0, 1, 2, 3, 5, 8, -1]


if __name__ == "__main__":
    test()
    test_board()
    print("ok")
