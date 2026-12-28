"""Self-check for Approvals: which list a request belongs to, and deciding on it (throwaway DB). Run: python -m backend.tests.test_approvals"""
from datetime import date

from backend import config, writes
from backend.api import units as api_units
from backend.app import create_app
from backend.services import approvals, tracker
from backend.services.approvals import queue
from backend.tests import throwaway
from backend.tests.test_people import seed_forms_user
from backend.tests.throwaway import bearer, one, rows, seed

throwaway.use()
client = create_app().test_client()
NEW, OLD = date(2026, 12, 1), date(2026, 10, 1)
RAHOOL, SUPER = "rahool@openhouse.in", "sahaj.dureja@openhouse.in"


def test_queue():
    assert queue(None, "Token", "Token requested", NEW) == queue(None, "Token", "Token requested", OLD) == "waiting"
    assert queue(None, "Token", "Token paid", NEW) == queue(None, "AMA", "AMA signed", NEW) == queue(None, "Lost", "Seller Rejected", NEW) == "moved_on"
    assert queue(None, "Handover", None, OLD) is None                       # approved by email, before the Tracker recorded it
    assert queue("approved", "Token", "Token requested", NEW) == queue("approved", "Listed", None, OLD) == "approved"
    assert queue("not_approved", "Token", "Token requested", NEW) == "not_approved"


def setup():
    """OHGD1, OHGD2 = the request mail has gone out; OHGD3 = it hasn't; OHGD4 = no token asked for."""
    throwaway.use(); throwaway.reset()
    for email, name, kw in ((RAHOOL, "Rahool R", {"is_admin": True}), (SUPER, "Sahaj D", {"is_admin": True, "is_super": True}),
                            ("saransh.khera@openhouse.in", "Saransh K", {"is_admin": True, "is_super": True}),
                            ("poc@openhouse.in", "Asha K", {"supplycrm_access": {"tracker": "full", "approvals": "full"}}), ("rm@openhouse.in", "Rm R", {})):
        seed_forms_user(email, name=name, **kw)
    for uid, asked, mailed in (("OHGD1", True, True), ("OHGD2", True, True), ("OHGD3", True, False), ("OHGD4", False, None)):
        seed("props", "properties", uid=uid, assigned_by="Asha K", city="Gurgaon", society_name="S", tower_no="T", unit_no=uid[-1], schedule_submitted_at="2026-12-01", visit_submitted_at="2026-12-02",
             token_submitted_at="2026-12-20" if asked else None, token_request_email_sent=mailed, updated_at="2026-12-20")
        if mailed:
            seed("props", "activity_logs", uid=uid, action="email_token_request", category="email", dashboard="Forms", created_at="2026-12-20")
    api_units._flats.refresh(); approvals._requests.refresh()


def decide(who, uid="OHGD1", decision="approved", remark="", seen=None, headers=None):
    r = client.post(f"/api/approvals/{uid}/decide", json={"decision": decision, "remark": remark, "seen": seen}, headers={**bearer(who), **(headers or {})})
    return r.status_code, r.get_json().get("error")


def record(uid="OHGD1"):
    return one("props", "SELECT token_approval, token_approval_by, token_approval_at, updated_at > '2026-12-21' AS touched FROM properties WHERE uid = %s", (uid,))


def lists():
    """{queue: [uid]} as the page shows them."""
    return {q: sorted(i["uid"] for i in client.get(f"/api/approvals?queue={q}", headers=bearer(RAHOOL)).get_json()["items"]) for q in ("waiting", "approved", "not_approved")}


def nothing_written(before):
    assert throwaway.snapshot() == before


def test_approve():
    setup()
    assert lists() == {"waiting": ["OHGD1", "OHGD2"], "approved": [], "not_approved": []}
    assert decide(RAHOOL) == (200, None)
    r = record()
    assert (r["token_approval"], r["token_approval_by"], r["touched"]) == ("approved", RAHOOL, True), r
    assert abs((one("props", "SELECT now() AS t")["t"] - r["token_approval_at"]).total_seconds()) < 10, r
    logs = rows("props", "SELECT uid, action, category, actor_email, actor_name, dashboard, details FROM activity_logs WHERE category = 'token_approval'")
    assert len(logs) == 1 and rows("props", "SELECT 1 AS x FROM property_notes") == []
    d = logs[0].pop("details")
    assert logs[0] == {"uid": "OHGD1", "action": "token_approved", "category": "token_approval", "actor_email": RAHOOL, "actor_name": "Rahool R", "dashboard": "Supply CRM"}
    assert d.pop("timestamp_ist") and d == {"field": "token_approval", "old": "", "new": "approved", "source": "supply_crm"}, d
    assert lists() == {"waiting": ["OHGD2"], "approved": ["OHGD1"], "not_approved": []}
    assert record("OHGD2")["token_approval"] is None


