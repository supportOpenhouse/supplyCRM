"""Supply Forms' shared parts: who sees which form, the flat check, saving / logging, private links, and sign-in through Forms' Google client."""
from . import throwaway

throwaway.use()
throwaway.no_http()

import json

from psycopg2.extras import Json
from types import SimpleNamespace

import rsa

from backend import config, writes
from backend.api import auth as auth_api
from backend.app import app
from backend.forms import google, kycstore, store
from backend.services import access, people

from .throwaway import bearer, one, reset, rows, seed

web = app.test_client()


def person(email, name, **cols):
    return seed("props", "users", email=email, name=name, is_active=True, **cols)


def base():
    reset()
    config.FORMS_OPEN = True
    person("admin@openhouse.in", "Ad Min", is_admin=True)
    person("asha@openhouse.in", "Asha", allowed_forms=["visit"])
    person("mina@openhouse.in", "Mina", allowed_forms=["*"], is_manager=True, managed_team=Json(["Asha"]))
    seed("props", "properties", uid="OHND1", city="Noida", assigned_by="Asha ", area_sqft=1000)


def at(email, page):
    return access.level(people.who(email), page)


def test_levels():
    base()
    assert (at("asha@openhouse.in", "forms_visit"), at("asha@openhouse.in", "forms_token_request")) == ("full", None)
    assert (at("mina@openhouse.in", "forms_token_request"), at("admin@openhouse.in", "forms_final")) == ("full", "full")
    # the setting "Supply Forms" on top: saved without it = Full, Read = look only, '' = Hidden
    for i, (given, want) in enumerate((({"cp": "read"}, ("full", None)), ({"forms": "read"}, ("read", None)), ({"forms": ""}, (None, None)))):
        person(f"r{i}@openhouse.in", f"R{i}", allowed_forms=["visit"], supplycrm_access=Json(given))
        assert tuple(at(f"r{i}@openhouse.in", k) for k in ("forms_visit", "forms_token_request")) == want, given
    config.FORMS_OPEN = False
    assert (at("asha@openhouse.in", "forms_visit"), at("mina@openhouse.in", "forms_final"), at("admin@openhouse.in", "forms_visit")) == (None, None, "read")


def test_flat_check_and_save():
    base()
    asha, mina, other = ({"is_admin": False, "names": n, "email": "x@openhouse.in", "name": "X"} for n in (["Asha"], ["Asha", "Mina"], ["Zed"]))
    assert store.read("OHND1", ("city",), asha)["city"] == store.read("OHND1", ("city",), mina)["city"] == store.read("OHND1", ("city",), None)["city"] == "Noida"
    for uid, who in (("OHND1", other), ("NOPE", asha)):
        try:
            store.read(uid, (), who)
            raise AssertionError("not refused")
        except store.Stop as e:
            assert (e.body, e.status) == ({"error": "UID not found"}, 404)

    def write(cur):
        old = store.lock(cur, "OHND1", ("area_sqft", "city"), asha)
        store.save(cur, "OHND1", {"area_sqft": 1100, "visit_submitted_at": writes.NOW})
        store.note_submit(cur, "OHND1", "visit_submitted", 2, asha, old=old, new={**old, "area_sqft": 1100})
    store.run("OHND1", write)
    assert one("props", "SELECT area_sqft::float a, visit_submitted_at IS NOT NULL t FROM properties") == {"a": 1100, "t": True}
    log = one("props", "SELECT action, dashboard, details FROM activity_logs")
    assert (log["action"], log["dashboard"], log["details"]["changed_fields"]) == ("visit_resubmitted", "Forms", ["area_sqft"]), log

    def refuse(cur):
        store.save(cur, "OHND1", {"area_sqft": 1})
        raise store.Stop("no", 409)
    try:
        store.run("OHND1", refuse)
    except store.Stop:
        pass
    assert one("props", "SELECT area_sqft::float a FROM properties")["a"] == 1100
    assert store.diff({"a": 5, "b": None, "c": "x", "x_submitted_at": 1}, {"a": "5.0", "b": None, "c": "y", "x_submitted_at": 2}) == {"c": {"old": "x", "new": "y"}}


