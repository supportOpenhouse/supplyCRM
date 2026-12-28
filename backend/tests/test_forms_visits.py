"""Forms 1 and 2, the buttons on a visit, the external visit API, and their WhatsApps / Calendar events."""
from . import throwaway

throwaway.use()
throwaway.no_http()

import json
import os
from datetime import date, timedelta
from types import SimpleNamespace

import requests

from backend import config
from backend.app import app
from backend.forms import calendar, google, history, slots, store, whatsapp

from .throwaway import bearer, one, reset, rows, seed

web = app.test_client()
store.later = lambda fn, *a, **k: fn(*a, **k)       # after-save steps at once, their errors shown
DAY, NEXT = (date.fromisoformat(history.today()) + timedelta(days=n) for n in (3, 4))
KEY = {"X-Internal-Key": "k3y"}


def base():
    reset()
    config.FORMS_OPEN, config.FORMS_EXTERNAL_KEY = True, "k3y"
    config.INTERAKT_API_KEY = ""
    for name in ("SEND_WHATSAPP", "SEND_CALENDAR", "TEST_WHATSAPP_TO", "TEST_CALENDAR_TO"):
        os.environ.pop(name, None)
    for name, cols in {"Asha": {"allowed_forms": ["schedule", "visit"], "phone": "9000000001"}, "Ravi": {"allowed_forms": ["token-request"], "phone": "9000000002"},
                       "Zed": {"allowed_forms": ["*"]}, "Boss": {"is_top_manager": True, "phone": "9000000003"},
                       "Mina": {"is_manager": True, "managed_team": throwaway.Json(["Ravi"]), "phone": "9000000004"}}.items():
        seed("props", "users", email=f"{name.lower()}@openhouse.in", name=name, is_active=True, **cols)
    seed("props", "master_societies", society_name="Shut", city="Noida", locality="S1", active=False)


def flat(uid="OHND1001", **cols):
    return seed("props", "properties", **{"uid": uid, "city": "Noida", "assigned_by": "Asha", "field_exec": "Ravi", "schedule_date": DAY, "schedule_time": "10:00",
                                          "society_name": "Ajnara", "schedule_submitted_at": "2026-12-01", **cols})


def post(path, body=None, who="asha"):
    r = web.post(f"/api/forms/{path}", json=body or {}, headers=bearer(f"{who}@openhouse.in"))
    return r.status_code, r.get_json()


def ext(path, body, headers=KEY):
    r = web.post(f"/api/external/{path}", json=body, headers=headers)
    return r.status_code, r.get_json()


def logs(uid):
    return [(r["action"], r["category"], r["actor_name"], r["details"]) for r in rows("props", "SELECT * FROM activity_logs WHERE uid = %s ORDER BY id", (uid,))]


FORM1 = {"uid": "OHND1001", "city": "Noida", "source": "Direct", "society_name": "Ajnara", "locality": "S74", "configuration": "3 BHK", "first_name": "Om", "last_name": "Rao", "contact_no": "9811111111",
         "area_sqft": "1250.5", "demand_price": "95", "assigned_by": "Asha", "field_exec": "Ravi", "schedule_date": str(DAY), "schedule_time": "10:00", "lead_id": ""}


def test_two_at_once():
    """Six bookings in the same moment get six UIDs."""
    base()
    from concurrent.futures import ThreadPoolExecutor
    config.FORMS_EXTERNAL_KEY = "k3y"
    bodies = [{**FORM1, "lead_id": str(h), "schedule_time": f"{h:02}:00"} for h in range(9, 15)]
    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(lambda b: app.test_client().post("/api/external/schedule", json=b, headers={"X-Internal-Key": "k3y"}).get_json(), bodies))
    assert sorted(g["uid"] for g in got) == [f"OHND100{n}" for n in range(1, 7)], got


FORM2 = {"uid": "OHND1001", "source": "Direct", "owner_broker_name": "Om Rao", "first_name": "Om", "contact_no": "9811111111", "city": "Noida", "locality": "S74", "society_name": "Ajnara",
         "unit_no": "12", "tower_no": "B", "floor": "3", "configuration": "3 BHK", "area_sqft": "1250", "demand_price": "95", "bathrooms": "2", "balconies": "0", "parking": "No Parking",
         "extra_area": '["Lawn"]', "furnishing_details": "[]", "balcony_details": "[]", "additional_images": "[]", "total_lifts": "2", "total_floors_tower": "20", "total_flats_floor": "4"}


