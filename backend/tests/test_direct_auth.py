"""Self-check for the Direct package's sign-in adapter and the Direct pages' access (throwaway DB).
Run: python -m backend.tests.test_direct_auth"""
from unittest.mock import patch

from flask import g, jsonify

from backend import config
from backend.app import create_app
from backend.direct.api.auth import require_auth
from backend.services import access, people
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user
from backend.tests.throwaway import bearer

throwaway.use()
ADMINS_ONLY = config.DIRECT_ADMINS_ONLY       # as shipped
config.DIRECT_ADMINS_ONLY = False              # Direct's own roles; test_admins_only turns it on
app = create_app()


@app.get("/api/test-manager-only")
@require_auth("manager")
def manager_only():
    return jsonify({"user": g.user})


client = app.test_client()


def me(email):
    return client.get("/api/direct/auth/me", headers=bearer(email))


def test_direct_me_shape():
    throwaway.reset()
    d = seed_direct_user("rm@openhouse.in", role="rm", cities=["Noida"], name="Rm One", society=["X"])
    r = me("RM@openhouse.in")
    assert r.status_code == 200, (r.status_code, r.get_json())
    assert r.get_json()["user"] == {"id": d["id"], "email": "rm@openhouse.in", "name": "Rm One", "role": "rm",
                                    "cities": ["Noida"], "society": ["X"], "micro_market": []}, r.get_json()


DIRECT_ONLY_SECRETS = ("FORMS_APP_URL", "INTERNAL_API_KEY", "SYNC_TOKEN", "AI_CALLS_TOKEN", "BONVOICE_USERNAME", "BONVOICE_PASSWORD",
                       "BONVOICE_TOKEN", "BONVOICE_DID", "BONVOICE_WEBHOOK_SECRET")


def test_throwaway_blanks_direct_config():
    from backend.direct import config as direct
    throwaway.use()
    # shared names are ours, read when asked for: never a copy of their own that use() could miss
    for n in ("DATABASE_URL", "PROPERTIES_DB_URL", "CP_DB_URL", "MEETINGS_DATABASE_URL", "JWT_SECRET"):
        assert n not in vars(direct) and getattr(direct, n) is getattr(config, n), n
    assert direct.DATABASE_URL == throwaway.LOCAL["direct"], "direct.config still points elsewhere"
    assert direct.PROPERTIES_DB_URL == throwaway.LOCAL["props"] and direct.CP_DB_URL == throwaway.LOCAL["cp"]
    assert direct.MEETINGS_DATABASE_URL == direct.TMD_DATABASE_URL == ""
    # Direct-only names live in direct.config and are blanked there
    set_ = [n for n in DIRECT_ONLY_SECRETS if n not in vars(direct) or getattr(direct, n)]
    assert not set_, set_     # names only: never print the values


def test_db_shim_none_when_unset():
    """As Direct's db.py: no CP / Meetings URL = None (cp_match and the meeting-calls job check for it), never a raise."""
    from backend.direct import db as direct_db
    from backend.direct.services import cp_match
    with patch.object(config, "CP_DB_URL", ""), patch.object(config, "MEETINGS_DATABASE_URL", ""):
        assert direct_db.get_cp_conn() is None and direct_db.get_meetings_conn() is None
        assert cp_match.get_cp_conn is direct_db.get_cp_conn
    conn = direct_db.get_cp_conn()   # set (throwaway CP DB) = a connection
    assert conn is not None
    conn.close()


def test_token_refused():
    r = client.get("/api/direct/auth/me")
    assert r.status_code == 401 and r.get_json() == {"error": "missing bearer token"}, r.get_json()
    r = client.get("/api/direct/auth/me", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401 and r.get_json() == {"error": "invalid token"}, r.get_json()


def test_no_direct_row_refused():
    throwaway.reset()
    seed_forms_user("poc@openhouse.in", name="Asha K")
    r = me("poc@openhouse.in")
    assert r.status_code == 403 and r.get_json() == {"error": "No Direct Inventory access"}, (r.status_code, r.get_json())
    p = people.who("poc@openhouse.in")
    assert access.can(p, "direct_leads") is False
    assert not [k for k in access.pages(p) if k.startswith("direct_")]


def test_inactive_direct_row_refused():
    throwaway.reset()
    seed_direct_user("off@openhouse.in", role="admin", active=False)
    r = me("off@openhouse.in")
    assert r.status_code == 403 and r.get_json() == {"error": "No Direct Inventory access"}, (r.status_code, r.get_json())


def test_role_rule_is_directs():
    throwaway.reset()
    seed_direct_user("ad@openhouse.in", role="admin")
    seed_direct_user("mgr@openhouse.in", role="manager")
    r = client.get("/api/test-manager-only", headers=bearer("ad@openhouse.in"))
    assert r.status_code == 403 and r.get_json() == {"error": "forbidden"}, (r.status_code, r.get_json())
    assert client.get("/api/test-manager-only", headers=bearer("mgr@openhouse.in")).status_code == 200


ANY = {"direct_home", "direct_leads", "direct_qualified", "direct_follow_ups", "direct_visits", "direct_pipeline",
       "direct_rejected", "direct_my_report", "direct_profile"}
ADMIN_ONLY = {"direct_track_tasks", "direct_users", "direct_ai_calls"}


def test_pages():
    throwaway.reset()
    for role in ("rm", "manager", "admin"):
        seed_direct_user(f"{role}@openhouse.in", role=role)

    def direct_pages(role):
        return {k for k in access.pages(people.who(f"{role}@openhouse.in")) if k.startswith("direct_")}

    assert direct_pages("rm") == ANY | {"direct_call_log"}, direct_pages("rm")
    assert direct_pages("manager") == ANY | {"direct_call_log", "direct_report"}, direct_pages("manager")
    assert direct_pages("admin") == ANY | ADMIN_ONLY | {"direct_call_log", "direct_report"}, direct_pages("admin")


def test_admins_only():
    """As shipped: RMs and managers get no Direct page and no Direct API; admins get both, and our own pages are unchanged."""
    assert ADMINS_ONLY is True
    throwaway.reset()
    for role in ("rm", "manager", "admin"):
        seed_direct_user(f"{role}@openhouse.in", role=role)
    pages = lambda role: set(access.pages(people.who(f"{role}@openhouse.in")))
    before = {role: pages(role) for role in ("rm", "manager", "admin")}
    with patch.object(config, "DIRECT_ADMINS_ONLY", True):
        for role in ("rm", "manager"):
            assert pages(role) == {k for k in before[role] if not k.startswith("direct_")} != before[role], pages(role)
            r = me(f"{role}@openhouse.in")
            assert r.status_code == 403 and r.get_json() == {"error": "No Direct Inventory access"}, (r.status_code, r.get_json())
        assert pages("admin") == before["admin"] and me("admin@openhouse.in").status_code == 200


if __name__ == "__main__":
    test_throwaway_blanks_direct_config()
    test_direct_me_shape()
    test_db_shim_none_when_unset()
    test_token_refused()
    test_no_direct_row_refused()
    test_inactive_direct_row_refused()
    test_role_rule_is_directs()
    test_pages()
    test_admins_only()
    throwaway.reset()
    print("ok")
