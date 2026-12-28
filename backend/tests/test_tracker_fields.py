"""Self-check for the Tracker's single-field edits (api/tracker_fields.py) on the throwaway DB.
Run: python -m backend.tests.test_tracker_fields"""
import threading
import time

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
VIEW, COMM, MGR = "Viewers cannot make edits", "Commenters can only edit comments and status", "Managers can edit comments, status, and POC only"
OFFER, SCORE = "Only admins can edit offer price", "Only Rahool can edit Property Score / Price Score"
VALUES = {"assigned_by": "NEW POC", "is_high_priority": True, "pricing_comments": "cheap", "offer_price": "95", "supply_dash_brokerage": "1%",
          "property_score": "7", "price_score": "8"}


def H(email):
    return {"Authorization": "Bearer " + auth._issue_jwt({"email": email, "name": "x"})}


def setup():
    throwaway.use(); throwaway.reset()
    for e, n, role in (("asha@openhouse.in", "Asha K", "commenter"), ("lead@openhouse.in", "Lead L", "manager"), ("view@openhouse.in", "View V", "viewer"),
                       ("rahool@openhouse.in", "Rahool R", "commenter"), ("admin@openhouse.in", "Boss B", "admin")):
        seed_forms_user(e, name=n)
        seed("props", "dashboard_users", email=e, name=n, role=role)
    seed_direct_user("admin@openhouse.in", role="admin")
    seed("props", "dashboard_users", email="x.y2@openhouse.in", name="  ", role="commenter")
    seed_forms_user("dn@openhouse.in", name="Dee Forms")
    seed("props", "dashboard_users", email="dn@openhouse.in", name="Dee Dash", role="commenter")      # Forms name differs: Forms name is offered
    seed("props", "dashboard_users", email="z@openhouse.in", name="Zed", role="viewer")
    flats = []
    for uid, owner, legacy in (("F1", "Asha K", False), ("F2", "Someone Else", False), ("F6", "Lead L", False), ("F7", "Rahool R", False), ("F8", "Boss B", False),
                               ("LEGACY-1", "Asha K", True)):
        seed("props", "properties", uid=uid, assigned_by=owner, city="Gurgaon")
        flats.append(flat_with(rec("F", uid, "Negotiation", tower=uid, owner=owner, field_exec=None, legacy=legacy, status="Negotiation", cancelled_on=None)))
    data = {"by_ref": {r["ref"].upper(): f for f in flats for r in f["records"]},
            "raw": {"legacy_sheet": {"LEGACY-1": {"uid": "LEGACY-1", "assignedBy": "Asha K", "city": "Gurgaon", "offerPrice": "90"}}}}
    api_units._data = lambda: data


def put(email, ref, field, value):
    return client.put(f"/api/tracker/{ref}/{field}", json={"value": value}, headers=H(email))


def row(uid="F1"):
    return one("props", "SELECT assigned_by, is_high_priority, pricing_comments, pricing_comments_at, offer_price, supply_dash_brokerage, property_score, price_score "
                        "FROM properties WHERE uid = %s", (uid,))


def logs(uid="F1"):
    conn = throwaway._connect("props")
    with conn, conn.cursor() as cur:
        cur.execute("SELECT action, category, dashboard, details FROM activity_logs WHERE uid = %s ORDER BY id", (uid,))
        out = cur.fetchall()
    conn.close()
    return out


def test_each_field_stored_and_logged():
    setup()
    for field, value in VALUES.items():
        r = put("rahool@openhouse.in", "F7", field, value) if "score" in field else put("admin@openhouse.in", "F1", field, value)
        assert r.status_code == 200, (field, r.get_json())
    got = {**row(), **{k: v for k, v in row("F7").items() if "score" in k}}
    assert got["assigned_by"] == "NEW POC" and got["is_high_priority"] is True and got["pricing_comments"] == "cheap" and got["offer_price"] == "95"
    assert got["supply_dash_brokerage"] == "1%" and got["property_score"] == "7" and got["price_score"] == "8"
    assert got["pricing_comments_at"] is not None
    ls = {l["action"]: l for l in logs() + logs("F7")}
    assert ls["poc_changed"]["category"] == "assignment" and ls["poc_changed"]["details"]["field"] == "poc" and ls["poc_changed"]["details"]["old"] == "Asha K" and ls["poc_changed"]["details"]["new"] == "NEW POC"
    assert ls["comment_changed"]["category"] == "comment" and ls["comment_changed"]["details"]["field"] == "pricing_comments"
    assert ls["priority_changed"]["category"] == "flag" and ls["priority_changed"]["details"]["flagged"] is True and "old" not in ls["priority_changed"]["details"]
    assert ls["field_changed"]["category"] == "edit"
    assert all(l["dashboard"] == "Supply CRM" and l["details"]["source"] == "supply_crm" and "timestamp_ist" in l["details"] for l in ls.values())


