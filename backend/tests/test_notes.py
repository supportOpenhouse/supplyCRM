"""Self-check for the Notes API (api/notes.py) and writes.insert (throwaway DB).
Run: python -m backend.tests.test_notes"""
from psycopg2.extras import Json

from backend import config, writes
from backend.api import auth, units as api_units
from backend.app import create_app
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user
from backend.tests.test_tracker import flat_with
from backend.tests.test_units import rec
from backend.tests.throwaway import one, seed

throwaway.use()
config.MEMBERS_READ_ONLY = ""    # the rules under the view-only switch (that one: test_access)
app = create_app()
client = app.test_client()
CLOUD = "https://res.cloudinary.com/democloud/"


def H(email):
    return {"Authorization": "Bearer " + auth._issue_jwt({"email": email, "name": "x"})}


def setup():
    throwaway.use(); throwaway.reset()
    config.CLOUDINARY_CLOUD_NAME = "democloud"
    seed_forms_user("asha@openhouse.in", name="Asha K")
    seed_forms_user("lead@openhouse.in", name="Lead L")
    seed_forms_user("other@openhouse.in", name="Other O")
    seed("props", "dashboard_users", email="asha@openhouse.in", name="Asha K", role="commenter")
    seed("props", "dashboard_users", email="lead@openhouse.in", name="Lead L", role="manager")
    seed("props", "dashboard_users", email="other@openhouse.in", name="Other O", role="commenter")
    seed("props", "dashboard_users", email="view@openhouse.in", name="View V", role="viewer")
    seed_direct_user("admin@openhouse.in", role="admin")
    seed("props", "properties", uid="F1", assigned_by="Asha K", city="Gurgaon")
    seed("props", "properties", uid="F2", assigned_by="Someone Else", city="Gurgaon")
    seed("props", "properties", uid="LEGACY-1", assigned_by="Asha K", city="Gurgaon")
    mk = lambda uid, ref, owner, legacy=False, tower="A": flat_with(rec("F", uid, "Negotiation", tower=tower, owner=owner, field_exec=None, legacy=legacy))
    flats = [mk("F1", "F1", "Asha K"), mk("F2", "F2", "Someone Else", tower="B"), mk("LEGACY-1", "L", "Asha K", True, tower="C")]
    by_ref = {r["ref"].upper(): f for f in flats for r in f["records"]}
    api_units._data = lambda: {"by_ref": by_ref}


def add(email, ref="F1", **body):
    return client.post(f"/api/notes/{ref}", json=body, headers=H(email))


def poc_at(uid):
    return one("props", "SELECT poc_comments_at FROM properties WHERE uid = %s", (uid,))["poc_comments_at"]


def test_commenter_adds_note_clears_followup_and_logs():
    setup()
    r = add("asha@openhouse.in", note="  called seller  ")
    assert r.status_code == 200, r.get_json()
    n = r.get_json()
    assert n["note"] == "called seller" and n["author_email"] == "asha@openhouse.in" and n["author_name"] == "Asha K" and n["source"] == "dashboard"
    assert poc_at("F1") is not None
    log = one("props", "SELECT action, category, actor_name, dashboard, details FROM activity_logs WHERE uid = 'F1'")
    assert (log["action"], log["category"], log["actor_name"], log["dashboard"]) == ("note_added", "comment", "Asha K", "Supply CRM")
    d = log["details"]
    assert sorted(d) == sorted(["field", "old", "new", "note_id", "source", "timestamp_ist"]), d
    assert d["note_id"] == n["id"] and d["new"] == "called seller" and d["old"] == "" and d["source"] == "supply_crm" and "attachment" not in d
    assert one("props", "SELECT note_date = (now() AT TIME ZONE 'Asia/Kolkata')::date AS ok FROM property_notes")["ok"]
    got = client.get("/api/notes/F1", headers=H("asha@openhouse.in")).get_json()
    assert got["can_post"] is True and [x["note"] for x in got["notes"]] == ["called seller"]
    assert client.get("/api/notes/F1", headers=H("view@openhouse.in")).status_code == 403   # outside scope


def add_flat(uid, owner, field_exec=None, tower="D"):
    seed("props", "properties", uid=uid, assigned_by=owner, city="Gurgaon")
    api_units._data()["by_ref"][uid] = flat_with(rec("F", uid, "Negotiation", tower=tower, owner=owner, field_exec=field_exec, legacy=False))


def test_scope_and_poc_touch_rule():
    setup()
    assert add("asha@openhouse.in", ref="F2", note="x").status_code == 403              # commenter, flat is someone else's
    assert add("admin@openhouse.in", ref="F1", note="by admin").status_code == 200      # admin's name != 'Asha K'
    assert poc_at("F1") is None
    add_flat("F3", "Lead L")
    assert add("lead@openhouse.in", ref="F3", note="mine").status_code == 200           # manager whose name == assigned_by (exact, trimmed)
    assert poc_at("F3") is not None
    assert add("lead@openhouse.in", ref="F1", note="not mine").status_code == 403       # manager, outside scope
    assert client.get("/api/notes/F2", headers=H("asha@openhouse.in")).status_code == 403