def test_visit():
    base()
    flat(owner_email="secret@x.in")
    get = lambda who: web.get("/api/forms/visit/prefill/OHND1001", headers=bearer(f"{who}@openhouse.in"))
    assert get("asha").get_json()["schedule_date"] == str(DAY) and "owner_email" not in get("asha").get_json() and get("zed").status_code == 404
    assert web.get("/api/forms/visit/uids", headers=bearer("zed@openhouse.in")).get_json() == []
    assert post("visit/submit", FORM2, "zed") == (404, {"error": "UID not found"})
    assert post("visit/submit", {**FORM2, "bathrooms": ""})[0] == 500 and not one("props", "SELECT visit_submitted_at v FROM properties")["v"]
    assert post("visit/submit", FORM2) == (200, {"success": True, "uid": "OHND1001"})
    p = one("props", "SELECT * FROM properties")
    assert (p["extra_area"], p["bathrooms"], p["area_sqft"], p["last_name"], p["parking"]) == (["Lawn"], 2, 1250, None, "No Parking") and p["visit_submitted_at"]
    assert post("visit/submit", {**FORM2, "floor": "4"})[0] == 200
    first, again = logs("OHND1001")
    assert first == ("visit_submitted", "form", "Asha", {"form_number": 2, "is_draft": False})
    assert again == ("visit_resubmitted", "form", "Asha", {"form_number": 2, "is_draft": False, "resubmitted": True, "changed_fields": ["floor"],
                                                           "changes": {"floor": {"old": "3", "new": "4"}}})
    assert post("visit/dead/OHND1001", {"reason": "x"})[1]["error"].startswith("Visit already completed, cannot cancel.")
    assert post("visit/update/OHND1001", {"field_exec": "Zed"}) == (400, {"error": "Visit already completed"})


def test_move_and_cancel():
    base()
    flat()
    flat("OHND1002", field_exec="Zed", schedule_time="10:15")
    assert post("visit/reassign/OHND1001", {"field_exec": "zed"}, "ravi")[0] == 409       # Zed is busy then; names compare without case
    assert post("visit/update/OHND1001", {}, "ravi") == (400, {"error": "Nothing to update"})
    assert post("visit/update/OHND1002", {"schedule_time": "11:00"}, "ravi") == (404, {"error": "UID not found"})
    code, body = post("visit/update/OHND1001", {"field_exec": "Zed", "schedule_date": str(NEXT)}, "ravi")
    assert (code, body) == (200, {"success": True, "uid": "OHND1001", "field_exec": "Zed", "schedule_date": str(NEXT)})
    p = one("props", "SELECT * FROM properties WHERE uid = 'OHND1001'")
    assert (p["field_exec"], p["schedule_date"], p["schedule_time"]) == ("Zed", NEXT, "10:00")
    h = p["visit_date_history"]
    assert h["scheduled_date"] == str(DAY) and [(r["old_date"], r["new_date"]) for r in h["reschedules"]] == [(str(DAY), str(NEXT))] and h["reschedules"][0]["on"].endswith("Z")
    assert [(a, c, d) for a, c, _, d in logs("OHND1001")] == [
        ("visit_reassigned", "schedule", {"old_exec": "Ravi", "new_exec": "Zed"}),
        ("visit_rescheduled", "schedule", {"old_date": str(DAY), "new_date": str(NEXT), "old_time": "10:00", "new_time": "10:00"})]
    assert post("visit/reschedule/OHND1001", {"schedule_date": str(NEXT), "schedule_time": "12:00"})[0] == 200
    assert len(one("props", "SELECT visit_date_history h FROM properties WHERE uid = 'OHND1001'")["h"]["reschedules"]) == 1    # same day: only the time moved
    assert post("visit/dead/OHND1001", {"reason": " "}) == (400, {"error": "Cancel reason is required"})
    assert post("visit/dead/OHND1001", {"reason": "sold"}) == (200, {"success": True, "uid": "OHND1001"})
    p = one("props", "SELECT * FROM properties WHERE uid = 'OHND1001'")
    assert p["is_dead"] and p["cancel_reason"] == "Cancelled : sold" and p["visit_date_history"]["cancelled_on"]
    assert logs("OHND1001")[-1] == ("visit_cancelled", "status", "Asha", {"old": False, "new": True, "cancel_reason": "Cancelled : sold"})
    assert post("visit/dead/OHND1001", {"reason": "again"})[1]["already_cancelled"] is True
    assert post("visit/uncancel/OHND1001")[1] == {"error": history.UNCANCEL_LOCK_MSG, "uncancel_locked": True}
    flat("OHND1003", ama_date=DAY, schedule_time="15:00")
    assert post("visit/dead/OHND1003", {"reason": "x"}) == (409, {"error": history.AMA_LOCK_MSG, "ama_locked": True})


