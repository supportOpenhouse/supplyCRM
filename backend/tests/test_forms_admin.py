"""The Supply Tracker's property editor (Supply Forms' admin panel): who gets in, which columns leave and which a save writes, the cancel rules (a wrong cancel ends a real deal in
Transaction Management for good), replicate, add society."""
from . import throwaway

throwaway.use()
throwaway.no_http()

from psycopg2.extras import Json

from backend import config
from backend.app import app
from backend.forms import admin, history, kycstore
from backend.services import logs

from .throwaway import bearer, one, reset, rows, seed

web = app.test_client()
ADMIN, ASHA, MINA = (bearer(f"{n}@openhouse.in") for n in ("admin", "asha", "mina"))
SECRET = "SECRET-123"


def base(**cols):
    reset()
    config.FORMS_OPEN = True
    for email, name, more in (("admin", "Ad Min", {"is_admin": True}), ("asha", "Asha", {"allowed_forms": ["visit"]}),
                              ("mina", "Mina", {"supplycrm_access": Json({"tracker": "full"}), "is_manager": True, "managed_team": Json(["Asha"])})):
        seed("props", "users", email=f"{email}@openhouse.in", name=name, is_active=True, **more)
    seed("props", "master_societies", society_name="Ajnara", city="Noida", locality="Sector 74", micro_market="Central", category=2)
    flat("OHND1001", **{"assigned_by": "Asha", "field_exec": "Ravi", "schedule_date": "2027-01-10", "schedule_time": "11:00", "area_sqft": 1000.5, "demand_price": 90,
                        "extra_area": Json(["Lawn"]), "token_remarks": "keep", "loan_account_number": SECRET, "cheque_ifsc": SECRET, "owner_pan_url": SECRET,
                        "ama_prop_docs": Json({"Loan letter": {"url": SECRET}, "deed": {"status": "Yes"}}), "visit_date_history": Json({"scheduled_date": "2027-01-10", "reschedules": []}), **cols})


def flat(uid, **cols):
    return seed("props", "properties", uid=uid, city="Greater Noida", society_name=" ajnara ", **cols)


def row(uid="OHND1001"):
    r = one("props", "SELECT * FROM properties WHERE uid = %s", (uid,))
    return {k: v for k, v in r.items() if k != "stage"}


def save(who=ADMIN, uid="OHND1001", **body):
    r = web.post(f"/api/forms/admin/property/{uid}", json=body, headers=who)
    return r.status_code, r.get_json()


def log():
    return [(r["action"], r["category"], r["details"]) for r in rows("props", "SELECT action, category, details FROM activity_logs ORDER BY id")]


def refused(status, text, who=ADMIN, **body):
    """Refused with this text, and nothing at all was written."""
    before, logged = row(), log()
    code, answer = save(who, **body)
    assert code == status and text in answer["error"], (code, answer)
    assert row() == before and log() == logged
    return answer


def test_who():
    base()
    get = lambda path, who: web.get("/api/forms" + path, headers=who)
    for path in ("/admin/property/OHND1001", "/admin/society-options"):
        assert [get(path, w).status_code for w in (ADMIN, MINA, ASHA)] == [200, 403, 403], path
    refused(403, "", who=MINA, floor="3")
    config.FORMS_OPEN = False
    refused(403, "", floor="3")
    assert get("/admin/property/OHND1001", ADMIN).status_code == 200 
    config.FORMS_OPEN = True