def test_manager_name_differs_no_touch():
    setup()
    seed_forms_user("mgr@openhouse.in", name="Mgr M", managed_team=Json(["Ravi"]))
    seed("props", "dashboard_users", email="mgr@openhouse.in", name="Mgr M", role="manager")
    add_flat("F4", "Ravi")                                                               # Ravi is in the manager's team
    r = add("mgr@openhouse.in", ref="F4", note="manager note")
    assert r.status_code == 200, r.get_json()
    assert poc_at("F4") is None                                                          # name != assigned_by: no poc_comments_at


def test_get_for_readers_and_flats_without_forms():
    setup()
    d = seed_direct_user("rm@openhouse.in", role="rm")
    add("asha@openhouse.in", note="hello")
    by_ref = api_units._data()["by_ref"]
    by_ref["F1"]["records"].append({"kind": "D", "ref": "D1", "city": "Gurgaon", "assigned_rm_ids": [d["id"]]})
    got = client.get("/api/notes/F1", headers=H("rm@openhouse.in"))                      # sees the flat through Direct: reads, cannot post
    assert got.status_code == 200 and got.get_json()["can_post"] is False and [n["note"] for n in got.get_json()["notes"]] == ["hello"]
    bare = flat_with(rec("D", "OH9", "New", tower="Z", owner="Asha K"))
    by_ref["OH9"] = bare
    got = client.get("/api/notes/OH9", headers=H("admin@openhouse.in")).get_json()
    assert got == {"notes": [], "can_post": False}
    assert client.get("/api/notes/NOPE", headers=H("admin@openhouse.in")).status_code == 404
    assert client.get("/api/notes/F1", headers=H("asha@openhouse.in")).get_json()["can_post"] is True
    assert client.get("/api/notes/F1", headers=H("view@openhouse.in")).status_code == 403


def test_nan_size_and_edit_uses_notes_own_uid():
    setup()
    r = add("asha@openhouse.in", note="n", attachment={"url": CLOUD + "a.png", "name": "a", "size": "nan"})
    assert r.status_code == 200 and r.get_json()["attachment"]["size"] == 0
    assert add("asha@openhouse.in", note="n", attachment={"url": CLOUD + "a.png", "size": "inf"}).get_json()["attachment"]["size"] == 0
    one("props", "UPDATE property_notes SET uid = 'F1' WHERE id = %s RETURNING 1", (r.get_json()["id"],))
    nid = r.get_json()["id"]
    seed("props", "properties", uid="F0", assigned_by="Asha K", city="Gurgaon")
    api_units._data()["by_ref"]["F0"] = flat_with(rec("F", "F0", "Lost", tower="A", owner="Asha K", field_exec=None, legacy=False, days=40))
    api_units._data()["by_ref"]["F0"]["records"][0]["ref"] = "F0"
    one("props", "UPDATE property_notes SET uid = 'F0' WHERE id = %s RETURNING 1", (nid,))
    api_units._data()["by_ref"]["F1"]["records"].append(api_units._data()["by_ref"]["F0"]["records"][0])
    assert client.patch(f"/api/notes/{nid}", json={"note": "edited"}, headers=H("asha@openhouse.in")).status_code == 200
    assert one("props", "SELECT uid FROM activity_logs WHERE action = 'note_edited'")["uid"] == "F0"


def test_legacy_note_by_commenter_writes_legacy_edits():
    setup()
    assert add("asha@openhouse.in", ref="LEGACY-1", note="legacy note").status_code == 200
    row = one("props", "SELECT value, updated_at FROM legacy_edits WHERE uid = 'LEGACY-1' AND field = 'poc_comments'")
    assert row and row["value"] == "" and row["updated_at"] is not None
    assert one("props", "SELECT poc_comments_at FROM properties WHERE uid = 'LEGACY-1'")["poc_comments_at"] is None   # LEGACY never touches properties
    assert add("admin@openhouse.in", ref="LEGACY-1", note="admin legacy").status_code == 200
    assert one("props", "SELECT count(*) AS n FROM legacy_edits")["n"] == 1             # a non-commenter never moves it


def test_edit_own_only_no_touch():
    setup()
    nid = add("asha@openhouse.in", note="first").get_json()["id"]
    one("props", "UPDATE properties SET poc_comments_at = NULL WHERE uid = 'F1' RETURNING 1")
    r = client.patch(f"/api/notes/{nid}", json={"note": "changed"}, headers=H("other@openhouse.in"))
    assert r.status_code == 403 and r.get_json()["error"] == "You can only edit your own notes"
    assert client.patch(f"/api/notes/{nid}", json={"note": " "}, headers=H("asha@openhouse.in")).status_code == 400
    assert client.patch("/api/notes/99999", json={"note": "x"}, headers=H("asha@openhouse.in")).status_code == 404
    r = client.patch(f"/api/notes/{nid}", json={"note": "changed"}, headers=H("asha@openhouse.in"))
    assert r.status_code == 200 and r.get_json()["note"] == "changed"
    assert poc_at("F1") is None                                                          # an edit never touches it
    row = one("props", "SELECT note, updated_at FROM property_notes WHERE id = %s", (nid,))
    assert row["note"] == "changed" and row["updated_at"] is not None
    log = one("props", "SELECT details FROM activity_logs WHERE action = 'note_edited'")["details"]
    assert log["old"] == "first" and log["new"] == "changed" and log["note_id"] == nid and log["field"] == "notes"
    logs_before = one("props", "SELECT count(*) AS n FROM activity_logs")["n"]
    client.patch(f"/api/notes/{nid}", json={"note": "changed"}, headers=H("asha@openhouse.in"))   # same text: nothing written
    assert one("props", "SELECT count(*) AS n FROM activity_logs")["n"] == logs_before


