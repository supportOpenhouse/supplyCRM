"""Self-check for the CP package (Phase 3, Task 1): its sign-in adapter, the partner switch, its db and config shims, the
CP page's access, CP's origin guard and the /api/cp/ JSON (throwaway DB). Run: python -m backend.tests.test_cp_auth"""
import json
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import jwt
from flask import Flask, g, jsonify
from flask.json.provider import DefaultJSONProvider

from backend import config
from backend.app import create_app
from backend.cp import auth as cp_auth
from backend.cp import db as cp_db
from backend.cp.config import Config
from backend.services import access, people
from backend.tests import throwaway
from backend.tests.test_people import seed_cp_admin, seed_direct_user, seed_forms_user, seed_rm
from backend.tests.throwaway import bearer, one, seed

throwaway.use()
throwaway.no_http()
config.MEMBERS_READ_ONLY = ""    # CP's own rules under the view-only switch (that one: test_members_may_only_look)
READ_ONLY = "READ ONLY FOR YOU AS OF NOW"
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
    assert user_of("rm@openhouse.in") == (403, {"error": "No CP Inventory access"})


def test_viewer_is_read_only():
    throwaway.reset()
    seed_rm("viewer@openhouse.in", name="View", phone="9000000003", is_viewer=True, city="Gurgaon")
    seed_rm("rm@openhouse.in", phone="9000000002")
    r = client.post("/api/cp/test-acting", headers=bearer("viewer@openhouse.in"))
    assert r.status_code == 403 and r.get_json() == {"error": "Viewers have read-only access"}, r.get_json()
    assert client.post("/api/cp/test-acting", headers=bearer("rm@openhouse.in")).status_code == 200


def test_no_cp_row_refused():
    throwaway.reset()
    seed_direct_user("drm@openhouse.in", role="rm")
    seed_forms_user("poc@openhouse.in", name="Asha K")
    seed_direct_user("boss@openhouse.in", role="admin")  # our admin: no bypass for CP
    seed_rm("off@openhouse.in", phone="9000000006", is_active=False)
    seed_cp_admin(phone="9000000007", email="nullcp@openhouse.in", active=None)  # CP's login: channel_partners.is_active = TRUE
    seed_cp_admin(phone="9000000008", email="partner@openhouse.in", role="cp")  # a partner is not staff
    for email in ("drm@openhouse.in", "poc@openhouse.in", "boss@openhouse.in", "off@openhouse.in", "nullcp@openhouse.in", "partner@openhouse.in"):
        for path in ("/api/cp/test-staff", "/api/cp/test-any"):
            assert user_of(email, path) == (403, {"error": "No CP Inventory access"}), (email, path, user_of(email, path))
        p = people.who(email)
        assert p is None or (access.can(p, "cp_submissions") is False and "cp_submissions" not in access.pages(p)), email
    assert people.is_admin(people.who("boss@openhouse.in")) and people.cp_user("nullcp@openhouse.in") is None
    # with a CP row our admin is in, with CP's role for that row
    seed_rm("boss@openhouse.in", phone="9000000009")
    assert user_of("boss@openhouse.in")[1]["user"]["role"] == "rm" and access.can(people.who("boss@openhouse.in"), "cp_submissions")
    # no credentials: CP's answer
    r = client.get("/api/cp/test-staff")
    assert r.status_code == 401 and r.get_json() == {"error": "Missing authentication credentials"}, r.get_json()
    # our token, expired or forged: refused
    bad = jwt.encode({"sub": "boss@openhouse.in", "email": "boss@openhouse.in", "exp": 1}, "not-our-secret", algorithm="HS256")
    r = client.get("/api/cp/test-staff", headers={"Authorization": "Bearer " + bad})
    assert r.status_code == 401 and r.get_json() == {"error": "Invalid token"}, r.get_json()


# ── the view-only switch (config.MEMBERS_READ_ONLY) covers our sign-in's CP writes ──

