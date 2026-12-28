"""Self-check for the token (email only) and the per-request person read (throwaway DB). Run: python -m backend.tests.test_auth"""
import jwt

from backend import config
from backend.api import auth
from backend.services import access, people
from backend.app import create_app
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user, seed_rm
from backend.tests.throwaway import one

throwaway.use()
app = create_app()
app.add_url_rule("/t/admin", "t_admin", auth.require_auth("admin")(lambda: "yes"))
app.add_url_rule("/t/write", "t_write", auth.require_auth()(lambda: "wrote"), methods=["POST"])
app.add_url_rule("/t/page", "t_page", auth.require_page("units")(lambda: "page"), methods=["GET", "POST"])
client = app.test_client()


def bearer(tok):
    return {"Authorization": "Bearer " + tok}


def deactivate(email, db="direct"):
    assert one(db, "UPDATE users SET is_active = FALSE WHERE email = %s RETURNING id", (email,))


def google_as(email):
    """POST /api/auth/google with Google's check replaced by a fixed answer."""
    real = auth.id_token.verify_oauth2_token
    auth.id_token.verify_oauth2_token = lambda *a: {"email": email, "email_verified": True}
    old_cid, config.GOOGLE_OAUTH_CLIENT_ID = config.GOOGLE_OAUTH_CLIENT_ID, "test-client"
    try:
        return client.post("/api/auth/google", json={"id_token": "x"}, headers={"User-Agent": "t"})
    finally:
        auth.id_token.verify_oauth2_token, config.GOOGLE_OAUTH_CLIENT_ID = real, old_cid


def test_token_has_no_role():
    tok = auth._issue_jwt({"email": "A@openhouse.in", "name": "A"})
    payload = jwt.decode(tok, config.JWT_SECRET, algorithms=["HS256"])
    assert set(payload) == {"sub", "email", "name", "exp"}, payload
    assert payload["sub"] == payload["email"] == "a@openhouse.in"


def test_deactivated_is_401_at_once():
    throwaway.reset()
    seed_direct_user("a@openhouse.in", role="admin")
    tok = auth._issue_jwt({"email": "a@openhouse.in", "name": "A"})
    assert client.get("/api/auth/me", headers=bearer(tok)).status_code == 200
    deactivate("a@openhouse.in")
    r = client.get("/api/auth/me", headers=bearer(tok))
    assert r.status_code == 401 and r.get_json()["error"], r.get_json()


def test_levels_are_enforced_per_request():
    """read: GET only. full: writes too. A map cut between two requests is a 403 at once, a deactivation a 401 (Review Focus 5)."""
    throwaway.reset()
    seed_forms_user("r@openhouse.in", supplycrm_access={"tracker": "read"})
    seed_forms_user("f@openhouse.in", supplycrm_access={"tracker": "full"})
    seed_direct_user("f@openhouse.in", role="admin")                           # doesn't keep them in once Forms is off
    R, F = (bearer(auth._issue_jwt({"email": f"{k}@openhouse.in", "name": "x"})) for k in "rf")
    ask = lambda method, h: (lambda r: (r.status_code, (r.get_json(silent=True) or {}).get("error")))(client.open("/t/page", method=method, headers=h))
    assert ask("GET", R) == (200, None) and ask("POST", R) == (403, config.READ_ONLY_TEXT), ask("POST", R)
    assert ask("GET", F) == (200, None) == ask("POST", F)
    one("props", "UPDATE users SET supplycrm_access = '{}' WHERE email = 'f@openhouse.in' RETURNING id")
    for method in ("GET", "POST"):
        assert ask(method, F) == (403, "You don't have access to this page"), ask(method, F)
    assert client.get("/api/auth/me", headers=F).get_json()["user"]["access"] == {"home": "read"}     # still signed in
    deactivate("f@openhouse.in", "props")
    assert ask("GET", F)[0] == 401 == client.get("/api/auth/me", headers=F).status_code


