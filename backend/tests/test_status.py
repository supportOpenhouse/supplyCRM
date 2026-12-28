"""Self-check for the status override (api/status.py) on the throwaway DB.
Run: python -m backend.tests.test_status"""
from backend import config, db
from backend.api import status as status_api, units as api_units
from backend.app import create_app
from backend.services import cp_mirror, tracker
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user
from backend.tests.test_tracker import flat_with
from backend.tests.test_tracker_fields import H
from backend.tests.test_units import rec
from backend.tests.throwaway import one, seed

throwaway.use()
config.MEMBERS_READ_ONLY = ""    # the rules under the view-only switch (that one: test_access)
app = create_app()
client = app.test_client()
LOCKED = "This lead is Cancelled Post Token — its stage is locked and cannot be changed."
CP_ID = "OHLGC0001"


def setup():
    throwaway.use(); throwaway.reset()
    for e, n, role in (("asha@openhouse.in", "Asha K", "commenter"), ("view@openhouse.in", "View V", "viewer"), ("admin@openhouse.in", "Boss B", "admin")):
        seed_forms_user(e, name=n)
        seed("props", "dashboard_users", email=e, name=n, role=role)
    seed_direct_user("admin@openhouse.in", role="admin")
    flats = []
    for uid, legacy in (("F1", False), ("F2", False), ("LEGACY-1", True)):
        if not legacy:
            seed("props", "properties", uid=uid, assigned_by="Asha K", city="Gurgaon", lead_id=CP_ID if uid == "F1" else None, visit_submitted_at="2026-12-01",
                 visit_date_history={"cancelled_on": "2026-12-10T09:00:00.000Z"} if uid == "F2" else None)   # GET /api/tracker reads these from the DB
        flats.append(flat_with(rec("F", uid, "Negotiation", tower=uid, owner="Asha K", field_exec=None, legacy=legacy, status="Visit Completed", cancelled_on="2026-12-10T09:00:00.000Z" if uid == "F2" else None)))
    data = {"by_ref": {r["ref"].upper(): f for f in flats for r in f["records"]}, "raw": {"legacy_sheet": {}}}
    api_units._data = lambda: data
    cp = seed("cp", "channel_partners", cp_code="C1", name="CP", phone="9999999999")["id"]
    return seed("cp", "submissions", public_id=CP_ID, forms_uid="F1", status="Visit Completed", cp_id=cp, society_name="S")["id"]


def put(email, ref, value):
    return client.put(f"/api/status/{ref}", json={"value": value}, headers=H(email))


def prop(uid="F1"):
    return one("props", "SELECT status_override, status_override_at, is_token_refunded FROM properties WHERE uid = %s", (uid,))


def status_logs(uid="F1"):
    conn = throwaway._connect("props")
    with conn, conn.cursor() as cur:
        cur.execute("SELECT action, category, dashboard, details FROM activity_logs WHERE uid = %s AND action = 'status_changed' ORDER BY id", (uid,))
        out = cur.fetchall()
    conn.close()
    return out


def test_write_log_and_mirror():
    sid = setup()
    before = one("props", "SELECT now() AT TIME ZONE 'UTC' AS t")["t"]
    r = put("asha@openhouse.in", "F1", "Negotiation")
    assert r.status_code == 200 and r.get_json() == {"ok": True, "mirror": "updated"}, r.get_json()
    p = prop()
    assert p["status_override"] == "Negotiation" and p["is_token_refunded"] is False
    assert before <= p["status_override_at"] <= one("props", "SELECT now() AT TIME ZONE 'UTC' AS t")["t"], p   # NOW(), naive UTC
    ls = status_logs()
    assert len(ls) == 1 and ls[0]["category"] == "status" and ls[0]["dashboard"] == "Supply CRM"
    d = ls[0]["details"]
    assert d["field"] == "status" and d["old"] == "" and d["new"] == "Negotiation" and d["source"] == "supply_crm" and "timestamp_ist" in d, d
    # the trigger moved cp_inventory_status inside our transaction; the mirror copied it with one event
    cis = one("props", "SELECT supply_status, cp_status FROM cp_inventory_status WHERE uid = 'F1'")
    assert cis == {"supply_status": "Negotiation", "cp_status": "Offer"}, cis
    s = one("cp", "SELECT status, status_reason FROM submissions WHERE id = %s", (sid,))
    assert s == {"status": "Offer", "status_reason": "Negotiation"}, s
    ev = one("cp", "SELECT kind, from_status, to_status, text, actor_cp_id, actor_rm_id FROM submission_events WHERE submission_id = %s", (sid,))
    assert ev == {"kind": "status_change", "from_status": "Visit Completed", "to_status": "Offer", "text": cp_mirror.EVENT_TEXT,
                  "actor_cp_id": None, "actor_rm_id": None}, ev
    # same value again: stored, no new log, mirror has nothing to do
    r = put("asha@openhouse.in", "F1", "Negotiation")
    assert r.get_json() == {"ok": True, "mirror": "same"} and len(status_logs()) == 1
    # a reason-only change (Followup -> Offer too): reason updated, no event
    assert put("asha@openhouse.in", "F1", "Followup").get_json()["mirror"] == "updated"
    assert one("cp", "SELECT status, status_reason FROM submissions WHERE id = %s", (sid,)) == {"status": "Offer", "status_reason": "Followup"}
    assert one("cp", "SELECT count(*) n FROM submission_events")["n"] == 1
    assert len(status_logs()) == 2 and status_logs()[1]["details"]["old"] == "Negotiation"
    assert one("direct", "SELECT count(*) n FROM supplycrm_changes WHERE kind = 'C' AND ref = %s", (CP_ID,))["n"] >= 1