def test_members_may_only_look():
    """While MEMBERS_READ_ONLY is set, a member with a CP staff row (CP rm, manager, viewer or CP admin: none is a Direct admin)
    gets its text on every write and still reads; a Supply CRM admin (a Direct admin) with a CP staff row writes; "" = off.
    CP-signed tokens (partners, behind CP_PARTNER_API) and the relay are CP's own and not under it. (Task 6 fix round 1)"""
    throwaway.reset()
    seed_rm("rm@openhouse.in", phone="9000000002")
    seed_rm("mgr@openhouse.in", name="Mgr", phone="9000000001", is_manager=True)
    seed_rm("viewer@openhouse.in", name="View", phone="9000000003", is_viewer=True)
    seed_cp_admin(phone="9000000004", email="cpadmin@openhouse.in")
    seed_direct_user("cpadmin@openhouse.in", role="rm")                      # a Direct rm too: still a member
    seed_rm("boss@openhouse.in", name="Boss", phone="9000000009")
    seed_direct_user("boss@openhouse.in", role="admin")                      # a Direct admin = a Supply CRM admin
    cp = seed("cp", "channel_partners", cp_code="CP0001", name="Partner", phone="9800000001", role="cp", city="Noida")
    members = ("rm@openhouse.in", "mgr@openhouse.in", "viewer@openhouse.in", "cpadmin@openhouse.in")
    assert people.is_admin(people.who("boss@openhouse.in")) and not any(people.is_admin(people.who(e)) for e in members)
    presets = {"presets": [None, None, None]}
    with patch.object(config, "MEMBERS_READ_ONLY", READ_ONLY):
        for email in members:
            for method, path, body in (("put", "/api/cp/presets", presets), ("post", "/api/cp/test-acting", None),
                                       ("post", "/api/cp/test-any-write", None), ("delete", "/api/cp/admin/submissions/1", None)):
                r = getattr(client, method)(path, headers=bearer(email), json=body)
                assert (r.status_code, r.get_json()) == (403, {"error": READ_ONLY}), (email, method, path, r.status_code, r.get_json())
            r = client.get("/api/cp/presets", headers=bearer(email))
            assert r.status_code == 200 and r.get_json()["presets"] == [None, None, None], (email, r.get_json())
            assert client.get("/api/cp/test-staff", headers=bearer(email)).status_code == 200
        r = client.put("/api/cp/presets", headers=bearer("boss@openhouse.in"), json=presets)
        assert r.status_code == 200 and r.get_json()["presets"] == [None, None, None], r.get_json()
        assert client.post("/api/cp/test-acting", headers=bearer("boss@openhouse.in")).status_code == 200
        # no CP staff row: CP's answer first, as before
        seed_direct_user("drm@openhouse.in", role="rm")
        assert user_of("drm@openhouse.in", "/api/cp/test-any") == (403, {"error": "No CP Inventory access"})
        # a partner's CP-signed token (switch on) is CP's, not ours: its writes are judged by CP's own rules
        with patch.object(Config, "CP_PARTNER_API", True):
            r = send("/api/cp/test-any-write", {"Authorization": "Bearer " + cp_auth.generate_token(cp)}, method="post")
            assert (r.status_code, r.get_json()) == (200, {"ok": True}), r.get_json()
    with patch.object(config, "MEMBERS_READ_ONLY", ""):
        for email in members[:2]:
            r = client.put("/api/cp/presets", headers=bearer(email), json=presets)
            assert r.status_code == 200, (email, r.get_json())
        r = client.post("/api/cp/test-acting", headers=bearer("viewer@openhouse.in"))
        assert r.get_json() == {"error": "Viewers have read-only access"}  # CP's own viewer rule again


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
    assert where(cp_db.get_app_conn, cp_db.put_app_conn) == {"d": "scrm_cp", "ro": "off"}
    assert where(cp_db.get_props_conn, cp_db.put_props_conn) == {"d": "scrm_props", "ro": "on"}
    assert where(cp_db.get_inv_conn, cp_db.put_inv_conn) == {"d": "scrm_direct", "ro": "off"}  # /sync/collated-data writes inventory
    assert cp_db.properties_configured() and cp_db.inventory_configured()
    assert cp_db.health_check() == {"app": "ok", "properties": "ok", "inventory": "ok"}
    # the real getters (here on the local DB): CP's app pool is read/write, the shared CP pool stays read-only
    real = throwaway._ORIGINAL
    assert where(real["get_cp_app_conn"], lambda c: c.close()) == {"d": "scrm_cp", "ro": "off"}
    assert where(real["get_cp_conn"], lambda c: c.close()) == {"d": "scrm_cp", "ro": "on"}
    assert where(real["get_cp_app_conn"], lambda c: c.close()) == {"d": "scrm_cp", "ro": "off"}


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
    test_members_may_only_look()
    test_partner_token_needs_switch()
    test_relay_as_partner_needs_switch()
    test_origin_guard()
    test_json()
    test_db_shim()
    test_config_names()
    print("ok")