def test_send_back_and_change():
    setup()
    assert decide(SUPER, decision="not_approved", remark="  ") == (400, "Add a note when sending a token back") and record()["token_approval"] is None
    assert decide(SUPER, decision="not_approved", remark=" Price too high ") == (200, None)                 # a super admin may too
    n = one("props", "SELECT note, author_email, author_name, source FROM property_notes WHERE uid = 'OHGD1'")
    assert n == {"note": "Token not approved: Price too high", "author_email": SUPER, "author_name": "Sahaj D", "source": "dashboard"}, n
    item = client.get("/api/approvals?queue=not_approved", headers=bearer(RAHOOL)).get_json()["items"][0]
    assert (item["decision"], item["decided_by"], item["remark"]) == ("not_approved", SUPER, "Price too high"), item
    # the latest decision stands, and the log keeps what it was
    assert decide(RAHOOL, seen="not_approved") == (200, None) and record()["token_approval_by"] == RAHOOL
    assert one("props", "SELECT details FROM activity_logs WHERE action = 'token_approved'")["details"]["old"] == "not_approved"


def test_who_may():
    setup()
    assert config.TOKEN_APPROVERS == config.SUPER_ADMINS | {RAHOOL}
    before = throwaway.snapshot()
    only = "Only Rahool or a super admin can approve tokens"
    assert decide("saransh.khera@openhouse.in") == (403, only) and decide("poc@openhouse.in") == (403, only)
    assert decide("rm@openhouse.in") == (403, "You don't have access to this page")
    assert decide(SUPER, headers={"X-View-As": RAHOOL}) == (403, config.VIEWING_READ_ONLY)                  # viewing as Rahool isn't being Rahool
    assert client.post("/api/approvals/OHGD1/decide", json={"decision": "approved"}).status_code == 401
    nothing_written(before)
    me = lambda e: client.get("/api/auth/me", headers=bearer(e)).get_json()["user"]["token_approver"]
    assert [me(e) for e in (RAHOOL, SUPER, "saransh.khera@openhouse.in", "poc@openhouse.in", "rm@openhouse.in")] == [True, True, False, False, False]


def test_refusals_write_nothing():
    setup()
    before = throwaway.snapshot()
    assert decide(RAHOOL, uid="OHGD3") == (400, "The token request mail has not been sent yet")
    assert decide(RAHOOL, uid="OHGD4") == (400, "No token has been requested on this flat")
    assert decide(RAHOOL, uid="NOPE") == (404, "No flat NOPE")
    assert decide(RAHOOL, decision="maybe")[0] == decide(RAHOOL, decision=None)[0] == 400
    assert decide(RAHOOL, seen="approved") == (409, "This token is already marked approved")
    assert decide(RAHOOL, seen="not_approved") == (409, approvals.CHANGED)                                  # nobody has decided, the screen said otherwise
    nothing_written(before)
    # decided in the old Tracker a moment ago: our list doesn't know yet, the locked row does
    one("props", "UPDATE properties SET token_approval = 'not_approved', token_approval_by = 'x', token_approval_at = now() WHERE uid = 'OHGD1' RETURNING uid")
    before = throwaway.snapshot()
    assert decide(RAHOOL) == (409, approvals.CHANGED)
    nothing_written(before)


def test_all_or_nothing():
    setup()
    before, real = throwaway.snapshot(), tracker.log
    def broken(*a, **k):
        def run(cur, saved=None):
            raise RuntimeError("the log can't be written")
        return run
    tracker.log = broken
    try:
        approvals.decide("OHGD1", "not_approved", "no", None, {"email": RAHOOL, "name": "R", "forms": None})
        raise AssertionError("saved without its log")
    except RuntimeError:
        nothing_written(before)
    finally:
        tracker.log = real


def test_another_worker_shows_it_at_once():
    """The request list is kept for a minute per worker; one that didn't take the decision still shows it, from the merged flats."""
    setup()
    lists()                                                       # this worker has its list now
    real, approvals._requests.refresh = approvals._requests.refresh, lambda: None
    try:
        assert decide(RAHOOL) == (200, None)
        assert lists() == {"waiting": ["OHGD2"], "approved": ["OHGD1"], "not_approved": []}
        # Forms opened it again and this worker has read that: an older decision in the flats must not come back
        one("props", "UPDATE properties SET token_approval = NULL, token_approval_by = NULL, token_approval_at = NULL WHERE uid = 'OHGD1' RETURNING uid")
    finally:
        approvals._requests.refresh = real
    approvals._requests.refresh()
    got = lists()
    assert got == {"waiting": ["OHGD1", "OHGD2"], "approved": [], "not_approved": []}, got


if __name__ == "__main__":
    throwaway.no_http()
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    throwaway.reset()
    print("ok")