def test_blank_is_empty_text_never_null_and_no_log_without_change():
    setup()
    assert put("asha@openhouse.in", "F1", "pricing_comments", None).status_code == 200
    got = row()
    assert got["pricing_comments"] == "" and got["pricing_comments_at"] is not None           # NULL -> '' is a change from NULL? no log, but still stored
    n = len(logs())
    assert put("asha@openhouse.in", "F1", "pricing_comments", "").status_code == 200           # same value: stored, no new log
    assert len(logs()) == n
    put("admin@openhouse.in", "F1", "is_high_priority", "true")
    assert row()["is_high_priority"] is True and len([l for l in logs() if l["action"] == "priority_changed"]) == 1
    put("admin@openhouse.in", "F1", "is_high_priority", True)                                    # no flip: no log
    assert len([l for l in logs() if l["action"] == "priority_changed"]) == 1
    put("admin@openhouse.in", "F1", "is_high_priority", "yes")                                   # not true / "true": false
    assert row()["is_high_priority"] is False and [l for l in logs() if l["action"] == "priority_changed"][-1]["details"]["flagged"] is False
    assert one("direct", "SELECT count(*) n FROM supplycrm_changes")["n"] >= 1


def test_permission_matrix():
    setup()
    # (email, ref): viewer, commenter, manager, admin, rahool
    who = {"viewer": ("view@openhouse.in", "F1"), "commenter": ("asha@openhouse.in", "F1"), "manager": ("lead@openhouse.in", "F6"),
           "admin": ("admin@openhouse.in", "F1"), "rahool": ("rahool@openhouse.in", "F7")}
    want = {
        "assigned_by": {"viewer": VIEW, "commenter": COMM, "manager": None, "admin": None, "rahool": COMM},
        "is_high_priority": {"viewer": VIEW, "commenter": COMM, "manager": MGR, "admin": None, "rahool": COMM},
        "pricing_comments": {"viewer": VIEW, "commenter": None, "manager": None, "admin": None, "rahool": None},
        "offer_price": {"viewer": VIEW, "commenter": OFFER, "manager": OFFER, "admin": None, "rahool": OFFER},
        "supply_dash_brokerage": {"viewer": VIEW, "commenter": None, "manager": None, "admin": None, "rahool": None},
        "property_score": {"viewer": VIEW, "commenter": SCORE, "manager": SCORE, "admin": SCORE, "rahool": None},
        "price_score": {"viewer": VIEW, "commenter": SCORE, "manager": SCORE, "admin": SCORE, "rahool": None},
    }
    for field, by in want.items():
        for name, expected in by.items():
            email, ref = who[name]
            r = put(email, ref, field, "v1")
            if expected is None:
                assert r.status_code == 200, (field, name, r.get_json())
            else:
                assert r.status_code == 403 and r.get_json()["error"] == expected, (field, name, r.status_code, r.get_json())
    # the viewer is checked before scope; the viewer's flat F1 is outside his scope too
    assert put("asha@openhouse.in", "F2", "pricing_comments", "x").status_code == 403           # out of scope
    assert not row("F2")["pricing_comments"]
    r = put("admin@openhouse.in", "F1", "poc_comments", "x")                                    # not ported
    assert r.status_code == 400 and r.get_json()["error"] == "Invalid field: poc_comments"
    assert put("view@openhouse.in", "F1", "nonsense", "x").status_code == 400                   # unknown field beats the viewer check
    assert put("admin@openhouse.in", "NOPE", "offer_price", "1").status_code == 404
    assert client.put("/api/tracker/F1/offer_price", json={"value": ["x"]}, headers=H("admin@openhouse.in")).status_code == 400


def test_old_value_from_locked_row():
    setup()
    a = throwaway._connect("props")
    a.cursor().execute("UPDATE properties SET offer_price = 'LOCKED-OLD' WHERE uid = 'F1'")   # uncommitted: the writer must wait for it
    out = {}
    t = threading.Thread(target=lambda: out.update(r=put("admin@openhouse.in", "F1", "offer_price", "NEW")))
    t.start(); time.sleep(0.6)
    assert t.is_alive()
    a.commit(); a.close(); t.join(5)
    assert out["r"].status_code == 200
    d = [l for l in logs() if l["action"] == "field_changed"][0]["details"]
    assert d["old"] == "LOCKED-OLD" and d["new"] == "NEW" and d["field"] == "offer_price", d


