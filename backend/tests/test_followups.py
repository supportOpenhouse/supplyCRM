"""Self-check for the follow-up dates API (api/followups.py), single and bulk (throwaway DB).
Run: python -m backend.tests.test_followups"""
import json
from datetime import datetime, timedelta, timezone

from backend import config, writes
from backend.api import auth, units as api_units
from backend.app import create_app
from backend.services import tracker
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user
from backend.tests.test_tracker import flat_with
from backend.tests.test_units import rec
from backend.tests.throwaway import one, seed

throwaway.use()
config.MEMBERS_READ_ONLY = ""    # the rules under the view-only switch (that one: test_access)
app = create_app()
client = app.test_client()


def H(email):
    return {"Authorization": "Bearer " + auth._issue_jwt({"email": email, "name": "x"})}


def setup():
    throwaway.use(); throwaway.reset()
    for e, n, role in (("asha@openhouse.in", "Asha K", "commenter"), ("lead@openhouse.in", "Lead L", "manager"), ("view@openhouse.in", "View V", "viewer")):
        seed_forms_user(e, name=n)
        seed("props", "dashboard_users", email=e, name=n, role=role)
    seed_direct_user("admin@openhouse.in", role="admin")
    for uid, owner in (("F1", "Asha K"), ("F2", "Someone Else"), ("F3", "Asha K"), ("LEGACY-1", "Asha K")):
        seed("props", "properties", uid=uid, assigned_by=owner, city="Gurgaon")
    mk = lambda uid, owner, tower, legacy=False: flat_with(rec("F", uid, "Negotiation", tower=tower, owner=owner, field_exec=None, legacy=legacy))
    flats = [mk("F1", "Asha K", "A"), mk("F2", "Someone Else", "B"), mk("F3", "Asha K", "D"), mk("LEGACY-1", "Asha K", "C", True)]
    data = {"by_ref": {r["ref"].upper(): f for f in flats for r in f["records"]}}
    api_units._data = lambda: data


def put(email, ref, date):
    return client.put(f"/api/followups/{ref}", json={"date": date}, headers=H(email))


def dates(uid="F1"):
    return one("props", "SELECT followup_dates FROM properties WHERE uid = %s", (uid,))["followup_dates"]


def set_dates(uid, entries):
    from psycopg2.extras import Json
    one("props", "UPDATE properties SET followup_dates = %s WHERE uid = %s RETURNING 1", (Json(entries), uid))


