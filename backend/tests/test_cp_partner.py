"""Self-check for CP's partner side, copied as CP has it but switched off (user, 28 Dec: the partners' app stays on CP).
While CP_PARTNER_API is unset, CP's own sign-in (OTP send / verify, phone login, logout), every route of
routes/submissions.py, meta.py's /my-rm and /rm-contacts, and "View as CP" answer 503 "switched off" for every caller and
do nothing: no SMS, no token or cookie, no row written. Our staff keep the shared routes CP's Submissions screen calls
(/me, /societies, /media/upload). With the switch on, the same routes behave as CP's, on the throwaway DB, with
Kaleyra's HTTP call faked: no SMS ever leaves the machine. Run: python -m backend.tests.test_cp_partner"""
import hashlib
import io
import smtplib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from unittest.mock import patch

import requests

from backend import cp
from backend.app import create_app
from backend.cp.auth import generate_token
from backend.cp.config import Config
from backend.cp.routes import auth_routes, submissions
from backend.tests import throwaway
from backend.tests.cp_conftest import full
from backend.tests.test_people import seed_rm
from backend.tests.throwaway import bearer, one, rows, seed, snapshot

throwaway.use()
throwaway.no_http()
smtplib.SMTP = smtplib.SMTP_SSL = throwaway._refuse_http  # CP's alert mails go by Gmail SMTP: never in a test
app = create_app()
OFF = (503, {"error": "switched off until the partners' app moves"})
RELAY_KEY = "relay-test-key"

# Every partner route, from the decorators in CP's routes/{auth_routes,submissions,meta}.py (1a384fe), "/api" -> "/api/cp".
PARTNER = """
POST   auth/send-otp
POST   auth/verify-otp
POST   auth/logout
POST   auth/phone-login
GET    submissions/stats
GET    submissions
GET    submissions/search
GET    submissions/<int:sid>
POST   submissions
POST   check-duplicate
POST   submissions/<int:sid>/withdraw
POST   submissions/<int:sid>/counter-offer-response
PATCH  submissions/<int:sid>/asking-price
GET    submissions/<int:sid>/events
GET    submissions/<int:sid>/rm-options
POST   submissions/<int:sid>/media
DELETE submissions/<int:sid>/media/video
POST   submissions/<int:sid>/book-visit
GET    my-rm
GET    rm-contacts
"""


def graph():
    """CP staff (a manager, an RM under them, a viewer, an admin channel_partner), one partner owned by the RM with one
    unit-less submission (so a partner could withdraw it), a society in the Properties DB."""
    throwaway.reset()
    g = {"mgr": seed_rm("mgr@openhouse.in", name="Mgr", phone="+91 9000000001", is_manager=True, city="Noida"),
         "admin": seed("cp", "channel_partners", cp_code="ADMIN", name="Admin", phone="9000000004", email="admin@openhouse.in",
                       role="admin", is_admin=True, city="Noida"),
         "viewer": seed_rm("viewer@openhouse.in", name="View", phone="9000000006", is_viewer=True, city="Noida")}
    g["rm"] = seed_rm("rm@openhouse.in", name="Rm One", phone="+91 9000000002", manager_ids=[g["mgr"]["id"]], city="Noida")
    g["cp"] = seed("cp", "channel_partners", cp_code="CP0001", name="Partner", phone="9000000005", company="Acme", role="cp",
                   rm_id=g["rm"]["id"], city="Noida")
    g["sub"] = seed("cp", "submissions", cp_id=g["cp"]["id"], society_name="Palm Grove", status="Submitted", public_id="OHLNC0001",
                    city="Noida", unit_less=True, videos=throwaway.Json([{"public_id": "v1", "url": "u"}]))
    seed("props", "master_societies", society_name="Lake View", city="Noida", locality="Sector 50")
    full("mgr@openhouse.in", "admin@openhouse.in", "viewer@openhouse.in", "rm@openhouse.in")
    return g


def partner_list():
    """PARTNER as (method, path)."""
    return sorted((m, "/api/cp/" + p) for m, p in (line.split() for line in PARTNER.strip().splitlines()))


