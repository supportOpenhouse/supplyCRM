"""Self-check for Direct's copied lead APIs on the throwaway DB: create, edit, scope, Home, and every plain read.
Run: python -m backend.tests.test_direct_writes"""
import os
from datetime import date, datetime
from unittest.mock import patch

from backend.app import create_app
from backend.direct.api.inventory import maintenance
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user
from backend.tests.throwaway import bearer, one, seed

throwaway.use()
throwaway.no_http()
app = create_app()
client = app.test_client()


ADMIN, A, B = "ad@openhouse.in", "a@openhouse.in", "b@openhouse.in"


def world() -> dict:
    """Direct's admin, RM A, RM B (Direct Inventory = Full for each: Direct's own roles decide) and one lead each, created by the admin
    through the API."""
    throwaway.reset()
    seed("direct", "oh_id_counter", city_code="N", counter=0, suffix="")
    ids = {e: seed_direct_user(e, role=role, cities=["Noida"], name=e[0].upper())["id"]
           for e, role in ((ADMIN, "admin"), (A, "rm"), (B, "rm"))}
    for e in ids:
        seed_forms_user(e, supplycrm_access={"direct": "full"})
    leads = {}
    for email, tower in ((A, "T1"), (B, "T2")):
        r = client.post("/api/direct/inventory", headers=bearer(ADMIN),
                        json={"city": "Noida", "society": "Palm Grove", "tower": tower, "unit_no": "101", "assigned_rm_id": ids[email]})
        assert r.status_code == 201, (r.status_code, r.get_json())
        leads[email] = r.get_json()
    return {"ids": ids, "leads": leads}


def log_count(oh_id, action):
    return one("direct", "SELECT COUNT(*) AS n FROM activity_log WHERE entity_type = 'inventory' AND entity_id = %s AND action = %s",
               (oh_id, action))["n"]


def test_create():
    w = world()
    a, b = w["leads"][A], w["leads"][B]
    assert (a["oh_id"], b["oh_id"]) == ("OHLND0001", "OHLND0002"), (a["oh_id"], b["oh_id"])
    assert one("direct", "SELECT counter FROM oh_id_counter WHERE city_code = 'N'")["counter"] == 2
    row = one("direct", "SELECT stage, lead_source, assigned_rm_ids FROM inventory WHERE oh_id = %s", (a["oh_id"],))
    assert row == {"stage": "lead", "lead_source": "manual", "assigned_rm_ids": [w["ids"][A]]}, row
    assert log_count(a["oh_id"], "create") == 1
    assert one("direct", "SELECT COUNT(*) AS n FROM activity_log")["n"] == 2


def test_rm_edits_own():
    oh = world()["leads"][A]["oh_id"]
    r = client.patch(f"/api/direct/inventory/{oh}", headers=bearer(A), json={"stage": "follow_up", "follow_up_at": "2027-01-05"})
    assert r.status_code == 200, (r.status_code, r.get_json())
    row = one("direct", "SELECT stage, follow_up_at::text AS f FROM inventory WHERE oh_id = %s", (oh,))
    assert row == {"stage": "follow_up", "f": "2027-01-05"}, row
    assert log_count(oh, "stage_change") == 1 and log_count(oh, "update") == 1
    r = client.post(f"/api/direct/inventory/{oh}/notes", headers=bearer(A), json={"body": "called"})
    assert r.status_code == 201 and log_count(oh, "note_added") == 1, (r.status_code, r.get_json())


def test_scope_is_directs():
    w = world()
    a, b = w["leads"][A]["oh_id"], w["leads"][B]["oh_id"]
    # Pins parity with Direct, not a wish: Direct has no detail-level scope check (records.get_one serves any lead by id to
    # any of its users, and PATCH / notes accept another RM's lead). Ruling: keep it exactly.
    r = client.get(f"/api/direct/inventory/{b}", headers=bearer(A))
    assert r.status_code == 200 and r.get_json()["oh_id"] == b, (r.status_code, r.get_json())
    r = client.get("/api/direct/inventory", headers=bearer(A))
    assert r.status_code == 200, (r.status_code, r.get_json())
    items = r.get_json()["items"]
    assert [i["oh_id"] for i in items] == [a], items
    assert all(w["ids"][A] in i["assigned_rm_ids"] for i in items)
    r = client.get("/api/direct/inventory", headers=bearer(ADMIN))
    assert {i["oh_id"] for i in r.get_json()["items"]} == {a, b}


def test_home_has_no_tickets():
    world()
    for path in ("summary", "summary/quick"):
        r = client.get(f"/api/direct/home/{path}", headers=bearer(ADMIN))
        assert r.status_code == 200 and "unresolved_tickets" not in r.get_json(), (path, r.status_code, r.get_json())
        assert r.get_json()["todays_task"]["leads"]["total"] == 2, r.get_json()