def test_options():
    base()
    seed("props", "master_societies", society_name="Ajnara", city="Noida", locality="Sector 74")
    person("exec@openhouse.in", "Exec", can_visit=True)
    r = web.get("/api/forms/config", headers=bearer("asha@openhouse.in")).get_json()
    assert r["options"]["assignedToList"] == ["Exec"] and r["options"]["sources"] == ["CP", "Direct"] and r["open"] is True
    assert web.post("/api/forms/token-request/kyc", json={}, headers=bearer("asha@openhouse.in")).status_code == 403
    assert web.post("/api/forms/token-request/kyc", json={}, headers=bearer("mina@openhouse.in")).status_code == 503


def test_private_links():
    key = rsa.newkeys(1024)[1].save_pkcs1().decode()
    config.OPENHOUSE_TMD_SELLER_KYC_JSON = json.dumps({"type": "service_account", "client_email": "a@b.iam.gserviceaccount.com", "private_key": key, "token_uri": "https://x"})
    name = kycstore.object_name("OH/1", "owner", "owner_pan", "my pan.PDF")
    assert name.startswith("supply-kyc/OH_1/owner/owner_pan/") and name.endswith(".pdf")
    row = {"owner_pan_url": kycstore.ref(name), "cheque_image_url": "https://res.cloudinary.com/x.jpg", "city": "gs://not-a-file-column"}
    shown = kycstore.to_show(row)
    assert shown["owner_pan_url"].startswith("https://storage.googleapis.com/") and "X-Goog-Signature=" in shown["owner_pan_url"]
    assert kycstore.to_store(shown) == row
    config.OPENHOUSE_TMD_SELLER_KYC_JSON = ""
    assert kycstore.to_show(row) == row


def test_sign_in():
    base()
    assert web.get("/api/auth/google/client").get_json() == {} and web.post("/api/auth/google/code", json={"code": "c"}).status_code == 400
    config.GOOGLE_OAUTH_CLIENT_ID, config.FORMS_GOOGLE_CLIENT_SECRET = "forms-client", "s3cret"
    assert web.get("/api/auth/google/client").get_json()["client_id"] == "forms-client"
    given = {"id_token": "t", "access_token": "acc", "refresh_token": "ref", "scope": " ".join(google.SCOPES)}
    google.exchange = lambda code, uri: given if (code, uri) == ("good", config.FRONTEND_ORIGIN + "/login") else None
    auth_api.id_token = SimpleNamespace(verify_oauth2_token=lambda t, r, client: {"email": "asha@openhouse.in", "email_verified": True} if client == "forms-client" else None)
    token = lambda: one("props", "SELECT google_refresh_token t FROM users WHERE name = 'Asha'")["t"]
    r = web.post("/api/auth/google/code", json={"code": "good"})
    assert r.status_code == 200 and r.get_json()["token"] and "google_missing" not in r.get_json() and token() == "ref"
    assert '"ref"' not in r.get_data(as_text=True) and '"acc"' not in r.get_data(as_text=True)
    given.update(refresh_token="worse", scope="openid email")      # Gmail left unticked: signed in, the good token stays
    assert web.post("/api/auth/google/code", json={"code": "good"}).get_json()["google_missing"] is True and token() == "ref"
    given.update(refresh_token=None, scope=" ".join(google.SCOPES))
    assert web.post("/api/auth/google/code", json={"code": "good"}).status_code == 200 and token() == "ref"
    assert web.post("/api/auth/google/code", json={"code": "bad"}).status_code == 401
    google._token = lambda **f: SimpleNamespace(status_code=200, ok=True, raise_for_status=lambda: None, json=lambda: {"access_token": "new"}) if f["refresh_token"] == "ref" else None
    assert google.access_token(one("props", "SELECT id FROM users WHERE name = 'Asha'")["id"]) == "new"
    google._token = lambda **f: SimpleNamespace(status_code=400, ok=False)
    for uid in (one("props", "SELECT id FROM users WHERE name = 'Asha'")["id"], one("props", "SELECT id FROM users WHERE name = 'Mina'")["id"]):
        try:
            google.access_token(uid)
            raise AssertionError("not refused")
        except google.NotConnected:
            pass
    config.GOOGLE_OAUTH_CLIENT_ID = config.FORMS_GOOGLE_CLIENT_SECRET = ""


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