def test_external():
    base()
    body = {**FORM1, "lead_id": 77, "source": "CP Listing", "contact_no": "98111-11111", "actor_email": "a@b.in"}
    config.FORMS_OPEN = False
    assert ext("schedule", body)[0] == 503
    config.FORMS_OPEN, config.FORMS_EXTERNAL_KEY = True, ""
    assert ext("schedule", body, {"X-Internal-Key": ""})[0] == 500
    config.FORMS_EXTERNAL_KEY = "k3y"
    assert ext("schedule", body, {})[0] == ext("schedule", body, {"X-Internal-Key": "né"})[0] == 401
    assert ext("schedule", {**body, "city": ""}) == (400, {"error": "Missing required fields", "missing": ["city"]})
    assert ext("schedule", {**body, "city": "Delhi"})[1]["error"] == "Unsupported city: Delhi. Allowed: Gurgaon, Noida, Ghaziabad"
    assert ext("schedule", {**body, "field_exec": "Nobody"})[1]["error"] == "field_exec 'Nobody' is not an active user in Forms app"
    assert ext("schedule", {**body, "schedule_time": "9"})[1]["error"] == "schedule_time must be in HH:MM format"
    assert ext("schedule", body) == (200, {"success": True, "uid": "OHNC1001", "already_existed": False, "revived": False, "previous_cancelled_uid": None})
    p = one("props", "SELECT * FROM properties")
    assert (p["source"], p["contact_no"], p["lead_id"]) == ("CP", "9811111111", "77")
    assert logs("OHNC1001") == [("schedule_submitted_via_external", "form", "CP Listings App", {"source_app": "CP Listings", "lead_id": "77", "form": "schedule",
                                                                                                "form_number": 1, "previous_cancelled_uid": None})]
    assert ext("schedule", body) == (200, {"success": True, "uid": "OHNC1001", "already_existed": True})
    code, clash = ext("schedule", {**body, "lead_id": 78})
    assert code == 409 and clash["error"] == "Slot conflict" and clash["message"].startswith("Ravi already has") and clash["suggested_times"] and clash["conflict"]
    # move, with a new exec
    move = {"lead_id": "77", "schedule_date": str(NEXT), "schedule_time": "11:00"}
    assert ext("reschedule", {**move, "lead_id": "no"}) == (404, {"error": "no visit found for lead_id no"})
    assert ext("reschedule", {**move, "field_exec": "Zed", "source_app": "CP"}) == (200, {"success": True, "uid": "OHNC1001", "schedule_date": str(NEXT), "schedule_time": "11:00", "field_exec": "Zed"})
    assert [(a, c) for a, c, *_ in logs("OHNC1001")[1:]] == [("visit_rescheduled_via_external", "schedule"), ("visit_reassigned_via_external", "assignment")]
    assert logs("OHNC1001")[-1][3] == {"old": "Ravi", "new": "Zed", "source": "CP"}
    # cancel, twice, then the lead is booked again under a new UID
    assert ext("cancel", {"lead_id": "77", "reason": "gone"}) == (200, {"success": True, "uid": "OHNC1001", "already_cancelled": False})
    assert [(a, d) for a, _, _, d in logs("OHNC1001")[-2:]] == [("visit_cancelled_via_external", {"old": False, "new": True, "cancel_reason": "Cancelled : gone"}),
                                                                ("visit_cancel_reason", {"cancelled_from": "External", "reason": "gone"})]
    assert ext("cancel", {"lead_id": "77"})[1]["already_cancelled"] is True and ext("reschedule", move)[0] == 400
    assert ext("schedule", body)[1] == {"success": True, "uid": "OHNC1002", "already_existed": False, "revived": False, "previous_cancelled_uid": "OHNC1001"}


