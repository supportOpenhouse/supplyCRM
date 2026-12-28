"""Self-check for the CP package (Phase 3, Task 1): its sign-in adapter (the person's level on CP Inventory: hidden / read /
full, and who a Supply CRM admin is there, with and without a CP row), the partner switch, its db and config shims, the CP
page's access, CP's origin guard and the /api/cp/ JSON (throwaway DB). Run: python -m backend.tests.test_cp_auth"""
import json
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import jwt
from flask import Flask, g, jsonify
from flask.json.provider import DefaultJSONProvider

from backend.app import create_app
from backend.cp import auth as cp_auth
from backend.cp import db as cp_db
from backend.cp.config import Config
from backend.services import access, people
from backend.tests import throwaway
from backend.tests.cp_conftest import full
from backend.tests.test_people import seed_cp_admin, seed_direct_user, seed_forms_user, seed_rm
from backend.tests.throwaway import bearer, one, seed

throwaway.use()
throwaway.no_http()
NO_ACCESS = (403, {"error": "No CP Inventory access"})
READ_ONLY = (403, {"error": "READ ONLY FOR YOU AS OF NOW"})
NO_ROW = (403, {"error": "To make changes here, your email needs a row in CP Inventory"})
app = create_app()


@app.get("/api/cp/test-staff")
@cp_auth.require_staff
def staff_only():
    return jsonify({"user": g.user})


@app.post("/api/cp/test-acting")
@cp_auth.require_staff
@cp_auth.require_acting_staff
def acting_staff_only():
    return jsonify({"ok": True})


@app.get("/api/cp/test-any")
@cp_auth.require_auth
def any_user():
    return jsonify({"user": g.user})


@app.post("/api/cp/test-any-write")
@cp_auth.require_auth
def any_user_write():
    return jsonify({"ok": True})


@app.post("/api/cp/test-on-behalf")
@cp_auth.require_relay_on_behalf
def on_behalf():
    return jsonify({"cp_id": g.relay_target_cp_id, "by": g.relay_submitted_by_name})


@app.post("/api/test-not-cp")
def not_cp():
    return jsonify({"ok": True})


SAMPLE = {"at": datetime(2026, 12, 28, 10, 30, tzinfo=timezone.utc), "naive": datetime(2026, 12, 28, 10, 30),
          "day": date(2026, 12, 28), "price": Decimal("12.50"), "n": Decimal("3")}
for _prefix in ("/api/cp", "/api", "/api/direct"):
    app.add_url_rule(f"{_prefix}/test-json", f"test_json{_prefix.replace('/', '_')}", lambda: jsonify(SAMPLE))

client = app.test_client()
WEEK = 7 * 24 * 3600


def send(path, headers=None, cookie=None, method="get"):
    """A request, with CP's session cookie when given (the test client sends cookies from its jar, not from a Cookie header)."""
    if cookie is not None:
        client.set_cookie(Config.AUTH_COOKIE_NAME, cookie)
    try:
        return getattr(client, method)(path, headers=headers or {})
    finally:
        client.delete_cookie(Config.AUTH_COOKIE_NAME)


def user_of(email, path="/api/cp/test-staff"):
    r = client.get(path, headers=bearer(email))
    return r.status_code, r.get_json()


def call(method, path, email, body=None):
    r = client.open("/api/cp/" + path, method=method, headers=bearer(email), json=body)
    return r.status_code, r.get_json()


def staff_user(email):
    code, body = user_of(email)
    assert code == 200, (email, code, body)
    u = body["user"]
    iat, exp = u.pop("iat"), u.pop("exp")
    assert abs(iat - time.time()) < 60 and exp - iat == WEEK, (iat, exp)  # CP: staff tokens last 7 days
    return u


# ── our token = CP staff, in the payload CP's own staff login signs ──