def test_edit_button():
    """api/units._edit: admins every flat with a Forms record, else the POC, the field exec and their manager while the visit is to come."""
    from backend.api.units import _edit
    from backend.services import people
    base()
    seed("props", "users", email="ravi@openhouse.in", name="Ravi", is_active=True)
    seed("props", "users", email="zed@openhouse.in", name="Zed", is_active=True)
    rec = lambda **kw: {"kind": "F", "ref": "OHND1001", "legacy": False, "stage": "Visit scheduled", "owner": "Asha", "field_exec": "Ravi ", **kw}
    of = lambda who, r: _edit(people.who(f"{who}@openhouse.in"), {"records": [r], "linked": {"visit": r["ref"]} if r["kind"] == "F" else None})
    assert [of(w, rec()) for w in ("admin", "asha", "ravi", "mina", "zed")] == ["all", "visit", "visit", "visit", None]
    assert [of(w, rec(stage="Visit done")) for w in ("admin", "asha", "ravi")] == ["all", None, None]
    assert of("admin", rec(legacy=True)) is None and of("admin", rec(kind="D")) is None


def test_no_secret_leaves():
    base()
    for cols in (admin.SHOWN, admin.EDIT):
        assert not [c for c in cols if logs.SENSITIVE.search(c) or c in kycstore.COLS]
        assert len(set(cols)) == len(cols)
    answers = [web.get("/api/forms" + p, headers=ADMIN) for p in ("/admin/property/OHND1001",)]
    answers.append(web.post("/api/forms/admin/property/OHND1001", json={"floor": "4"}, headers=ADMIN))
    for r in answers:
        assert r.status_code == 200 and SECRET not in r.get_data(as_text=True)
    p = answers[0].get_json()
    assert (p["schedule_date"], p["area_sqft"]) == ("2027-01-10", 1000.5)
    for k in ("loan_account_number", "owner_pan_url", "cheque_ifsc", "has_loan", "created_at", "replicated", "signed_ama_url", "status_override", "x; DROP"):
        refused(400, "Can't be changed here", **{k: "v", "floor": "9"})


def test_only_changes_are_written():
    base()
    before = row()
    code, answer = save(floor="7", area_sqft="1000.50", demand_price="90", schedule_date="2027-01-10", extra_area='["Lawn"]', is_dead=False, is_token_refunded="false", token_remarks="keep",
                        assigned_by="Mina", co_owner="")
    assert code == 200 and answer["property"]["floor"] == "7"
    after = row()
    assert {k for k in after if after[k] != before[k]} == {"floor", "assigned_by", "updated_at"}
    assert log() == [("assigned_by_changed", "assignment", {"old": "Asha", "new": "Mina", "source": "admin_edit"}),
                     ("admin_edit", "admin", {"changes": {"floor": {"old": None, "new": "7"}, "assigned_by": {"old": "Asha", "new": "Mina"}}})]
    save(floor="7", cancel_reason="not a cancel")        # nothing differs: nothing written, not even updated_at
    assert row() == after and len(log()) == 2
    save(token_remarks="", key_handover_date="2027-02-01", seller_brokerage_gst_inclusive="false")
    r = row()
    assert (r["token_remarks"], str(r["key_handover_date"]), r["seller_brokerage_gst_inclusive"], r["cancel_reason"]) == (None, "2027-02-01", False, None)
    refused(400, "No valid fields to update")
    refused(400, "invalid input syntax", floor="8", bathrooms="two")
    refused(400, "must be text", floor=["8"])


