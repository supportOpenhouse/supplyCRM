"""Self-check for the token (email only) and the per-request person read (throwaway DB). Run: python -m backend.tests.test_auth"""
import jwt

from backend import config
from backend.api import auth
from backend.services import access
from backend.app import create_app
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user, seed_rm
from backend.tests.throwaway import one

throwaway.use()
app = create_app()
app.add_url_rule("/t/admin", "t_admin", auth.require_auth("admin")(lambda: "yes"))
client = app.test_client()


def bearer(tok):
    return {"Authorization": "Bearer " + tok}


def deactivate(email):
    conn = throwaway._connect("direct")
    with conn, conn.cursor() as cur:
        cur.execute("UPDATE users SET is_active = FALSE WHERE email = %s", (email,))
    conn.close()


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


def test_me_reads_the_database():
    throwaway.reset()
    d = seed_direct_user("b@openhouse.in", role="admin", cities=["Noida"], name="Bee")
    tok = auth._issue_jwt({"email": "b@openhouse.in", "name": "Old name"})
    user = client.get("/api/auth/me", headers=bearer(tok)).get_json()["user"]
    assert user == {"id": d["id"], "email": "b@openhouse.in", "name": "Bee", "role": "admin", "cities": ["Noida"], "pages": sorted(p for p in access.PAGES if not p.startswith("cp_")), "read_only": ""}, user


def test_member_is_403_on_admin_routes():
    throwaway.reset()
    seed_direct_user("c@openhouse.in", role="rm")
    tok = auth._issue_jwt({"email": "c@openhouse.in", "name": "C"})
    assert client.get("/t/admin", headers=bearer(tok)).status_code == 403
    me = client.get("/api/auth/me", headers=bearer(tok)).get_json()["user"]
    assert me["role"] == "member", me
    seed_forms_user("d@openhouse.in", is_admin=True)  # Forms admin, no Direct row: a member here
    tok = auth._issue_jwt({"email": "d@openhouse.in", "name": "D"})
    assert client.get("/t/admin", headers=bearer(tok)).status_code == 403
    me = client.get("/api/auth/me", headers=bearer(tok)).get_json()["user"]
    assert me["id"] is None and me["role"] == "member", me


NO_ACCESS = "No Supply CRM access for this email. CP staff: ask an admin to add your email to the CP portal."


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
    assert body["user"]["role"] == "member" and "payouts" not in body["user"]["pages"], body  # Forms admin is not a Supply CRM admin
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


if __name__ == "__main__":
    test_token_has_no_role()
    test_deactivated_is_401_at_once()
    test_me_reads_the_database()
    test_member_is_403_on_admin_routes()
    test_unknown_refused()
    test_cp_phone_only_refused()
    test_poc_can_sign_in()
    test_google_login_admin()
    test_dev_login_anyone_active()
    throwaway.reset()
    print("ok")