def test_staff_payload_shapes():
    throwaway.reset()
    mgr = seed_rm("mgr@openhouse.in", name="Mgr", phone="+91 9000000001", is_manager=True, city="Noida")
    rm = seed_rm("RM@openhouse.in", name="Rm", phone="+91 9000000002", manager_ids=[mgr["id"]], city="Noida")
    viewer = seed_rm("viewer@openhouse.in", name="View", phone="9000000003", is_viewer=True, city="Gurgaon")
    admin = seed("cp", "channel_partners", cp_code="ADMIN", name="Admin", phone="9000000004", email="admin@openhouse.in",
                 role="admin", is_admin=True, city="Noida")
    plain = seed_cp_admin(phone="9000000005", email="admin2@openhouse.in")  # role 'admin', is_admin left FALSE (one such row on prod)
    # routes/auth_routes.py _generate_rm_token
    assert staff_user("rm@openhouse.in") == {"rm_id": rm["id"], "cp_code": f"RM{rm['id']:04d}", "phone": "+91 9000000002", "is_admin": False,
                                             "role": "rm", "is_manager": False, "is_viewer": False, "manager_ids": [mgr["id"]], "city": "Noida"}
    assert staff_user("mgr@openhouse.in") == {"rm_id": mgr["id"], "cp_code": f"RM{mgr['id']:04d}", "phone": "+91 9000000001", "is_admin": False,
                                              "role": "manager", "is_manager": True, "is_viewer": False, "manager_ids": [], "city": "Noida"}
    assert staff_user("viewer@openhouse.in") == {"rm_id": viewer["id"], "cp_code": f"RM{viewer['id']:04d}", "phone": "9000000003", "is_admin": False,
                                                 "role": "viewer", "is_manager": False, "is_viewer": True, "manager_ids": [], "city": "Gurgaon"}
    # auth.py generate_token
    assert staff_user("Admin@openhouse.in") == {"cp_id": admin["id"], "cp_code": "ADMIN", "phone": "9000000004", "is_admin": True,
                                                "role": "admin", "city": "Noida"}
    assert staff_user("admin2@openhouse.in") == {"cp_id": plain["id"], "cp_code": plain["cp_code"], "phone": "9000000005", "is_admin": False,
                                                 "role": "admin", "city": None}
    # the shared require_auth routes take our staff token too; CP staff open the CP page
    assert user_of("rm@openhouse.in", "/api/cp/test-any")[1]["user"]["rm_id"] == rm["id"]
    for email in ("rm@openhouse.in", "mgr@openhouse.in", "viewer@openhouse.in", "admin@openhouse.in", "admin2@openhouse.in"):
        p = people.who(email)
        assert access.can(p, "cp_submissions") and "cp_submissions" in access.pages(p), email
    # the row is read on every request: deactivated in CP = out at once
    one("cp", "UPDATE rms SET is_active = FALSE WHERE id = %s RETURNING id", (rm["id"],))
    assert user_of("rm@openhouse.in") == NO_ACCESS


def test_viewer_is_read_only():
    throwaway.reset()
    full("viewer@openhouse.in", "rm@openhouse.in")
    seed_rm("viewer@openhouse.in", name="View", phone="9000000003", is_viewer=True, city="Gurgaon")
    seed_rm("rm@openhouse.in", phone="9000000002")
    r = client.post("/api/cp/test-acting", headers=bearer("viewer@openhouse.in"))
    assert r.status_code == 403 and r.get_json() == {"error": "Viewers have read-only access"}, r.get_json()
    assert client.post("/api/cp/test-acting", headers=bearer("rm@openhouse.in")).status_code == 200