def partner_rules():
    return sorted((m, r.rule) for r in app.url_map.iter_rules()
                  if r.endpoint.split(".")[0] in cp.PARTNER_BLUEPRINTS or r.endpoint in cp.PARTNER_ENDPOINTS
                  for m in r.methods - {"HEAD", "OPTIONS"})


class _Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.text = status, body or {}, "{}"

    def json(self):
        return self._body


@contextmanager
def fake_http(status=202, body=None):
    """Kaleyra's (and Cloudinary's) HTTP endpoint faked; yields the calls. Any other address still fails the test."""
    calls, refuse = [], requests.post

    def post(url, **kw):
        if not url.startswith(("https://api.kaleyra.io/", "https://api.cloudinary.com/")):
            return refuse(url, **kw)
        calls.append({"url": url, **kw})
        return _Resp(status, body)
    with patch.object(requests, "post", post):
        yield calls


@contextmanager
def recorders():
    """CP's token signers and its new-listing alert, recorded (and still run): yields {name: [args, ...]}."""
    seen = {"generate_token": [], "_generate_rm_token": [], "alert": []}

    def rec(name, real):
        return lambda *a, **k: seen[name].append(a) or real(*a, **k)
    with patch.object(auth_routes, "generate_token", rec("generate_token", auth_routes.generate_token)), \
            patch.object(auth_routes, "_generate_rm_token", rec("_generate_rm_token", auth_routes._generate_rm_token)), \
            patch.object(submissions, "send_new_submission_alert_async", lambda sid: seen["alert"].append(sid)):
        yield seen


def cookie_of(r) -> str | None:
    for h in r.headers.getlist("Set-Cookie"):
        c = SimpleCookie(h)
        if Config.AUTH_COOKIE_NAME in c:
            return c[Config.AUTH_COOKIE_NAME].value
    return None


def test_partner_routes_are_the_gated_ones():
    """The gate covers exactly CP's partner routes (submissions.py by blueprint, so a route added there is gated and shows
    up here; the rest by endpoint name, each of which must exist)."""
    want = partner_list()
    assert partner_rules() == want, {"missing": sorted(set(want) - set(partner_rules())), "extra": sorted(set(partner_rules()) - set(want))}
    assert cp.PARTNER_ENDPOINTS <= set(app.view_functions), cp.PARTNER_ENDPOINTS - set(app.view_functions)
    assert ("GET", "/api/cp/me") not in partner_rules()  # shared with our staff