def test_legacy():
    setup()
    seen = []
    real = tracker.legacy_value
    tracker.legacy_value = lambda cur, uid, field, lock=False: (seen.append(lock), real(cur, uid, field, lock))[1]
    try:
        assert put("admin@openhouse.in", "LEGACY-1", "is_high_priority", True).status_code == 200
        assert one("props", "SELECT value FROM legacy_edits WHERE uid = 'LEGACY-1' AND field = 'is_high_priority'")["value"] == "true"
        assert put("admin@openhouse.in", "LEGACY-1", "is_high_priority", False).status_code == 200
        assert one("props", "SELECT value FROM legacy_edits WHERE uid = 'LEGACY-1' AND field = 'is_high_priority'")["value"] == ""
        assert put("asha@openhouse.in", "LEGACY-1", "pricing_comments", "hello").status_code == 200
        assert one("props", "SELECT value FROM legacy_edits WHERE uid = 'LEGACY-1' AND field = 'pricing_comments'")["value"] == "hello"
        assert put("asha@openhouse.in", "LEGACY-1", "supply_dash_brokerage", None).status_code == 200
        assert one("props", "SELECT value FROM legacy_edits WHERE uid = 'LEGACY-1' AND field = 'supply_dash_brokerage'")["value"] == ""
    finally:
        tracker.legacy_value = real
    assert seen and all(seen)                                                                 # every legacy read locks
    ls = [l for l in logs("LEGACY-1") if l["action"] == "priority_changed"]
    assert len(ls) == 2 and ls[0]["details"]["field"] == "is_high_priority" and ls[0]["details"]["new"] is True and ls[1]["details"]["new"] == "" and ls[1]["details"]["old"] == "true"
    assert [l for l in logs("LEGACY-1") if l["action"] == "comment_changed"][0]["details"]["old"] == ""
    assert one("props", "SELECT count(*) n FROM activity_logs WHERE uid = 'LEGACY-1' AND action = 'field_changed'")["n"] == 0   # blank -> blank


def test_get_and_poc_options():
    setup()
    g = client.get("/api/tracker/F1", headers=H("asha@openhouse.in")).get_json()
    assert g["can"] == {"assigned_by": False, "is_high_priority": False, "pricing_comments": True, "offer_price": False,
                        "supply_dash_brokerage": True, "property_score": False, "price_score": False, "status_override": True}, g
    assert set(g["values"]) == set(VALUES)
    g = client.get("/api/tracker/F1", headers=H("admin@openhouse.in")).get_json()
    assert g["can"]["assigned_by"] and g["can"]["is_high_priority"] and g["can"]["offer_price"] and not g["can"]["property_score"]
    assert client.get("/api/tracker/F2", headers=H("asha@openhouse.in")).status_code == 403
    assert client.get("/api/tracker/NOPE", headers=H("asha@openhouse.in")).status_code == 404
    r = client.get("/api/tracker/poc-options", headers=H("admin@openhouse.in"))
    assert r.status_code == 200 and r.get_json() == ["Asha K", "Dee Forms", "Lead L", "Rahool R", "X Y"], r.get_json()   # commenters + managers, nameFromEmail for a blank name
    assert client.get("/api/tracker/poc-options", headers=H("lead@openhouse.in")).status_code == 200
    r = client.get("/api/tracker/poc-options", headers=H("asha@openhouse.in"))
    assert r.status_code == 403 and r.get_json()["error"] == "Access denied"


def test_get_reads_the_db_not_the_cache():
    """A value changed outside our API (the Tracker, while it is live) is what GET returns, not the cached record's."""
    setup()
    conn = throwaway._connect("props")
    with conn, conn.cursor() as cur:
        cur.execute("""UPDATE properties SET pricing_comments = 'from the Tracker', pricing_comments_at = '2026-12-22 10:00', offer_price = '99',
                       assigned_by = 'Lead L', is_high_priority = true WHERE uid = 'F1'""")
        cur.execute("INSERT INTO legacy_edits (uid, field, value, updated_at) VALUES ('LEGACY-1', 'offer_price', '91', NOW())")
    conn.close()
    real_get = api_units.svc.requests.get
    def no_network(*a, **k):
        raise AssertionError("GET downloaded the sheet")
    api_units.svc.requests.get = no_network
    try:
        g = client.get("/api/tracker/F1", headers=H("admin@openhouse.in")).get_json()
        v = g["values"]
        assert (v["pricing_comments"], v["offer_price"], v["assigned_by"], v["is_high_priority"]) == ("from the Tracker", "99", "Lead L", True), g
        assert g["pricing_comments_at"].startswith("2026-12-22T10:00"), g
        g = client.get("/api/tracker/LEGACY-1", headers=H("admin@openhouse.in")).get_json()
        assert (g["values"]["offer_price"], g["values"]["assigned_by"]) == ("91", "Asha K"), g
    finally:
        api_units.svc.requests.get = real_get


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