def old(email, secs=60):
    return (datetime.now(timezone.utc) - timedelta(seconds=secs)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def test_append_replace_and_shape():
    setup()
    r = put("asha@openhouse.in", "F1", "2026-12-30")
    assert r.status_code == 200, r.get_json()
    d = dates()
    assert len(d) == 1 and sorted(d[0]) == ["date", "set_at", "set_by"] and d[0]["set_by"] == "asha@openhouse.in" and d[0]["date"] == "2026-12-30"
    assert d[0]["set_at"].endswith("Z") and len(d[0]["set_at"]) == 24      # 2026-12-23T08:30:12.345Z
    put("asha@openhouse.in", "F1", "2026-12-31")                           # same person, < 8 s: replaced
    d = dates()
    assert [e["date"] for e in d] == ["2026-12-31"]
    put("admin@openhouse.in", "F1", "2027-01-05")                          # another person, < 8 s: appended (Review Focus 3)
    d = dates()
    assert [(e["date"], e["set_by"]) for e in d] == [("2026-12-31", "asha@openhouse.in"), ("2027-01-05", "admin@openhouse.in")]
    set_dates("F1", [{"date": "2027-01-05", "set_by": "asha@openhouse.in", "set_at": old("a")}])
    put("asha@openhouse.in", "F1", "2027-01-06")                           # same person, but older than 8 s: appended
    assert len(dates()) == 2
    set_dates("F1", json.dumps([{"date": "x"}]))                          # jsonb string: parsed
    one("props", "UPDATE properties SET followup_dates = '\"[]\"'::jsonb WHERE uid = 'F1' RETURNING 1")
    assert put("asha@openhouse.in", "F1", "2027-01-07").status_code == 200 and len(dates()) == 1
    assert one("direct", "SELECT count(*) n FROM supplycrm_changes")["n"] >= 1


def test_log_and_clear():
    setup()
    put("asha@openhouse.in", "F1", "2026-12-30")
    set_dates("F1", [{"date": "2026-12-30", "set_by": "asha@openhouse.in", "set_at": old("a")}])
    assert put("asha@openhouse.in", "F1", "").status_code == 200           # clear
    assert [e["date"] for e in dates()] == ["2026-12-30", ""]
    from backend import db
    conn = db.get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT action, category, dashboard, details FROM activity_logs WHERE uid = 'F1' ORDER BY id")
            logs = cur.fetchall()
    finally:
        conn.close()
    assert len(logs) == 2 and all((l["action"], l["category"], l["dashboard"]) == ("followup_date_changed", "date", "Supply CRM") for l in logs)
    assert logs[1]["details"]["new"] == "" and logs[1]["details"]["old"] == "2026-12-30" and logs[1]["details"]["field"] == "followup_date"
    assert logs[0]["details"]["old"] == "" and logs[0]["details"]["source"] == "supply_crm"


def test_validation_and_rights():
    setup()
    for bad in ("2026-1-5", "tomorrow", "2026-12-30 ", None, 5):
        assert client.put("/api/followups/F1", json={"date": bad}, headers=H("asha@openhouse.in")).status_code == 400, bad
    assert client.put("/api/followups/F1", json={}, headers=H("asha@openhouse.in")).status_code == 400
    r = put("view@openhouse.in", "F1", "2026-12-30")
    assert r.status_code == 403 and r.get_json()["error"] == "Viewers cannot make edits"
    assert put("asha@openhouse.in", "F2", "2026-12-30").status_code == 403    # outside scope
    assert put("asha@openhouse.in", "NOPE", "2026-12-30").status_code == 404
    assert dates("F2") is None or dates("F2") == []
    g = client.get("/api/followups/F1", headers=H("asha@openhouse.in")).get_json()
    assert g == {"history": [], "can_edit": True, "linked": True}
    put("asha@openhouse.in", "F1", "2026-12-30")
    g = client.get("/api/followups/F1", headers=H("asha@openhouse.in")).get_json()
    assert g["can_edit"] is True and g["history"][0]["date"] == "2026-12-30"
    assert client.get("/api/followups/F1", headers=H("view@openhouse.in")).status_code == 403   # outside scope


def legacy_value():
    return one("props", "SELECT value FROM legacy_edits WHERE uid = 'LEGACY-1' AND field = 'followup_dates'")


def test_legacy():
    setup()
    assert put("asha@openhouse.in", "LEGACY-1", "2026-12-30").status_code == 200
    v = legacy_value()["value"]
    got = json.loads(v)
    assert v == json.dumps(got, separators=(",", ":"), ensure_ascii=False) and v.startswith('[{"date":"2026-12-30","set_by":"asha@openhouse.in","set_at":"')
    assert one("props", "SELECT updated_at FROM legacy_edits WHERE uid = 'LEGACY-1' AND field = 'followup_dates'")["updated_at"] is not None
    assert one("props", "SELECT count(*) n FROM activity_logs WHERE uid = 'LEGACY-1' AND action = 'followup_date_changed'")["n"] == 1
    put("asha@openhouse.in", "LEGACY-1", "2026-12-31")                     # same person < 8 s: replaced
    assert [e["date"] for e in json.loads(legacy_value()["value"])] == ["2026-12-31"]
    put("admin@openhouse.in", "LEGACY-1", "2027-01-02")
    assert len(json.loads(legacy_value()["value"])) == 2
    assert client.get("/api/followups/LEGACY-1", headers=H("asha@openhouse.in")).get_json()["history"][1]["date"] == "2027-01-02"
    assert client.get("/api/followups/LEGACY-1", headers=H("asha@openhouse.in")).get_json()["can_edit"] is True


def test_legacy_read_failure_refuses_and_keeps_history():
    setup()
    put("asha@openhouse.in", "LEGACY-1", "2026-12-30")
    before = legacy_value()["value"]
    logs = one("props", "SELECT count(*) n FROM activity_logs")["n"]
    real = tracker.legacy_value
    def boom(cur, uid, field, lock=False):
        raise RuntimeError("read failed")
    tracker.legacy_value = boom
    try:
        assert put("admin@openhouse.in", "LEGACY-1", "2027-01-02").status_code == 500    # refused, not swallowed
    finally:
        tracker.legacy_value = real
    assert legacy_value()["value"] == before and one("props", "SELECT count(*) n FROM activity_logs")["n"] == logs
    one("props", "UPDATE legacy_edits SET value = 'not json' WHERE uid = 'LEGACY-1' AND field = 'followup_dates' RETURNING 1")
    r = put("admin@openhouse.in", "LEGACY-1", "2027-01-02")
    assert r.status_code == 409 and r.get_json()["error"] == "Follow-up history unreadable" and legacy_value()["value"] == "not json"


def bulk(email, refs, date="2027-02-01"):
    return client.post("/api/followups/bulk", json={"refs": refs, "date": date}, headers=H(email))


def test_bulk():
    setup()
    assert bulk("asha@openhouse.in", ["F1"]).status_code == 403            # admins only
    assert bulk("lead@openhouse.in", ["F1"]).status_code == 403
    assert bulk("admin@openhouse.in", [f"X{i}" for i in range(51)]).status_code == 400
    assert bulk("admin@openhouse.in", []).status_code == 400
    assert bulk("admin@openhouse.in", ["F1"], "2027-2-1").status_code == 400
    assert bulk("admin@openhouse.in", ["F1"], "").status_code == 400
    set_dates("F1", [{"date": "2026-12-01", "set_by": "asha@openhouse.in", "set_at": old("a", 1)}])   # < 8 s: bulk never replaces
    r = bulk("admin@openhouse.in", ["F1", "F3", "LEGACY-1", "NOPE", "F1"])
    assert r.status_code == 200, r.get_json()
    out = r.get_json()
    assert sorted(out["updated"]) == ["F1", "F3", "LEGACY-1"] and [s["ref"] for s in out["skipped"]] == ["NOPE"]
    d = dates("F1")
    assert [e["date"] for e in d] == ["2026-12-01", "2027-02-01"] and d[1]["set_by"] == "admin@openhouse.in"
    assert dates("F3")[0]["set_at"] == d[1]["set_at"]                      # one shared entry
    assert [e["date"] for e in json.loads(legacy_value()["value"])] == ["2027-02-01"]
    n = one("props", "SELECT count(*) n, min(details->>'source') s, max(details->>'source') s2, min(dashboard) d FROM activity_logs WHERE action = 'followup_date_changed'")
    assert n["n"] == 3 and n["s"] == n["s2"] == "supply_crm_bulk" and n["d"] == "Supply CRM"
    assert one("props", "SELECT details->>'old' o FROM activity_logs WHERE uid = 'F1'")["o"] == "2026-12-01"


def test_bulk_skips_out_of_scope_and_no_forms():
    setup()
    api_units._data()["by_ref"]["OH9"] = flat_with(rec("D", "OH9", "New", tower="Z", owner="Asha K"))     # no Forms record
    r = bulk("admin@openhouse.in", ["F2", "OH9"]).get_json()
    assert r["updated"] == ["F2"] and [s["ref"] for s in r["skipped"]] == ["OH9"]
    real = tracker.target
    def deny(p, ref):
        if ref == "F3":
            raise PermissionError("Not your flat: F3")
        return real(p, ref)
    tracker.target = deny
    try:
        r = bulk("admin@openhouse.in", ["F1", "F3"]).get_json()
    finally:
        tracker.target = real
    assert r["updated"] == ["F1"] and r["skipped"][0]["ref"] == "F3" and (dates("F3") is None or dates("F3") == [])


def test_writes_run_rolls_back():
    setup()
    def fn(cur):
        cur.execute("UPDATE properties SET city = 'X' WHERE uid = 'F1'")
        raise RuntimeError("boom")
    try:
        writes.run("props", fn)
    except RuntimeError:
        pass
    else:
        raise AssertionError("writes.run swallowed the error")
    assert one("props", "SELECT city FROM properties WHERE uid = 'F1'")["city"] == "Gurgaon"
    before = one("direct", "SELECT count(*) n FROM supplycrm_changes")["n"]
    assert writes.run("props", lambda cur: 7, change=[("F", "F1"), ("F", "F2")]) == 7
    assert one("direct", "SELECT count(*) n FROM supplycrm_changes")["n"] == before + 2


def test_reads_for_flats_seen_through_other_portals():
    setup()
    put("asha@openhouse.in", "F1", "2026-12-30")
    d = seed_direct_user("rm@openhouse.in", role="rm")
    api_units._data()["by_ref"]["F1"]["records"].append({"kind": "D", "ref": "D1", "city": "Gurgaon", "assigned_rm_ids": [d["id"]]})
    g = client.get("/api/followups/F1", headers=H("rm@openhouse.in")).get_json()
    assert g["can_edit"] is False and g["linked"] is True and g["history"][0]["date"] == "2026-12-30"
    assert put("rm@openhouse.in", "F1", "2027-01-01").status_code in (403,)
    api_units._data()["by_ref"]["OH9"] = flat_with(rec("D", "OH9", "New", tower="Z", owner="Asha K"))
    assert client.get("/api/followups/OH9", headers=H("admin@openhouse.in")).get_json() == {"history": [], "can_edit": False, "linked": False}


def test_missing_row_unreadable_get_and_ascii_digits():
    setup()
    one("props", "DELETE FROM properties WHERE uid = 'F3' RETURNING 1")
    assert put("admin@openhouse.in", "F3", "2026-12-30").status_code == 404
    r = bulk("admin@openhouse.in", ["F1", "F3"]).get_json()
    assert r["updated"] == ["F1"] and r["skipped"][0]["ref"] == "F3"
    assert put("admin@openhouse.in", "F1", "\u0662\u0660\u0662\u0666-\u0661\u0662-\u0663\u0660").status_code == 400   # Arabic-Indic digits
    one("props", "INSERT INTO legacy_edits (uid, field, value, updated_at) VALUES ('LEGACY-1', 'followup_dates', 'junk', NOW()) RETURNING 1")
    assert client.get("/api/followups/LEGACY-1", headers=H("admin@openhouse.in")).status_code == 409


def _blocked(cur) -> bool:
    import psycopg2
    cur.execute("SET lock_timeout = '300ms'")
    try:
        tracker.legacy_value(cur, "LEGACY-1", "followup_dates", lock=True)
    except psycopg2.errors.LockNotAvailable:
        return True
    return False


def test_legacy_read_locks_and_placeholder_rolls_back():
    setup()
    for existing in (False, True):
        if existing:
            put("asha@openhouse.in", "LEGACY-1", "2026-12-30")
        a = throwaway._connect("props")
        try:
            with a.cursor() as cur:
                tracker.legacy_value(cur, "LEGACY-1", "followup_dates", lock=True)
            b = throwaway._connect("props")
            try:
                with b.cursor() as cur:
                    assert _blocked(cur), f"second writer was not blocked (existing={existing})"
            finally:
                b.close()
            a.rollback()
        finally:
            a.close()
        assert (legacy_value() is not None) == existing        # no placeholder left behind when the first writer fails

    def fail(cur):
        tracker.legacy_value(cur, "LEGACY-2", "followup_dates", lock=True)
        raise RuntimeError("boom")
    try:
        writes.run("props", fail)
    except RuntimeError:
        pass
    else:
        raise AssertionError("not raised")
    assert one("props", "SELECT 1 FROM legacy_edits WHERE uid = 'LEGACY-2'") is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