def test_no_cp_row_refused():
    throwaway.reset()
    seed_direct_user("drm@openhouse.in", role="rm")
    seed_forms_user("poc@openhouse.in", name="Asha K")
    seed_direct_user("dadmin@openhouse.in", role="admin")   # a Direct admin is no Supply CRM admin
    full("given@openhouse.in")                                # the setting alone opens nothing
    seed_rm("off@openhouse.in", phone="9000000006", is_active=False)
    seed_cp_admin(phone="9000000007", email="nullcp@openhouse.in", active=None)  # CP's login: channel_partners.is_active = TRUE
    seed_cp_admin(phone="9000000008", email="partner@openhouse.in", role="cp")  # a partner is not staff
    seed_rm("gone@openhouse.in", phone="9000000009")          # an active CP row, but turned off in Forms
    seed_forms_user("gone@openhouse.in", active=False, supplycrm_access={"cp": "full"})
    for who in ("drm", "poc", "dadmin", "given", "off", "nullcp", "partner", "gone"):
        email = f"{who}@openhouse.in"
        for path in ("test-staff", "test-any"):
            assert call("GET", path, email) == NO_ACCESS, (who, path, call("GET", path, email))
        assert call("PUT", "presets", email, PRESETS) == NO_ACCESS, who
        p = people.who(email)
        assert p is None or (access.can(p, "cp_submissions") is False and "cp_submissions" not in access.pages(p)), email
    assert people.cp_user("nullcp@openhouse.in") is None
    # no credentials: CP's answer
    r = client.get("/api/cp/test-staff")
    assert r.status_code == 401 and r.get_json() == {"error": "Missing authentication credentials"}, r.get_json()
    # our token, expired or forged: refused
    bad = jwt.encode({"sub": "dadmin@openhouse.in", "email": "dadmin@openhouse.in", "exp": 1}, "not-our-secret", algorithm="HS256")
    r = client.get("/api/cp/test-staff", headers={"Authorization": "Bearer " + bad})
    assert r.status_code == 401 and r.get_json() == {"error": "Invalid token"}, r.get_json()


# ── the person's level on CP Inventory (services/access.granted) covers our sign-in ──

PRESETS = {"presets": [None, None, None]}


def test_levels():
    """Hidden = 403 on everything; read = GET only; full = writes too, and then CP's own role rules decide. Set by nobody = full for a CP RM,
    read for the rest of the staff. CP-signed tokens (partners, behind CP_PARTNER_API) are CP's own and not under it."""
    throwaway.reset()
    staff = {"rm": {}, "mgr": {"is_manager": True}, "viewer": {"is_viewer": True}}
    for n, (role, flags) in enumerate(staff.items()):
        for m, level in enumerate(("unset", "hidden", "read", "full")):
            email = f"{role}.{level}@openhouse.in"
            seed_rm(email, name=email, phone=f"90000000{n}{m}", **flags)
            if level != "unset":
                seed_forms_user(email, supplycrm_access={} if level == "hidden" else {"cp": level})
    seed_cp_admin(phone="9000000099", email="cpadmin@openhouse.in")          # a CP admin is a member here
    writes = [("PUT", "presets", PRESETS), ("POST", "test-acting", None), ("POST", "test-any-write", None), ("DELETE", "admin/submissions/1", None)]
    for role in staff:
        for method, path, body in [("GET", "presets", None), ("GET", "test-any", None), *writes]:
            assert call(method, path, f"{role}.hidden@openhouse.in", body) == NO_ACCESS, (role, method, path)
    for email in [f"{who}@openhouse.in" for who in ("rm.read", "mgr.read", "viewer.read", "mgr.unset", "viewer.unset", "cpadmin")]:
        for method, path, body in writes:
            assert call(method, path, email, body) == READ_ONLY, (email, method, path)
        assert call("GET", "presets", email)[1]["presets"] == [None, None, None] and call("GET", "test-staff", email)[0] == 200, email
    for role, level in [*((role, "full") for role in staff), ("rm", "unset")]:
        email = f"{role}.{level}@openhouse.in"
        assert call("PUT", "presets", email, PRESETS)[1]["presets"] == [None, None, None] and call("POST", "test-any-write", email)[0] == 200, role
        want = (403, {"error": "Viewers have read-only access"}) if role == "viewer" else (200, {"ok": True})
        assert call("POST", "test-acting", email) == want, role
        assert call("DELETE", "admin/submissions/1", email) == (403, {"error": "Admin only"}), role       # CP's own rule
    # a partner's CP-signed token (switch on) is CP's, not ours: its writes are judged by CP's own rules
    cp = seed("cp", "channel_partners", cp_code="CP0001", name="Partner", phone="9800000001", role="cp", city="Noida")
    with patch.object(Config, "CP_PARTNER_API", True):
        r = send("/api/cp/test-any-write", {"Authorization": "Bearer " + cp_auth.generate_token(cp)}, method="post")
        assert (r.status_code, r.get_json()) == (200, {"ok": True}), r.get_json()