def test_attachment_checked():
    setup()
    bad = add("asha@openhouse.in", note="n", attachment={"url": "https://evil.example/x.png", "name": "x"})
    assert bad.status_code == 400 and bad.get_json()["error"] == "Invalid attachment"
    assert add("asha@openhouse.in", note="n", attachment={"url": "https://res.cloudinary.com/othercloud/a.png"}).status_code == 400
    assert one("props", "SELECT count(*) AS n FROM property_notes")["n"] == 0
    ok = add("asha@openhouse.in", note="", attachment={"url": CLOUD + "image/upload/a.png", "name": "a" * 300, "size": "12", "image": True})
    assert ok.status_code == 200, ok.get_json()
    a = ok.get_json()["attachment"]
    assert a == {"url": CLOUD + "image/upload/a.png", "name": "a" * 200, "size": 12, "image": True} and ok.get_json()["note"] == "a" * 200
    assert one("props", "SELECT details FROM activity_logs WHERE action = 'note_added'")["details"]["attachment"] == a["url"]
    config.CLOUDINARY_CLOUD_NAME = ""
    assert add("asha@openhouse.in", note="n", attachment={"url": CLOUD + "a.png"}).status_code == 400
    r = client.post("/api/notes/upload-ticket", headers=H("asha@openhouse.in"))
    assert r.status_code == 500 and r.get_json()["error"] == "File uploads are not configured"
    config.CLOUDINARY_CLOUD_NAME, config.CLOUDINARY_UPLOAD_PRESET = "democloud", "preset1"
    t = client.post("/api/notes/upload-ticket", headers=H("asha@openhouse.in")).get_json()
    assert t == {"url": "https://api.cloudinary.com/v1_1/democloud/auto/upload", "fields": {"upload_preset": "preset1", "folder": "supply-notes"}}
    assert client.post("/api/notes/upload-ticket", headers=H("view@openhouse.in")).status_code == 403
    config.CLOUDINARY_UPLOAD_PRESET = ""


def test_viewer_cannot_post_and_change_recorded():
    setup()
    r = add("view@openhouse.in", note="x")
    assert r.status_code == 403 and r.get_json()["error"] == "Your role cannot add notes"
    before = one("direct", "SELECT count(*) AS n FROM supplycrm_changes")["n"]
    add("asha@openhouse.in", note="x")
    assert one("direct", "SELECT count(*) AS n FROM supplycrm_changes")["n"] == before + 1


def test_insert_rolls_back_with_failing_log():
    setup()
    def bad(cur, saved):
        raise RuntimeError("log failed")
    try:
        writes.insert("props", "property_notes", {"uid": "F1", "note": "n", "author_name": "A"}, returning=("id",), logs=[bad], change=("F", "F1"))
    except RuntimeError:
        pass
    else:
        raise AssertionError("log error swallowed")
    assert one("props", "SELECT count(*) AS n FROM property_notes")["n"] == 0
    before = one("direct", "SELECT count(*) AS n FROM supplycrm_changes")["n"]
    assert before == 0
    got = writes.insert("props", "property_notes", {"uid": "F1", "note": "n", "author_name": "A"}, returning=("id", "note"),
                        logs=[lambda cur, saved: cur.execute("UPDATE properties SET city = %s WHERE uid = 'F1'", (str(saved["id"]),))], change=("F", "F1"))
    assert got["note"] == "n" and one("props", "SELECT city FROM properties WHERE uid = 'F1'")["city"] == str(got["id"])
    assert one("direct", "SELECT count(*) AS n FROM supplycrm_changes")["n"] == 1
    for bad_args in (dict(row={}, returning=("id",)), dict(row={"uid": "x"}, returning=())):
        try:
            writes.insert("props", "property_notes", bad_args["row"], returning=bad_args["returning"], logs=[])
        except ValueError:
            continue
        raise AssertionError("empty input accepted")


if __name__ == "__main__":
    test_commenter_adds_note_clears_followup_and_logs()
    test_scope_and_poc_touch_rule()
    test_manager_name_differs_no_touch()
    test_get_for_readers_and_flats_without_forms()
    test_nan_size_and_edit_uses_notes_own_uid()
    test_legacy_note_by_commenter_writes_legacy_edits()
    test_edit_own_only_no_touch()
    test_attachment_checked()
    test_viewer_cannot_post_and_change_recorded()
    test_insert_rolls_back_with_failing_log()
    print("ok")
