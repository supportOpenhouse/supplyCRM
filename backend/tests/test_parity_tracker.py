"""Self-check for the parity script's own port of the Tracker's getStatus (spec 5d) and pending flag (1e).
Run: python -m backend.tests.test_parity_tracker"""
from datetime import date, datetime, timedelta, timezone

from backend import parity_tracker as p

NOW = datetime(2026, 12, 15, 8)
AUTO = ("listing_submitted_at final_submitted_at cp_bill_submitted_at pending_request_submitted_at ama_submitted_at token_deal_submitted_at "
        "token_submitted_at visit_submitted_at schedule_submitted_at").split()


def row(**kw):
    return {**dict.fromkeys(AUTO), "is_token_refunded": False, "is_dead": False, "status_override": None, "status_override_at": None,
            "visit_date_history": None, **kw}


def test_get_status():
    st = lambda **kw: p.get_status(row(**kw))
    # getStage: the highest stamp wins, in the Tracker's order
    assert st() == "—" and st(schedule_submitted_at=NOW) == "Visit Scheduled" and st(schedule_submitted_at=NOW, visit_submitted_at=NOW) == "Visit Completed"
    for col, name in [("token_submitted_at", "Token Requested"), ("token_deal_submitted_at", "Token Transferred"), ("ama_submitted_at", "AMA Req"),
                      ("pending_request_submitted_at", "AMA Signed"), ("cp_bill_submitted_at", "AMA Signed"), ("final_submitted_at", "Key Handover"), ("listing_submitted_at", "Listed")]:
        assert st(**{col: NOW}) == name, col
    assert st(is_token_refunded=True, listing_submitted_at=NOW) == "Cancelled Post Token"
    assert st(status_override="Cancelled Post Token", visit_submitted_at=NOW) == "Cancelled Post Token"
    # manual: terminal always wins; else the higher rank (ties go to manual); an unranked label ranks 0
    assert st(status_override="Dead - Sold", listing_submitted_at=NOW) == "Dead - Sold" and st(status_override="Duplicacy") == "Duplicacy"
    assert st(status_override="Negotiation", visit_submitted_at=NOW) == "Negotiation" and st(status_override="Negotiation", token_submitted_at=NOW) == "Token Requested"
    assert st(status_override="Followup", visit_submitted_at=NOW) == "Followup" and st(status_override="Visit Completed", visit_submitted_at=NOW) == "Visit Completed"
    assert st(status_override="Price High", visit_submitted_at=NOW) == "Visit Completed" and st(status_override="Price High") == "Price High"   # not in STAGE_RANK
    # Visit Cancelled: dead and no later manual status
    cancelled = {"cancelled_on": "2026-12-05T10:00:00Z"}
    assert st(is_dead=True) == "Visit Cancelled" and st(is_dead=True, status_override="Followup") == "Visit Cancelled"       # no override time
    assert st(is_dead=True, status_override="Followup", status_override_at=datetime(2026, 12, 1), visit_date_history=cancelled) == "Visit Cancelled"
    assert st(is_dead=True, status_override="Followup", status_override_at=datetime(2026, 12, 9), visit_date_history=cancelled) == "Followup"
    assert st(is_dead=True, status_override="Followup", status_override_at=datetime(2026, 12, 9)) == "Followup"             # no cancelled_on: not NaN-safe -> alive
    # the naive status_override_at is browser-local: 15:30 IST = 10:00 UTC, so 15:00 IST is before the cancellation and 16:00 is after
    edge = lambda h, tz: p.get_status(row(is_dead=True, status_override="Followup", status_override_at=datetime(2026, 12, 5, h), visit_date_history=cancelled), tz)
    assert edge(15, p.IST) == "Visit Cancelled" and edge(16, p.IST) == "Followup"
    assert edge(9, timezone.utc) == "Visit Cancelled" and edge(11, timezone.utc) == "Followup" and edge(11, p.IST) == "Visit Cancelled"


def test_pending():
    d = lambda n: date(2026, 12, n)
    pend = lambda hist, commented=None, today=d(15): p.pending([{"date": x} if isinstance(x, str) else x for x in hist], commented, today)
    assert pend(["2026-12-15"]) and pend(["2026-12-10"]) and not pend(["2026-12-16"]) and not pend([]) and not pend(["2026-12-01", ""])
    # a comment on or after the follow-up day (IST date) clears it; the day before does not
    assert not pend(["2026-12-10"], datetime(2026, 12, 10, 1)) and pend(["2026-12-10"], datetime(2026, 12, 9, 12))
    assert not pend(["2026-12-10"], datetime(2026, 12, 9, 20))     # 20:00 UTC on the 9th is 01:30 IST on the 10th


if __name__ == "__main__":
    test_get_status()
    test_pending()
    print("ok")