# ── a Supply CRM admin (Forms) is an admin in CP, whatever their CP row ──

def cards():
    """An RM's partner with one card at Visit Completed. Returns the card's id."""
    rm = seed_rm("rm@openhouse.in", name="Rm", phone="9000000002", city="Noida")
    cp = seed("cp", "channel_partners", cp_code="CP0001", name="Partner", phone="9800000001", role="cp", city="Noida", rm_id=rm["id"])
    return seed("cp", "submissions", cp_id=cp["id"], society_name="Palm Grove", city="Noida", status="Visit Completed", public_id="OHLNC0001")["id"]


def test_admin_with_an_rm_row():
    """role admin, unscoped, under the row's rm_id: their events and presets are that RM's. /me says admin too, so the screen agrees."""
    throwaway.reset()
    sid = cards()
    for n, (who, flags) in enumerate((("rmboss", {}), ("viewboss", {"is_viewer": True}))):
        email = f"{who}@openhouse.in"
        row = seed_rm(email, name=f"In CP {n}", phone=f"900000001{n}", city="Gurgaon", **flags)
        seed_forms_user(email, name=who, is_admin=True, supplycrm_access={})      # a stored map never limits an admin
        u = staff_user(email)
        assert {k: u[k] for k in ("rm_id", "cp_id", "cp_code", "phone", "role", "is_admin", "city")} == {
            "rm_id": row["id"], "cp_id": None, "cp_code": f"RM{row['id']:04d}", "phone": row["phone"], "role": "admin", "is_admin": True, "city": None}, u
        assert call("GET", "me", email) == (200, {"user": {"id": email, "cp_code": f"RM{row['id']:04d}", "name": who, "phone": row["phone"], "company": "Openhouse",
                                                             "city": None, "isAdmin": True, "role": "admin", "microMarkets": []}})
        assert call("GET", "admin/submissions", email)[1]["counts"]["Total"] == 1                # another RM's card, in another city
        one("cp", "UPDATE submissions SET status = 'Visit Completed' WHERE id = %s RETURNING id", (sid,))
        code, body = call("POST", f"admin/submissions/{sid}/counter-offer", email, {"price_lakhs": 95})     # CP reads g.user["cp_id"] here: None, not missing
        assert code == 200, body
        ev = one("cp", "SELECT actor_rm_id, actor_cp_id FROM submission_events WHERE submission_id = %s AND kind = 'counter_offer' ORDER BY id DESC LIMIT 1", (sid,))
        assert ev == {"actor_rm_id": row["id"], "actor_cp_id": None}, ev
        doc = {"presets": [{"name": who, "filters": {}}, None, None], "sequence": [1, 2, 3], "priority": None}
        assert call("PUT", "presets", email, doc) == call("GET", "presets", email) == (200, doc)
        assert one("cp", "SELECT preset1->>'name' AS n FROM user_filter_presets WHERE owner_rm_id = %s", (row["id"],)) == {"n": who}
        assert access.level(people.who(email), "cp_submissions") == "full"


def test_admin_with_an_admin_row():
    """CP's admin session as today: the channel_partners row's id."""
    throwaway.reset()
    sid = cards()
    row = seed("cp", "channel_partners", cp_code="ADMIN", name="Admin", phone="9000000004", email="boss@openhouse.in", role="admin", is_admin=True, city="Noida")
    seed_forms_user("boss@openhouse.in", name="Boss", is_super=True)
    assert staff_user("boss@openhouse.in") == {"cp_id": row["id"], "cp_code": "ADMIN", "phone": "9000000004", "is_admin": True, "role": "admin", "city": "Noida"}
    assert call("GET", "me", "boss@openhouse.in")[1]["user"]["name"] == "Admin"                    # CP's own /me
    assert call("POST", f"admin/submissions/{sid}/comment", "boss@openhouse.in", {"text": "hi"})[0] in (200, 201)
    assert one("cp", "SELECT actor_cp_id FROM submission_events WHERE kind = 'comment'") == {"actor_cp_id": row["id"]}
    assert access.level(people.who("boss@openhouse.in"), "cp_submissions") == "full"