def test_me_reads_the_database():
    throwaway.reset()
    d = seed_direct_user("b@openhouse.in", role="rm", cities=["Noida"], name="Bee")
    seed_forms_user("b@openhouse.in", name="Forms name", is_admin=True)
    everything = {**{p: "full" for p in access.PAGES}, "home": "read", "users": "read", "cp_submissions": "read",    # no CP row: look only
                  **{p: "read" for p in access.FORMS}}      # the forms haven't opened here yet
    tok = auth._issue_jwt({"email": "b@openhouse.in", "name": "Old name"})
    user = client.get("/api/auth/me", headers=bearer(tok)).get_json()["user"]
    assert user == {"id": d["id"], "email": "b@openhouse.in", "name": "Bee", "role": "admin", "cities": ["Noida"], "pages": sorted(access.PAGES), "access": everything, "read_only": config.READ_ONLY_TEXT, "super_admin": False, "viewing_as": False, "token_approver": False}, user


def test_member_is_403_on_admin_routes():
    throwaway.reset()
    seed_direct_user("c@openhouse.in", role="rm")
    tok = auth._issue_jwt({"email": "c@openhouse.in", "name": "C"})
    assert client.get("/t/admin", headers=bearer(tok)).status_code == 403
    me = client.get("/api/auth/me", headers=bearer(tok)).get_json()["user"]
    assert me["role"] == "member", me
    seed_direct_user("e@openhouse.in", role="admin")  # a Direct admin who isn't a Forms admin: a member here
    tok = auth._issue_jwt({"email": "e@openhouse.in", "name": "E"})
    assert client.get("/t/admin", headers=bearer(tok)).status_code == 403
    seed_forms_user("d@openhouse.in", is_admin=True)  # Forms admin, no Direct row: an admin here
    tok = auth._issue_jwt({"email": "d@openhouse.in", "name": "D"})
    assert client.get("/t/admin", headers=bearer(tok)).status_code == 200
    me = client.get("/api/auth/me", headers=bearer(tok)).get_json()["user"]
    assert me["id"] is None and me["role"] == "admin", me


NO_ACCESS = "No Supply CRM access for this email. Ask an admin to add you, or to switch you back on, on the Users page."


def test_unknown_refused():
    throwaway.reset()
    r = google_as("nobody@openhouse.in")
    assert r.status_code == 403 and r.get_json()["error"] == NO_ACCESS, r.get_json()


def test_cp_phone_only_refused():
    throwaway.reset()
    seed_rm(None, phone="9222222222")  # a CP row with a phone and no email
    r = google_as("someone@openhouse.in")
    assert r.status_code == 403 and r.get_json()["error"] == NO_ACCESS, r.get_json()


def test_poc_can_sign_in():
    throwaway.reset()
    seed_forms_user("poc@openhouse.in", name="Poc")
    r = google_as("poc@openhouse.in")
    assert r.status_code == 200, r.get_json()
    tok = r.get_json()["token"]
    pages = client.get("/api/auth/me", headers=bearer(tok)).get_json()["user"]["pages"]
    assert "home" in pages and "payouts" not in pages, pages
    seed_direct_user("rm@openhouse.in", role="rm")
    assert google_as("rm@openhouse.in").status_code == 200


def test_google_login_admin():
    throwaway.reset()
    seed_forms_user("fa@openhouse.in", name="Forms Admin", is_admin=True)
    r = google_as("FA@openhouse.in")
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["user"]["role"] == "admin" and body["user"]["access"]["payouts"] == "full", body
    assert client.get("/api/auth/me", headers=bearer(body["token"])).status_code == 200
    row = one("direct", "SELECT actor_user_id, actor_email, entity_id FROM activity_log WHERE action = 'login'")
    assert row == {"actor_user_id": None, "actor_email": "fa@openhouse.in", "entity_id": "fa@openhouse.in"}, row


