"""Self-check for what counts as a partner's. Run: python -m backend.tests.test_partners"""
from datetime import datetime, timedelta, timezone

from backend.services import partners as p

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)
ago = lambda d: NOW - timedelta(days=d)


def sub(ref, code, days, stage="New", dup=False, owner="Old RM"):
    return {"kind": "C", "ref": ref, "cp_code": code, "at": ago(days), "stage": stage, "detail": None, "dup": dup, "ask": 1, "owner": owner}


def visit(lead, stage="Visit done", detail=None, token=False):
    return {"kind": "F", "ref": "F" + lead, "lead_id": lead, "stage": stage, "detail": detail, "done_at": NOW, "token_at": NOW if token else None}


def flat(uid, state, linked, *recs):
    code = next((r["cp_code"] for r in recs if r["ref"] == linked), None)
    return {"id": uid, "state": state, "linked": {"ref": linked, "cp_code": code} if linked else None, "records": list(recs)}


def test():
    cp = lambda code, rm=None, active=None: {"cp_code": code, "name": code, "company": "Individual", "phone": "9000000001", "city": "Noida", "created_at": NOW, "last_login": None, "kyc": None, "rm": rm, "rm_active": active}
    units = [
        flat("U1", "open", "S1", sub("S1", "A", 5, "AMA"), sub("S2", "B", 4, "Lost", dup=True), visit("S1", "AMA", "AMA signed", token=True)),   # A's deal; B only repeated it
        flat("U2", "open", None, sub("S3", "A", 40), sub("S4", "B", 60, owner="New RM")),                                                     # no visit: in play for both
        flat("U3", "lost", "S5", sub("S5", "B", 200, "Lost"), visit("S5", "Lost")),
    ]
    raw = {"cps": [cp("A", "Gone RM", False), cp("B"), cp("C", "New RM", True)], "active_rms": {"New RM"}, "calls": {"A": {"last_call": ago(2), "calls_30d": 3}}}
    a, b, c = p.build(units, raw, NOW)
    assert (a["subs"], a["in_play"], a["visits"], a["tokens"], a["won"], a["status"], a["calls_30d"]) == (2, 2, 1, 1, 1, "active", 3)
    assert (b["subs"], b["dups"], b["in_play"], b["visits"], b["tokens"], b["won"]) == (3, 1, 1, 1, 0, 0)
    assert a["rm"] is None and b["rm"] == "New RM" and c["rm"] == "New RM"      # deactivated RMs never show
    assert c["status"] == "never" and a["company"] is None
    assert [p.status(ago(d), NOW) for d in (30, 31, 90, 91)] == ["active", "slowing", "slowing", "quiet"]


if __name__ == "__main__":
    test()
    print("ok")