def test_admin_without_a_row():
    """No active row there: an admin with no id, who sees what an admin sees and may only look. The same answer as access.level."""
    throwaway.reset()
    sid = cards()
    for who in ("new", "off"):
        seed_forms_user(f"{who}@openhouse.in", name=who, is_admin=True)
    seed_rm("off@openhouse.in", phone="9000000005", is_active=False)
    before = throwaway.snapshot()
    for who in ("new", "off"):
        email = f"{who}@openhouse.in"
        assert staff_user(email) == {"cp_id": None, "cp_code": None, "phone": None, "is_admin": True, "role": "admin", "city": None, "name": who}
        assert call("GET", "me", email.upper()) == (200, {"user": {"id": email, "cp_code": None, "name": who, "phone": None, "company": "Openhouse", "city": None,
                                                                    "isAdmin": True, "role": "admin", "microMarkets": []}})
        assert call("GET", "presets", email) == (200, {"presets": [None, None, None], "sequence": [1, 2, 3], "priority": None})
        assert call("GET", "admin/submissions", email)[1]["counts"]["Total"] == 1
        for method, path, body in (("PUT", "presets", PRESETS), ("POST", f"admin/submissions/{sid}/status", {"status": "Rejected"}), ("POST", "test-any-write", None),
                                   ("DELETE", f"admin/submissions/{sid}", None)):
            assert call(method, path, email, body) == NO_ROW, (who, method, path)
        assert access.level(people.who(email), "cp_submissions") == "read", who
    assert throwaway.snapshot() == before


# ── CP-signed tokens (partner and "view as CP" sessions) need the switch ──

def test_partner_token_needs_switch():
    throwaway.reset()
    cp = seed("cp", "channel_partners", cp_code="CP0001", name="Partner", phone="9800000001", role="cp", city="Noida")
    seed_rm("rm@openhouse.in", phone="9000000002")
    session = cp_auth.generate_token(cp)
    view_as = cp_auth.generate_token({**cp, "role": "cp", "is_admin": False}, ttl_minutes=60,
                                     extra_claims={"impersonated_by": {"cp_id": 1, "cp_code": "ADMIN", "name": "Admin"}, "impersonation": True})
    rm_login = jwt.encode({"rm_id": 1, "role": "rm", "iat": int(time.time()), "exp": int(time.time()) + 60}, Config.JWT_SECRET, algorithm="HS256")
    header = lambda t: ({"Authorization": "Bearer " + t}, None)  # noqa: E731  (an impersonation tab, a relay)
    cookie = lambda t: ({}, t)  # noqa: E731  (a signed-in partner's browser)
    assert Config.CP_PARTNER_API is False
    for h, c in (header(session), cookie(session), header(view_as), header(rm_login), cookie(rm_login)):
        for path in ("/api/cp/test-any", "/api/cp/test-staff"):
            r = send(path, h, c)
            assert r.status_code == 401 and r.get_json() == {"error": "Invalid token"}, (path, h, c, r.status_code, r.get_json())
    Config.CP_PARTNER_API = True
    try:
        for h, c in (header(session), cookie(session)):
            r = send("/api/cp/test-any", h, c)
            assert r.status_code == 200 and r.get_json()["user"] == jwt.decode(session, Config.JWT_SECRET, algorithms=["HS256"]), r.get_json()
            r = send("/api/cp/test-staff", h, c)
            assert r.status_code == 403 and r.get_json() == {"error": "Forbidden"}, r.get_json()  # CP's rule: a partner is not staff
        u = send("/api/cp/test-any", *header(view_as)).get_json()["user"]
        assert u["impersonation"] is True and u["cp_id"] == cp["id"] and u["exp"] - u["iat"] == 3600, u
        assert user_of("rm@openhouse.in")[1]["user"]["role"] == "rm"  # our staff token is unchanged by the switch
        # CP's force-logout still ends CP-signed sessions
        one("cp", "UPDATE channel_partners SET force_logout_at = now() + interval '1 minute' WHERE id = %s RETURNING id", (cp["id"],))
        r = send("/api/cp/test-any", *header(session))
        assert r.status_code == 401 and r.get_json() == {"error": "Session ended by admin. Please log in again."}, r.get_json()
    finally:
        Config.CP_PARTNER_API = False