def test_dev_login_anyone_active():
    throwaway.reset()
    seed_direct_user("rm@openhouse.in", role="rm")
    d = seed_direct_user("ad@openhouse.in", role="admin")
    old, config.DEV_LOGIN_EMAIL = config.DEV_LOGIN_EMAIL, "rm@openhouse.in"
    try:
        assert client.post("/api/auth/dev-login").status_code == 200
        config.DEV_LOGIN_EMAIL = "nobody@openhouse.in"
        assert client.post("/api/auth/dev-login").status_code == 403
        config.DEV_LOGIN_EMAIL = "ad@openhouse.in"
        r = client.post("/api/auth/dev-login")
        assert r.status_code == 200 and r.get_json()["user"]["id"] == d["id"], r.get_json()
    finally:
        config.DEV_LOGIN_EMAIL = old


def test_view_as():
    """A super admin (config.SUPER_ADMINS) may be anyone, read only, in our app, Direct's and CP's. Nobody else may."""
    throwaway.reset()
    sup, adm, rm = "sahaj.dureja@openhouse.in", "adm@openhouse.in", "rita@openhouse.in"
    assert sup in config.SUPER_ADMINS and adm not in config.SUPER_ADMINS
    for e, n in ((sup, "Sahaj"), (adm, "Adm")):
        seed_direct_user(e, role="admin", name=n)
        seed_forms_user(e, name=n, is_admin=True)
    seed_rm(rm, name="Rita")
    S = bearer(auth._issue_jwt({"email": sup, "name": "S"}))
    V = {**S, "X-View-As": rm}

    me = client.get("/api/auth/me", headers=S).get_json()["user"]
    assert me["super_admin"] and not me["viewing_as"] and me["read_only"] == config.READ_ONLY_TEXT and me["access"]["users"] == "full", me
    me = client.get("/api/auth/me", headers=V).get_json()["user"]
    assert me["email"] == rm and me["role"] == "member" and me["viewing_as"] and me["super_admin"], me
    assert me["read_only"] == config.VIEWING_READ_ONLY and me["pages"] == access.pages(people.who(rm)) and "cp_submissions" in me["pages"], me
    assert me["access"] == access.levels(people.who(rm)), me
    r = client.get("/api/cp/me", headers=V)
    assert r.status_code == 200 and r.get_json()["user"]["role"] == "rm", r.get_json()
    for method, url in [("POST", "/t/write"), ("PUT", "/api/cp/presets"), ("POST", "/api/direct/bonvoice/incoming/ack")]:
        r = client.open(url, method=method, headers=V, json={})
        assert r.status_code == 403 and r.get_json()["error"] == config.VIEWING_READ_ONLY, (url, r.status_code, r.get_json())
    assert client.post("/t/write", headers=S).status_code == 200            # no header = the super admin's own writes
    assert client.get("/api/direct/auth/me", headers=V).status_code == 403  # Rita has no Direct row: refused, as for her

    r = client.get("/api/auth/me", headers={**S, "X-View-As": "nobody@openhouse.in"})
    assert r.status_code == 403, r.status_code                               # not 401: the super admin's session stays
    A = {**bearer(auth._issue_jwt({"email": adm, "name": "A"})), "X-View-As": rm}
    for url in ("/api/auth/me", "/api/cp/me", "/api/direct/auth/me"):
        assert client.get(url, headers=A).status_code == 403, url           # an admin who isn't super can't

    ppl = client.get("/api/auth/people", headers=V).get_json()["people"]     # the list answers while viewing too
    assert {p["email"] for p in ppl} >= {sup, adm, rm} and next(p for p in ppl if p["email"] == rm)["apps"] == ["CP rm"], ppl
    assert client.get("/api/auth/people", headers=bearer(auth._issue_jwt({"email": adm, "name": "A"}))).status_code == 403


if __name__ == "__main__":
    test_token_has_no_role()
    test_deactivated_is_401_at_once()
    test_levels_are_enforced_per_request()
    test_me_reads_the_database()
    test_member_is_403_on_admin_routes()
    test_unknown_refused()
    test_cp_phone_only_refused()
    test_poc_can_sign_in()
    test_google_login_admin()
    test_dev_login_anyone_active()
    throwaway.no_http()
    test_view_as()
    throwaway.reset()
    print("ok")