def test_values_and_rights():
    setup()
    for bad in ("Cancelled Post Token", "Token Requested", "Visit Cancelled", "", None, "negotiation"):
        r = put("admin@openhouse.in", "F1", bad)
        assert r.status_code == 400, (bad, r.get_json())
    assert prop()["status_override"] == "" and not prop()["is_token_refunded"]
    r = put("view@openhouse.in", "F1", "Negotiation")
    assert r.status_code == 403 and r.get_json()["error"] == "Viewers cannot make edits"
    assert put("admin@openhouse.in", "NOPE", "Negotiation").status_code == 404
    assert "Cancelled Post Token" not in tracker.MANUAL_STATUSES and len(tracker.MANUAL_STATUSES) == 9
    for s in tracker.MANUAL_STATUSES:
        assert put("admin@openhouse.in", "F2", s).status_code == 200, s
        assert prop("F2")["is_token_refunded"] is False                         # never set True from here
    assert put("admin@openhouse.in", "F2", "Negotiation").get_json()["mirror"] == "no_cp"   # F2 has no CP lead


def test_lock():
    setup()
    for cols in ({"is_token_refunded": True}, {"is_token_refunded": False, "status_override": "Cancelled Post Token"}):
        conn = throwaway._connect("props")
        with conn, conn.cursor() as cur:
            cur.execute("UPDATE properties SET is_token_refunded = %s, status_override = %s WHERE uid = 'F1'",
                        (cols["is_token_refunded"], cols.get("status_override")))
        conn.close()
        before = prop()
        r = put("admin@openhouse.in", "F1", "Negotiation")
        assert r.status_code == 403 and r.get_json()["error"] == LOCKED, r.get_json()
        assert prop() == before and not status_logs()


def test_lock_error_refuses():
    setup()
    real = status_api._locked
    status_api._locked = lambda row: 1 / 0
    try:
        r = put("admin@openhouse.in", "F1", "Negotiation")
    finally:
        status_api._locked = real
    assert r.status_code == 403 and r.get_json()["error"] == LOCKED, r.get_json()
    assert prop()["status_override"] == "" and prop()["is_token_refunded"] is False and not status_logs()
    # a NULL is_token_refunded is not a refund, and does not crash the guard
    conn = throwaway._connect("props")
    with conn, conn.cursor() as cur:
        cur.execute("UPDATE properties SET is_token_refunded = NULL WHERE uid = 'F1'")
    conn.close()
    assert put("admin@openhouse.in", "F1", "Negotiation").status_code == 200 and prop()["is_token_refunded"] is False


def test_mirror_failure_does_not_fail_the_request():
    sid = setup()
    db_real = db.get_cp_write_conn
    db.get_cp_write_conn = lambda: 1 / 0
    try:
        r = put("admin@openhouse.in", "F1", "Negotiation")
    finally:
        db.get_cp_write_conn = db_real
    assert r.status_code == 200 and r.get_json() == {"ok": True, "mirror": "error"}, r.get_json()
    assert prop()["status_override"] == "Negotiation"
    assert one("cp", "SELECT status FROM submissions WHERE id = %s", (sid,))["status"] == "Visit Completed"


def test_legacy():
    setup()
    seen = []
    real = tracker.legacy_value
    tracker.legacy_value = lambda cur, uid, field, lock=False: (seen.append(lock), real(cur, uid, field, lock))[1]
    try:
        r = put("asha@openhouse.in", "LEGACY-1", "Followup")
        assert r.status_code == 200 and r.get_json() == {"ok": True, "mirror": None}, r.get_json()
        assert one("props", "SELECT value FROM legacy_edits WHERE uid = 'LEGACY-1' AND field = 'status_override'")["value"] == "Followup"
        assert put("asha@openhouse.in", "LEGACY-1", "Followup").status_code == 200                 # same: no second log
        ls = status_logs("LEGACY-1")
        assert len(ls) == 1 and ls[0]["details"]["old"] == "" and ls[0]["details"]["new"] == "Followup"
        conn = throwaway._connect("props")
        with conn, conn.cursor() as cur:
            cur.execute("UPDATE legacy_edits SET value = 'Cancelled Post Token' WHERE uid = 'LEGACY-1' AND field = 'status_override'")
        conn.close()
        r = put("asha@openhouse.in", "LEGACY-1", "Negotiation")
        assert r.status_code == 403 and r.get_json()["error"] == LOCKED
        assert one("props", "SELECT value FROM legacy_edits WHERE uid = 'LEGACY-1' AND field = 'status_override'")["value"] == "Cancelled Post Token"
    finally:
        tracker.legacy_value = real
    assert seen and all(seen)


def test_get_exposes_status():
    setup()
    g = client.get("/api/tracker/F1", headers=H("asha@openhouse.in")).get_json()
    assert g["can"]["status_override"] is True and g["status"] == "Visit Completed" and g["manual_statuses"] == list(tracker.MANUAL_STATUSES), g
    assert g["cancelled_on"] is None
    assert client.get("/api/tracker/F2", headers=H("asha@openhouse.in")).get_json()["cancelled_on"] == "2026-12-10T09:00:00.000Z"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