def test_relay_as_partner_needs_switch():
    """require_auth's relay-as-partner path (CP's relay key + X-Broker-Id = a partner's phone) is taken only with CP_PARTNER_API=1;
    otherwise the request has no relay user (no token = CP's 401). The on-behalf relay keeps CP's own gate (RELAY_API_KEY)."""
    throwaway.reset()
    cp = seed("cp", "channel_partners", cp_code="CP0001", name="Partner", phone="9800000001", role="cp", city="Noida")
    seed_rm("rm@openhouse.in", phone="9000000002")
    key = {Config.RELAY_API_KEY_HEADER: "relay-test-key", "X-Broker-Id": "+91 98000 00001"}
    sales = {Config.RELAY_SALES_ID_HEADER: "9700000001"}
    with patch.object(Config, "RELAY_API_KEY", "relay-test-key"):
        assert Config.CP_PARTNER_API is False
        for h in (key, {**key, Config.RELAY_API_KEY_HEADER: "wrong"}, {**key, "X-Broker-Id": "1"}):
            r = send("/api/cp/test-any", h)
            assert (r.status_code, r.get_json()) == (401, {"error": "Missing authentication credentials"}), (h, r.get_json())
        assert send("/api/cp/test-any", {**key, **bearer("rm@openhouse.in")}).get_json()["user"]["role"] == "rm"  # staff: unchanged
        r = send("/api/cp/test-on-behalf", {**key, **sales}, method="post")  # not behind the switch
        assert (r.status_code, r.get_json()) == (200, {"cp_id": cp["id"], "by": "9700000001"}), r.get_json()
        with patch.object(Config, "CP_PARTNER_API", True):
            r = send("/api/cp/test-any", key)
            assert r.status_code == 200 and r.get_json()["user"] == {"cp_id": cp["id"], "cp_code": "CP0001", "phone": "9800000001",
                                                                     "is_admin": False, "role": "cp", "city": "Noida", "_relay": True}
            r = send("/api/cp/test-any", {**key, Config.RELAY_API_KEY_HEADER: "wrong"})
            assert (r.status_code, r.get_json()) == (401, {"error": "Invalid relay API key"})
    assert Config.RELAY_API_KEY is None  # throwaway: unset
    r = send("/api/cp/test-on-behalf", {**key, **sales}, method="post")
    assert (r.status_code, r.get_json()) == (503, {"error": "Relay is not configured"})


# ── CP's origin guard, on CP's paths only ──

def test_origin_guard():
    throwaway.reset()
    seed_rm("rm@openhouse.in", phone="9000000002")
    full("rm@openhouse.in")
    staff, evil = bearer("rm@openhouse.in"), {"Origin": "https://evil.example"}
    for h in (evil, {}, {"Referer": "https://evil.example/x"}):
        r = send("/api/cp/test-acting", {**h, **staff}, cookie="x", method="post")
        assert r.status_code == 403 and r.get_json() == {"error": "Cross-origin request blocked"}, (h, r.get_json())
    for h, c in (({"Origin": Config.FRONTEND_ORIGIN}, "x"), ({"Referer": Config.FRONTEND_ORIGIN + "/cp"}, "x"), (evil, None)):
        assert send("/api/cp/test-acting", {**h, **staff}, cookie=c, method="post").status_code == 200, h
    assert send("/api/cp/test-staff", {**evil, **staff}, cookie="x").status_code == 200  # GETs pass
    assert send("/api/test-not-cp", evil, cookie="x", method="post").status_code == 200  # our paths: not CP's guard


# ── JSON: /api/cp/ = Flask's default (CP's app has no provider of its own) ──