def test_partner_side_switched_off():
    """Switch unset: every partner route, for every kind of caller, answers "switched off" and does nothing. The settings
    are the ones under which CP WOULD act (Kaleyra set, phone login allowed, relay key set), so a missing gate shows."""
    g = graph()
    sid, partner = g["sub"]["id"], g["cp"]
    token = generate_token(partner)
    callers = {"nobody": {}, "our staff (admin)": bearer("admin@openhouse.in"), "our staff (rm)": bearer("rm@openhouse.in"),
               "a partner token": {"Authorization": "Bearer " + token},
               "a partner cookie": {"Origin": Config.FRONTEND_ORIGIN},
               "relay as partner": {"X-API-Key": RELAY_KEY, "X-Broker-Id": "9000000005"}}
    body = {"phone": "9000000005", "code": "123456", "society": "Lake View", "city": "Noida", "tower": "B", "unit_no": "202",
            "date": (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d"), "slot": "morning", "action": "accept",
            "asking_price": 100, "photos": ["p1"], "public_id": "v1"}
    before = snapshot()
    with patch.multiple(Config, KALEYRA_API_KEY="test-kaleyra-key", OTP_ENABLED=False, RELAY_API_KEY=RELAY_KEY), \
            fake_http() as sms, recorders() as seen:
        for who, headers in callers.items():
            client = app.test_client()
            if who == "a partner cookie":
                client.set_cookie(Config.AUTH_COOKIE_NAME, token)
            # "View as CP" (admin.py, Task 2) is staff-only: CP's own 401 / 403 reach other callers first
            view_as = [("POST", f"/api/cp/admin/impersonate-cp/{partner['id']}")] if who.startswith("our staff") else []
            for method, rule in partner_list() + view_as:
                r = client.open(rule.replace("<int:sid>", str(sid)), method=method, json=body, headers=headers)
                assert (r.status_code, r.get_json()) == OFF, (who, method, rule, r.status_code, r.get_json())
                assert not r.headers.getlist("Set-Cookie"), (who, rule, "a cookie was set")
    assert snapshot() == before, "a switched-off partner route wrote"
    assert sms == [] and seen == {"generate_token": [], "_generate_rm_token": [], "alert": []}, (sms, seen)


def test_partner_me_refused_while_off():
    """/me is shared with our staff, so it is not gated: a partner session there is refused by auth.py (CP's own answers)."""
    g = graph()
    token = generate_token(g["cp"])
    with_cookie = app.test_client()
    with_cookie.set_cookie(Config.AUTH_COOKIE_NAME, token)
    with patch.object(Config, "RELAY_API_KEY", RELAY_KEY):
        cases = [(app.test_client(), {"Authorization": "Bearer " + token}, {"error": "Invalid token"}),
                 (with_cookie, {}, {"error": "Invalid token"}),
                 (app.test_client(), {"X-API-Key": RELAY_KEY, "X-Broker-Id": "9000000005"}, {"error": "Missing authentication credentials"}),
                 (app.test_client(), {}, {"error": "Missing authentication credentials"})]
        for client, headers, answer in cases:
            r = client.get("/api/cp/me", headers=headers)
            assert (r.status_code, r.get_json()) == (401, answer), (headers, r.get_json())


def test_staff_shared_routes_with_switch_off():
    """The require_auth routes CP's staff Submissions screen calls work for our staff with the partner switch off:
    /me (AuthContext), /societies (on-behalf form, AddUnit Step1), /media/upload (detail panel's MediaSection)."""
    g = graph()
    client = app.test_client()
    rm, mgr, viewer = g["rm"], g["mgr"], g["viewer"]

    def rm_user(row, role, is_manager=False, manager_ids=()):
        return {"user": {"id": f"rm-{row['id']}", "rm_id": row["id"], "cp_code": f"RM{row['id']:04d}", "name": row["name"],
                         "phone": row["phone"], "company": "Openhouse", "city": "Noida", "isAdmin": False, "role": role,
                         "isManager": is_manager, "isViewer": False, "managerIds": list(manager_ids), "microMarkets": []}}
    for email, answer in [("rm@openhouse.in", rm_user(rm, "rm", manager_ids=[mgr["id"]])),
                          ("mgr@openhouse.in", rm_user(mgr, "manager", is_manager=True)),
                          # CP's /me does not read is_viewer, so a viewer shows as an RM there (CP bug, kept as CP has it)
                          ("viewer@openhouse.in", rm_user(viewer, "rm")),
                          ("admin@openhouse.in", {"user": {"id": "ADMIN", "cp_code": "ADMIN", "name": "Admin", "phone": "9000000004",
                                                           "company": None, "city": "Noida", "isAdmin": True, "role": "admin",
                                                           "microMarkets": []}})]:
        r = client.get("/api/cp/me", headers=bearer(email))
        assert (r.status_code, r.get_json()) == (200, answer), (email, r.get_json())

    r = client.get("/api/cp/societies?search=lake&limit=15&city=Noida", headers=bearer("rm@openhouse.in"))
    assert r.status_code == 200 and [s["name"] for s in r.get_json()["societies"]] == ["Lake View"], r.get_json()

    with patch.multiple(Config, CLOUDINARY_CLOUD_NAME="test-cloud", CLOUDINARY_UPLOAD_PRESET="test-preset"), \
            fake_http(200, {"public_id": "abc", "secure_url": "https://res.cloudinary.com/x/abc.png"}) as calls:
        r = client.post("/api/cp/media/upload", headers=bearer("rm@openhouse.in"), content_type="multipart/form-data",
                        data={"file": (io.BytesIO(b"png"), "a.png", "image/png"), "resource_type": "image"})
    assert (r.status_code, r.get_json()) == (200, {"publicId": "abc", "secureUrl": "https://res.cloudinary.com/x/abc.png"}), r.get_json()
    assert [c["url"] for c in calls] == ["https://api.cloudinary.com/v1_1/test-cloud/image/upload"]
    # what our staff may NOT do with the switch off: CP's partner routes, even as an admin
    assert (lambda r: (r.status_code, r.get_json()))(client.get("/api/cp/submissions", headers=bearer("admin@openhouse.in"))) == OFF


@contextmanager
def partner_on(**cfg):
    with patch.multiple(Config, CP_PARTNER_API=True, **cfg):
        yield


def test_otp_sign_in_switched_on():
    """Switch on, Kaleyra set: CP's OTP sign-in as CP does it, the SMS going to the faked Kaleyra only."""
    g = graph()
    partner, client = g["cp"], app.test_client()
    with partner_on(KALEYRA_API_KEY="test-kaleyra-key", OTP_ENABLED=True), fake_http() as sms, recorders() as seen:
        r = client.post("/api/cp/auth/send-otp", json={"phone": "99999 99999"})
        assert (r.status_code, r.get_json()) == (200, {"success": True, "user": None, "token": None,
                                                       "message": "Phone not registered as a channel partner",
                                                       "rm_contacts": {"Noida": {"name": "Mgr", "phone": "+91 9000000001"}}}), r.get_json()
        assert sms == []
        r = client.post("/api/cp/auth/send-otp", json={"phone": "+91 90000 00005"})
        assert (r.status_code, r.get_json()) == (200, {"success": True, "status": "sent", "devMode": False, "message": "OTP sent"})
        assert [c["url"] for c in sms] == [f"https://api.kaleyra.io/v2/{Config.KALEYRA_SID}/messages"]
        sent = sms[0]["json"]
        code = sent["template_data"]["var"]
        assert sent == {"to": "+919000000005", "sender": Config.KALEYRA_SENDER_ID, "type": "OTP", "channel": "SMS",
                        "body": f"Your OTP for login is {code}. Avano Technologies Pvt Ltd.", "template_id": Config.KALEYRA_TEMPLATE_ID,
                        "template_data": {"var": code}} and sms[0]["headers"]["api-key"] == "test-kaleyra-key"
        otp = one("cp", "SELECT * FROM otp_tokens WHERE phone = '9000000005'")
        assert otp["otp_hash"] == hashlib.sha256(code.encode()).hexdigest() and otp["used_at"] is None and otp["attempts"] == 0

        r = client.post("/api/cp/auth/verify-otp", json={"phone": "9000000005", "code": "111111" if code != "111111" else "222222"})
        assert (r.status_code, r.get_json()) == (401, {"success": False, "status": "invalid", "error": "Invalid OTP"})
        assert cookie_of(r) is None and one("cp", "SELECT attempts FROM otp_tokens WHERE id = %s", (otp["id"],))["attempts"] == 1

        r = client.post("/api/cp/auth/verify-otp", json={"phone": "9000000005", "code": code})
        user = {"id": "CP0001", "cp_code": "CP0001", "name": "Partner", "phone": "9000000005", "company": "Acme", "city": "Noida",
                "isAdmin": False, "role": "cp", "microMarkets": []}
        assert (r.status_code, r.get_json()) == (200, {"success": True, "user": user}), r.get_json()
        assert cookie_of(r) and len(seen["generate_token"]) == 1
        assert one("cp", "SELECT used_at FROM otp_tokens WHERE id = %s", (otp["id"],))["used_at"]
        assert one("cp", "SELECT last_login FROM channel_partners WHERE id = %s", (partner["id"],))["last_login"]
        assert client.get("/api/cp/me").get_json() == {"user": user}  # the session cookie, as CP's partners' app uses it

        r = client.post("/api/cp/auth/phone-login", json={"phone": "9000000005"}, headers={"Origin": Config.FRONTEND_ORIGIN})
        assert (r.status_code, r.get_json()) == (410, {"error": "Phone-only login is disabled. Use /auth/send-otp then /auth/verify-otp."})

        r = client.post("/api/cp/auth/logout", headers={"Origin": Config.FRONTEND_ORIGIN})
        assert (r.status_code, r.get_json()) == (200, {"success": True}) and not client.get_cookie(Config.AUTH_COOKIE_NAME)
        assert client.get("/api/cp/me").status_code == 401
    assert len(sms) == 1


def test_otp_cp_fallbacks_switched_on():
    """Two of CP's own fallbacks, kept as CP has them (and a reason to set OTP_ENABLED=true and KALEYRA_API_KEY before
    the switch goes on): with OTP_ENABLED off, phone-only login signs anyone in by phone; with Kaleyra unset, OTP is a dev
    mode where any 6 digits pass. Neither sends anything."""
    g = graph()
    client = app.test_client()
    with partner_on(OTP_ENABLED=False), fake_http() as sms:
        r = client.post("/api/cp/auth/phone-login", json={"phone": "9000000002"})
        assert r.status_code == 200 and r.get_json()["user"]["rm_id"] == g["rm"]["id"] and cookie_of(r), r.get_json()
        r = app.test_client().post("/api/cp/auth/send-otp", json={"phone": "9000000005"})
        assert r.get_json() == {"success": True, "status": "dev_bypass", "devMode": True, "message": "Dev mode — enter 000000"}
        r = app.test_client().post("/api/cp/auth/verify-otp", json={"phone": "9000000005", "code": "424242"})
        assert r.status_code == 200 and r.get_json()["user"]["cp_code"] == "CP0001" and cookie_of(r)
    assert sms == [] and rows("cp", "SELECT id FROM otp_tokens") == []


def test_partner_routes_switched_on():
    """Switch on: a partner's own listings, as CP serves and writes them (signed in with a CP partner session)."""
    g = graph()
    partner, sid = g["cp"], g["sub"]["id"]
    client = app.test_client()
    client.set_cookie(Config.AUTH_COOKIE_NAME, generate_token(partner))
    post = {"headers": {"Origin": Config.FRONTEND_ORIGIN}}
    with partner_on(), recorders() as seen:
        r = client.get("/api/cp/submissions")
        assert r.status_code == 200 and [s["id"] for s in r.get_json()["submissions"]] == [sid] and r.get_json()["stats"]["Submitted"] == 1
        assert client.get("/api/cp/submissions/stats").get_json()["stats"]["submitted"] == 1
        assert client.get("/api/cp/my-rm").get_json() == {"rm": {"name": "Rm One", "phone": "+91 9000000002"}}
        assert client.get("/api/cp/rm-contacts").get_json() == {"contacts": {"Noida": {"name": "Mgr", "phone": "+91 9000000001"}}}
        assert client.get(f"/api/cp/submissions/{sid}/rm-options").get_json() == {
            "rms": [{"id": g["mgr"]["id"], "name": "Mgr"}, {"id": g["rm"]["id"], "name": "Rm One"}, {"id": g["viewer"]["id"], "name": "View"}]}

        r = client.post("/api/cp/submissions", json={"society": "Lake View", "city": "Noida", "tower": "B", "unit_no": "202", "bhk": "3",
                                                     "floor": "2", "sqft": 1500, "asking_price": 15000000}, **post)
        assert r.status_code == 201, r.get_json()
        new = r.get_json()
        assert (new["public_id"], new["status"], new["message"]) == ("OHLNC0002", "Submitted", "Unit submitted for evaluation"), new
        row = one("cp", "SELECT cp_id, society, city, tower, unit_no, status, listing_rm_id FROM submissions WHERE id = %s", (new["submission_id"],))
        assert row == {"cp_id": partner["id"], "society": "Lake View", "city": "Noida", "tower": "B", "unit_no": "202", "status": "Submitted",
                       "listing_rm_id": g["mgr"]["id"]}, row
        assert rows("cp", "SELECT actor_cp_id, kind, to_status, text FROM submission_events WHERE submission_id = %s", (new["submission_id"],)) == \
            [{"actor_cp_id": partner["id"], "kind": "system", "to_status": "Submitted", "text": "Unit submitted"}]
        assert seen["alert"] == [new["submission_id"]]

        day = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d")
        r = client.post(f"/api/cp/submissions/{sid}/book-visit", json={"date": day, "slot": "morning"}, **post)
        assert r.status_code == 200 and one("cp", "SELECT status FROM submissions WHERE id = %s", (sid,))["status"] == "Visit Requested"
        r = client.delete(f"/api/cp/submissions/{sid}/media/video", json={"public_id": "v1"}, **post)
        assert (r.status_code, r.get_json()) == (200, {"ok": True, "videos": []}), r.get_json()
        r = client.post(f"/api/cp/submissions/{sid}/withdraw", **post)
        assert (r.status_code, r.get_json()) == (200, {"ok": True, "withdrawn": True})
        assert client.post("/api/cp/check-duplicate", json={"society": "Lake View", "city": "Noida"}, **post).status_code == 200
        acts = [(a["actor_type"], a["actor_id"], a["action"]) for a in rows("cp", "SELECT actor_type, actor_id, action FROM activity_log ORDER BY id")]
        assert acts == [("cp", partner["id"], a) for a in ("submission_created", "cp_visit_requested", "cp_media_deleted", "submission_withdrawn")], acts

    # the relay-as-partner path on require_auth routes (CP's, behind the same switch)
    with partner_on(RELAY_API_KEY=RELAY_KEY):
        r = app.test_client().get("/api/cp/submissions/stats", headers={"X-API-Key": RELAY_KEY, "X-Broker-Id": "+91 9000000005"})
        assert r.status_code == 200 and r.get_json()["stats"]["Submitted"] == 1, r.get_json()


def test_partner_switch_needs_cp_settings_at_start_up():
    """CP's create_app runs Config.validate() at start-up; ours runs it in cp.register only when CP_PARTNER_API=1, plus
    one check (OTP_ENABLED=true): a partner switch with OTP off (phone-only login), OTP on without Kaleyra (any 6 digits
    pass) or no CP JWT secret refuses to boot. With the switch off nothing is checked."""
    good = {"CP_PARTNER_API": True, "OTP_ENABLED": True, "KALEYRA_API_KEY": "test-kaleyra-key", "JWT_SECRET": "t" * 48}
    for bad, name in [({"OTP_ENABLED": False}, "OTP_ENABLED"), ({"KALEYRA_API_KEY": None}, "KALEYRA_API_KEY"),
                      ({"JWT_SECRET": None}, "JWT_SECRET"), ({"JWT_SECRET": "change-me-to-a-48-char-random-string"}, "JWT_SECRET"),
                      ({"DATABASE_URL": None}, "DATABASE_URL")]:
        with patch.multiple(Config, **{**good, **bad}):
            try:
                create_app()
            except RuntimeError as e:
                assert name in str(e), (bad, str(e))
            else:
                raise AssertionError(f"booted with the partner switch on and {bad}")
    with patch.multiple(Config, **good):
        assert "cp_auth_routes.send_otp_route" in create_app().view_functions  # boots
    calls = []
    with patch.multiple(Config, CP_PARTNER_API=False, OTP_ENABLED=False, KALEYRA_API_KEY=None, JWT_SECRET=None), \
            patch.object(Config, "validate", lambda: calls.append("validate")):
        assert "cp_auth_routes.send_otp_route" in create_app().view_functions
    assert calls == [], calls


if __name__ == "__main__":
    test_partner_routes_are_the_gated_ones()
    test_partner_side_switched_off()
    test_partner_me_refused_while_off()
    test_staff_shared_routes_with_switch_off()
    test_otp_sign_in_switched_on()
    test_otp_cp_fallbacks_switched_on()
    test_partner_routes_switched_on()
    test_partner_switch_needs_cp_settings_at_start_up()
    print("ok")