def test_cancel():
    base()
    refused(400, "Cancel reason is required", is_dead=True)
    refused(400, "Cancel reason is required", is_token_refunded="true", cancel_reason="  ")
    for odd in ("yes", 1.5, "TRUE", "0", "no"):
        refused(400, "either true or false", is_dead=odd, cancel_reason="x")
    before = row()
    assert save(is_dead=True, cancel_reason=" sold ")[0] == 200
    r = row()
    assert {k for k in r if r[k] != before[k]} == {"is_dead", "cancel_reason", "visit_date_history", "updated_at"}
    assert (r["is_dead"], r["is_token_refunded"], r["cancel_reason"]) == (True, False, "Cancelled : sold")
    assert r["visit_date_history"].pop("cancelled_on") and r["visit_date_history"] == {"scheduled_date": "2027-01-10", "reschedules": []}
    assert log() == [("visit_cancelled", "status", {"old": False, "new": True, "cancel_reason": "Cancelled : sold"}),
                     ("admin_edit", "admin", {"changes": {"is_dead": {"old": False, "new": True}, "cancel_reason": {"old": None, "new": "Cancelled : sold"}}})]
    for v in (False, "false", "", None):          # never un-cancelled, also together with another edit
        assert refused(409, history.UNCANCEL_LOCK_MSG, is_dead=v, floor="5")["uncancel_locked"] is True
    save(is_dead=True, floor="5", cancel_reason="again")    # already cancelled: the reason stays, the edit is saved
    assert (row()["cancel_reason"], row()["floor"], len(log())) == ("Cancelled : sold", "5", 3)

    base()
    assert save(is_token_refunded="true", cancel_reason="backed out")[0] == 200
    r = row()
    assert (r["is_dead"], r["is_token_refunded"], r["cancel_reason"], "cancelled_on" in r["visit_date_history"]) == (False, True, "Cancelled Post Token : backed out", False)
    assert log()[0] == ("cancelled_post_token", "status", {"old": False, "new": True, "cancel_reason": "Cancelled Post Token : backed out"}) and len(log()) == 2
    refused(409, history.UNCANCEL_LOCK_MSG, is_token_refunded=False)


def test_tmd_deal():
    base()
    get = lambda who=ADMIN, uid="OHND1001": web.get(f"/api/forms/admin/property/{uid}/deal", headers=who)
    assert get(MINA).status_code == 403 and get(uid="NOPE").status_code == 404
    from backend.forms import admin
    real, asked = admin.db.get_tmd_conn, []
    class Fake:
        def __init__(self, row): self.row = row
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def cursor(self): return self
        def close(self): pass
        def execute(self, q, params): asked.append((q.split()[0], params))
        def fetchone(self): return self.row
    try:
        admin.db.get_tmd_conn = lambda: Fake(None)
        assert get().get_json() == {}
        admin.db.get_tmd_conn = lambda: Fake({"id": 7, "cancelled": False, "pre_token": False, "token_paid": False, "asked": True})
        assert get().get_json()["url"].endswith("/deals/7") and set(asked) == {("SELECT", ("OHND1001",))}
    finally:
        admin.db.get_tmd_conn = real


def test_ama_lock():
    for signed in ({"signed_ama_url": "x"}, {"ama_date": "2026-12-01"}, {"final_submitted_at": "2026-12-01"}, {"listing_submitted_at": "2026-12-01"}):
        base(**signed)
        for box in admin.CANCELS:
            assert refused(409, history.AMA_LOCK_MSG, cancel_reason="x", ama_date="", **{box: True})["ama_locked"] is True
        assert save(floor="2", is_dead=False)[0] == 200


def test_slot():
    base()
    flat("OHND1002", field_exec="Kim", schedule_date="2027-01-10", schedule_time="11:15")
    refused(409, "already has a visit", field_exec="kim")
    refused(409, "already has a visit", field_exec="Kim", schedule_time="10:50")
    assert save(field_exec="Kim", is_dead=True, cancel_reason="x")[0] == 200         # a cancelled visit holds no slot
    base()
    flat("OHND1002", field_exec="Ravi", schedule_date="2027-01-10", schedule_time="11:15")
    assert save(floor="3")[0] == 200                                                 # overlapping already: other edits go through
    assert save(schedule_date="2027-01-11", field_exec="Kim")[0] == 200
    assert [a for a, *_ in log()] == ["admin_edit", "assigned_to_changed", "admin_edit"] and str(row()["schedule_date"]) == "2027-01-11"