def test_json():
    flask_default = json.loads(DefaultJSONProvider(Flask("plain")).dumps(SAMPLE))
    assert flask_default["at"] == "Mon, 28 Dec 2026 10:30:00 GMT" and flask_default["price"] == "12.50" and flask_default["n"] == "3"
    assert client.get("/api/cp/test-json").get_json() == flask_default
    assert client.get("/api/test-json").get_json() == {"at": "2026-12-28T10:30:00+00:00", "naive": "2026-12-28T10:30:00",
                                                       "day": "2026-12-28", "price": 12.5, "n": 3}
    direct = client.get("/api/direct/test-json").get_json()
    assert direct == {**flask_default, "price": 12.5, "n": 3}, direct


# ── db and config shims ──

def test_db_shim():
    def where(get, put):
        conn = get()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database() AS d, current_setting('transaction_read_only') AS ro")
                return dict(cur.fetchone())
        finally:
            put(conn)

    cp_db.init_pools()  # a no-op: ours are made on first use
    assert where(cp_db.get_app_conn, cp_db.put_app_conn) == {"d": throwaway.LOCAL["cp"].rsplit("/", 1)[1], "ro": "off"}
    assert where(cp_db.get_props_conn, cp_db.put_props_conn) == {"d": throwaway.LOCAL["props"].rsplit("/", 1)[1], "ro": "on"}
    assert where(cp_db.get_inv_conn, cp_db.put_inv_conn) == {"d": throwaway.LOCAL["direct"].rsplit("/", 1)[1], "ro": "off"}  # /sync/collated-data writes inventory
    assert cp_db.properties_configured() and cp_db.inventory_configured()
    assert cp_db.health_check() == {"app": "ok", "properties": "ok", "inventory": "ok"}
    # the real getters (here on the local DB): CP's app pool is read/write, the shared CP pool stays read-only
    real = throwaway._ORIGINAL
    assert where(real["get_cp_app_conn"], lambda c: c.close()) == {"d": throwaway.LOCAL["cp"].rsplit("/", 1)[1], "ro": "off"}
    assert where(real["get_cp_conn"], lambda c: c.close()) == {"d": throwaway.LOCAL["cp"].rsplit("/", 1)[1], "ro": "on"}
    assert where(real["get_cp_app_conn"], lambda c: c.close()) == {"d": throwaway.LOCAL["cp"].rsplit("/", 1)[1], "ro": "off"}


def test_config_names():
    env = {"CP_DB_URL": "cp-db", "DATABASE_URL": "direct-db", "PROPERTIES_DB_URL": "props-db", "CPP_JWT_SECRET": "cp-secret",
           "CPP_FRONTEND_ORIGIN": "https://cp.example", "INVENTORY_DATABASE_URL": "x", "PROPERTIES_DATABASE_URL": "x",
           "JWT_SECRET": "ours", "FRONTEND_ORIGIN": "https://ours.example", "RELAY_API_KEY": "relay", "KALEYRA_SID": "sid"}
    path = Path(__file__).resolve().parents[1] / "cp" / "config.py"

    def load(**extra):
        ns = {}
        with patch.dict("os.environ", {**env, **extra}, clear=True), patch("dotenv.load_dotenv", lambda *a, **k: None):
            exec(compile(path.read_text(), str(path), "exec"), ns)
        return ns["Config"]

    c = load()
    assert (c.DATABASE_URL, c.INVENTORY_DATABASE_URL, c.PROPERTIES_DATABASE_URL, c.JWT_SECRET, c.FRONTEND_ORIGIN) == (
        "cp-db", "direct-db", "props-db", "cp-secret", "https://cp.example")
    assert (c.RELAY_API_KEY, c.KALEYRA_SID) == ("relay", "sid") and c.CP_PARTNER_API is False
    assert load(CP_PARTNER_API="1").CP_PARTNER_API is True and load(CP_PARTNER_API="true").CP_PARTNER_API is False


if __name__ == "__main__":
    test_staff_payload_shapes()
    test_viewer_is_read_only()
    test_no_cp_row_refused()
    test_levels()
    test_admin_with_an_rm_row()
    test_admin_with_an_admin_row()
    test_admin_without_a_row()
    test_partner_token_needs_switch()
    test_relay_as_partner_needs_switch()
    test_origin_guard()
    test_json()
    test_db_shim()
    test_config_names()
    print("ok")