def test_dates_as_each_app_writes_them():
    """Direct routes keep Flask's own date form (RFC 822, naive read as UTC), as Direct's app; ours stay ISO."""
    lead = world()["leads"][A]
    assert lead["created_at"].endswith(" GMT") and lead["follow_up_at"].endswith(" 00:00:00 GMT"), lead
    when, day = datetime(2026, 12, 26, 10, 30), date(2026, 12, 26)
    with app.test_request_context("/api/direct/visits/field-execs"):
        assert app.json.dumps([when, day]) == '["Sat, 26 Dec 2026 10:30:00 GMT", "Sat, 26 Dec 2026 00:00:00 GMT"]'
    for path in ("/api/units", "/api/directory"):
        with app.test_request_context(path):
            assert app.json.dumps([when, day]) == '["2026-12-26T10:30:00", "2026-12-26"]', path
    assert app.json.dumps(day) == '"2026-12-26"'     # no request at all (jobs)


def _run_jobs(switch: str | None):
    """Posts the two job-running routes with the job code replaced by recorders. switch = the value of both JOB_ variables."""
    calls = []
    with patch.object(maintenance, "run_supply_sync",
                      lambda **k: calls.append("supply_sync") or {"source_rows": 1, "matched": 1, "updated": 1}), \
            patch.object(maintenance, "assign_missing_batch",
                         lambda conn, mode, actor: calls.append(mode) or {"updated": 0, "scanned": 1, "remaining": 1}), \
            patch.dict(os.environ):
        for name in ("JOB_DIRECT_SUPPLY_SYNC", "JOB_DIRECT_ASSIGN_MISSING"):
            os.environ.pop(name, None)
            if switch is not None:
                os.environ[name] = switch
        answers = [client.post(f"/api/direct/inventory/{path}", headers=bearer(ADMIN), json=body) for path, body in
                   (("supply-sync", {}), ("assign-missing", {"mode": "missing"}), ("assign-missing", {}))]
    assert all(r.status_code == 200 for r in answers), [(r.status_code, r.get_json()) for r in answers]
    return calls, [r.get_json() for r in answers]


def _everything():
    return one("direct", "SELECT (SELECT json_agg(i ORDER BY id) FROM inventory i)::text AS i, "
                         "(SELECT COUNT(*) FROM activity_log) AS logs")


def test_job_routes_switched_off():
    world()
    seed("direct", "inventory", oh_id="NOBODY", city="Noida", society="Palm Grove", listing_link="https://x/n")
    before = _everything()
    off_sync = {"source_rows": 0, "matched": 0, "updated": 0, "switched_off": True}
    off_assign = {"updated": 0, "scanned": 0, "remaining": 0, "mode": "missing", "switched_off": True}
    for switch in (None, "0", "true"):
        calls, answers = _run_jobs(switch)
        assert calls == [] and answers == [off_sync, off_assign, off_assign], (switch, calls, answers)
    assert _everything() == before


def test_job_routes_switched_on():
    world()
    calls, answers = _run_jobs("1")
    assert calls == ["supply_sync", "missing", "missing"], calls
    assert not any("switched_off" in a for a in answers), answers


def test_reassign_unallocated_is_switched_too():
    """Reassign Leads picks the RM by the assign job's rules, not a person's choice: same switch. Admin-only stays."""
    world()
    calls = []
    post = lambda email: client.post("/api/direct/inventory/assign-missing", headers=bearer(email), json={"mode": "unallocated"})
    with patch.object(maintenance, "assign_missing_batch",
                      lambda conn, mode, actor: calls.append(mode) or {"updated": 0, "scanned": 1, "remaining": 1}), \
            patch.dict(os.environ):
        before = _everything()
        os.environ.pop("JOB_DIRECT_ASSIGN_MISSING", None)
        r = post(ADMIN)
        assert r.status_code == 200 and r.get_json() == {"updated": 0, "scanned": 0, "remaining": 0, "mode": "unallocated",
                                                        "switched_off": True}, (r.status_code, r.get_json())
        assert calls == [] and _everything() == before, calls
        assert post(A).status_code == 403
        os.environ["JOB_DIRECT_ASSIGN_MISSING"] = "1"
        r = post(ADMIN)
        assert r.status_code == 200 and "switched_off" not in r.get_json() and calls == ["unallocated"], (r.get_json(), calls)


def test_every_plain_read_answers():
    world()
    skip = {"/api/direct/geo/city-boundary"}   # asks OpenStreetMap
    for rule in app.url_map.iter_rules():
        if "GET" in rule.methods and rule.rule.startswith("/api/direct/") and "<" not in rule.rule and rule.rule not in skip:
            r = client.get(rule.rule, headers=bearer(ADMIN))
            assert r.status_code < 500, (rule.rule, r.status_code, r.get_data(as_text=True)[:300])
    assert client.get("/api/direct/geo/society-coords", headers=bearer(ADMIN)).get_json()["items"], "coordinates file not found"


if __name__ == "__main__":
    test_create()
    test_rm_edits_own()
    test_scope_is_directs()
    test_home_has_no_tickets()
    test_dates_as_each_app_writes_them()
    test_job_routes_switched_off()
    test_job_routes_switched_on()
    test_reassign_unallocated_is_switched_too()
    test_every_plain_read_answers()
    throwaway.reset()
    print("ok")