def test_whatsapp():
    base()
    sent = []
    requests.post = lambda url, **k: sent.append((k["json"]["phoneNumber"], k["json"]["template"])) or SimpleNamespace(ok=True, text=json.dumps({"result": True, "id": "m1"}))
    p, asha = flat(tower_no="B"), {"email": "asha@openhouse.in", "name": "Asha"}
    whatsapp.visit_scheduled(p, asha)
    assert not sent and not logs("OHND1001")                                    # switched off: nothing sent, nothing logged
    os.environ["SEND_WHATSAPP"], config.INTERAKT_API_KEY = "1", "key"
    whatsapp.visit_scheduled(p, asha)
    assert [n for n, _ in sent] == ["9000000002", "9000000003", "9000000004"]     # Ravi, the top manager, Ravi's manager
    assert sent[0][1] == {"name": "visit_scheduled", "languageCode": "en", "bodyValues": ["OHND1001", whatsapp._date(DAY), "10:00 AM", "Ravi", "Asha", "Ajnara", "B", "-"]}
    (action, category, _, details), = logs("OHND1001")
    assert (action, category, details["template"]) == ("wa_visit_scheduled", "whatsapp", "visit_scheduled") and details["recipients"][0] == {"name": "Ravi", "phone": "9000000002", "ok": True}
    w = one("props", "SELECT w.*, l.action FROM wa_interakt_id w JOIN activity_logs l ON l.id = w.log_id LIMIT 1")
    assert (w["phone"], w["id"], w["result"], w["template"], w["uid"], w["action"]) == ("9000000002", "m1", True, "visit_scheduled", "OHND1001", "wa_visit_scheduled")
    sent.clear()
    deal = {**p, "deal_token_amount": 1234567.0, "deal_model": None, "owner_broker_name": "Om"}
    whatsapp.token_request(deal, asha)
    assert sent[0][1]["name"] == "token_request_o8" and sent[0][1]["bodyValues"][1] == "₹12,34,567" and logs("OHND1001")[-1][0] == "wa_token_request"
    whatsapp.token_request({**deal, "deal_model": "Brokerage"}, asha)
    assert sent[-1][1]["bodyValues"][1] == "₹0 (Brokerage model)"
    assert [whatsapp._rupees(v) for v in (0, 999, 1000, 100000, 12345678.5)] == ["₹0", "₹999", "₹1,000", "₹1,00,000", "₹1,23,45,678.5"]
    sent.clear()
    keys = {**p, "key_handover_date": date(2026, 9, 5), "contact_no": "+91 98111 11111", "co_owner_number": None, "cp_phone": "9000000003"}
    whatsapp.key_handover(keys, "Asha", asha)
    assert [n for n, _ in sent] == ["9000000003", "9000000001", "9560297049", "9811111111"] and sent[0][1]["bodyValues"][-1] == "05 Sept 2026"
    sent.clear()
    whatsapp.key_handover({**keys, "uid": "OHGD1818"}, "Asha", asha)
    assert not sent                                                              # a test flat without TEST_WHATSAPP_TO
    os.environ["TEST_WHATSAPP_TO"] = "9999999999"
    whatsapp.key_handover({**keys, "uid": "OHGD1818"}, "Asha", asha)
    assert [n for n, _ in sent] == ["9999999999"]
    throwaway.no_http()


def test_calendar():
    base()
    calls, ids = [], {n: one("props", "SELECT id FROM users WHERE name = %s", (n,))["id"] for n in ("Asha", "Ravi")}
    requests.request = lambda method, url, **k: calls.append((method, url, k)) or SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"id": "ev1"})

    def token(user_id):
        if user_id != ids["Ravi"]:
            raise google.NotConnected("no")
        return "tok"
    google.access_token = token
    flat(tower_no="B", unit_no="12", owner_broker_name="Om")
    calendar.sync("OHND1001", "create", ids["Asha"])
    assert not calls
    os.environ["SEND_CALENDAR"], config.GOOGLE_OAUTH_CLIENT_ID, config.FORMS_GOOGLE_CLIENT_SECRET = "1", "c", "s"
    calendar.sync("OHND1001", "done")
    assert not calls                    # no event yet: only an update makes one
    calendar.sync("OHND1001", "update", ids["Asha"])
    method, url, k = calls.pop()
    assert (method, url, k["params"], k["headers"]) == ("POST", calendar.URL, {"sendUpdates": "all"}, {"Authorization": "Bearer tok"})
    body = k["json"]
    assert body["summary"] == "🏠 Visit Scheduled — Ajnara B-12 · Om (OHND1001)" and body["attendees"] == [{"email": "asha@openhouse.in"}, {"email": "ravi@openhouse.in"}]
    assert body["start"] == {"dateTime": f"{DAY}T10:00:00", "timeZone": "Asia/Kolkata"} and body["end"]["dateTime"] == f"{DAY}T11:00:00" and "/forms/visit/OHND1001" in body["description"]
    assert one("props", "SELECT gcal_event_id e, gcal_creator_id c FROM properties") == {"e": "ev1", "c": ids["Ravi"]}
    calendar.sync("OHND1001", "done")
    assert calls[0][:2] == ("PATCH", calendar.URL + "/ev1") and calls.pop()[2]["json"]["summary"].startswith("✅ DONE — 🏠")
    calendar.sync("OHND1001", "delete")
    assert calls.pop()[0] == "DELETE" and one("props", "SELECT gcal_event_id e FROM properties")["e"] is None
    flat("OHGD1818", schedule_time=None)
    calendar.sync("OHGD1818", "create", ids["Asha"])
    assert not calls                    # a test flat never lands in the calendar of whoever is named on it
    calendar.sync("OHGD1818", "create", ids["Ravi"])
    body = calls.pop()[2]["json"]
    assert body["attendees"] == [] and body["start"] == {"date": str(DAY)} and body["end"] == {"date": str(NEXT)}
    config.GOOGLE_OAUTH_CLIENT_ID = config.FORMS_GOOGLE_CLIENT_SECRET = ""
    throwaway.no_http()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