def test_replicate():
    base(is_dead=True, cancel_reason="Cancelled : sold", visit_submitted_at="2027-01-10", token_submitted_at="2027-01-11", token_request_email_sent=True, gcal_event_id="g",
         core_home_id=5, lead_id="L1", source="Direct", created_at="2026-01-01", token_approval="approved", token_approval_by="Ad")
    flat("OHNC1041")
    go = lambda who=ADMIN, uid="OHND1001", **b: (lambda r: (r.status_code, r.get_json()))(web.post(f"/api/forms/admin/property/{uid}/replicate", json=b, headers=who))
    before = row()
    assert go(source="Meta")[0] == 400 and go(MINA, source="CP")[0] == 403 and go(uid="NOPE", source="CP") == (404, {"error": "UID not found"}) and row() == before
    assert go(source="CP", lead_id=" L9 ") == (200, {"success": True, "uid": "OHNC1042"})
    src, new = row(), row("OHNC1042")
    assert {k for k in src if src[k] != before[k]} == {"replicated", "updated_at"} and src["replicated"] is True
    assert {k for k in new if new[k] != before[k]} == {"uid", "source", "lead_id", "created_at", "updated_at", "replicated_from", "gcal_event_id", "is_dead", "cancel_reason",
                                                      "token_submitted_at", "token_request_email_sent", "core_home_id", "token_approval", "token_approval_by"}
    assert (new["source"], new["lead_id"], new["replicated"], new["replicated_from"], new["is_dead"], new["loan_account_number"]) == ("CP", "L9", False, "OHND1001", False, SECRET)
    assert one("props", "SELECT uid, action, category, details FROM activity_logs") == {"uid": "OHNC1042", "action": "replicate", "category": "admin",
                                                                                      "details": {"source_uid": "OHND1001", "source": "CP", "lead_id": "L9"}}
    assert go(source="CP") == (409, {"error": "Already replicated"})
    assert go(uid="OHNC1041", source="Direct")[1]["uid"] == "OHND1002" and row("OHND1002")["lead_id"] is None
    save(uid="OHND1002", is_dead=True, cancel_reason="x")
    assert go(uid="OHND1002", source="Direct")[1]["uid"] == "OHND1003" and "cancelled_on" not in row("OHND1003")["visit_date_history"]

    base(is_dead=True)          # not visited yet, and its slot went to another visit since
    flat("OHND1002", field_exec="Ravi", schedule_date="2027-01-10", schedule_time="11:15")
    assert go(source="CP")[0] == 409 and row()["replicated"] is False and one("props", "SELECT count(*) AS n FROM properties")["n"] == 2


def test_society():
    base()
    opts = web.get("/api/forms/admin/society-options", headers=ADMIN).get_json()
    assert (opts["cities"], opts["localities"], opts["micro_markets"], opts["rules"]["latMin"]) == (["Noida"], ["Sector 74"], ["Central"], 27.8)
    good = {"city": "Noida ", "locality": "Sector 75", "society_name": "Gulshan", "possession_year": "2018", "latitude": "28.57", "longitude": "77.38"}
    add = lambda who=ADMIN, **b: (lambda r: (r.status_code, r.get_json()))(web.post("/api/forms/admin/society", json={**good, **b}, headers=who))
    for bad, text in (({"city": ""}, "all required"), ({"possession_year": ""}, "Year of Possession"), ({"possession_year": "2999"}, "Year of Possession"),
                      ({"latitude": "77.38", "longitude": "28.57"}, "swapped"), ({"latitude": "12"}, "Latitude must"), ({"longitude": ""}, "Longitude must")):
        code, answer = add(**bad)
        assert code == 400 and text in answer["error"], answer
    assert add(MINA)[0] == 403
    code, answer = add()
    assert code == 200 and answer["micro_market"] == "Sector 75" and one("props", "SELECT latitude::float AS l FROM master_societies WHERE id = %s", (answer["id"],))["l"] == 28.57
    assert add(society_name="GULSHAN") == (409, {"error": '"GULSHAN" already exists in Sector 75, Noida'})
    assert [(a, c, d["society_name"]) for a, c, d in log()] == [("society_added", "master_data", "Gulshan")]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
