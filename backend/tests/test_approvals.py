"""Self-check for which list a token request belongs to. Run: python -m backend.tests.test_approvals"""
from datetime import date

from backend.services.approvals import queue

NEW, OLD = date(2026, 12, 1), date(2026, 10, 1)


def test_queue():
    assert queue(None, "Token", "Token requested", NEW) == queue(None, "Token", "Token requested", OLD) == "waiting"
    assert queue(None, "Token", "Token paid", NEW) == queue(None, "AMA", "AMA signed", NEW) == queue(None, "Lost", "Seller Rejected", NEW) == "moved_on"
    assert queue(None, "Handover", None, OLD) is None                       # approved by email, before the Tracker recorded it
    assert queue("approved", "Token", "Token requested", NEW) == queue("approved", "Listed", None, OLD) == "approved"
    assert queue("not_approved", "Token", "Token requested", NEW) == "not_approved"


if __name__ == "__main__":
    test_queue()
    print("ok")
