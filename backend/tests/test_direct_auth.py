"""Self-check for the Direct package's sign-in adapter: the person's level on Direct Inventory (hidden / read / full), Direct's own
roles under it, and who a Supply CRM admin is there, with and without a Direct row (throwaway DB).
Run: python -m backend.tests.test_direct_auth"""
from unittest.mock import patch

from flask import g, jsonify

from backend import config
from backend.app import create_app
from backend.direct.api.auth import require_auth
from backend.services import access, people
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user
from backend.tests.throwaway import bearer, one, seed

throwaway.use()
app = create_app()
NO_ACCESS = (403, {"error": "No Direct Inventory access"})
READ_ONLY = (403, {"error": "READ ONLY FOR YOU AS OF NOW"})
NO_ROW = (403, {"error": "To make changes here, your email needs a row in Direct Inventory"})


@app.get("/api/test-manager-only")
@require_auth("manager")
def manager_only():
    return jsonify({"user": g.user})


client = app.test_client()


def me(email):
    return client.get("/api/direct/auth/me", headers=bearer(email))


def send(method, path, email, body=None):
    r = client.open("/api/direct/" + path, method=method, headers=bearer(email), json=body)
    return r.status_code, r.get_json()


def give(email, level):
    """Direct Inventory = `level` on the Users page (a Forms row)."""
    return seed_forms_user(email, name=email, supplycrm_access={"direct": level} if level else {})


def test_direct_me_shape():
    throwaway.reset()
    d = seed_direct_user("rm@openhouse.in", role="rm", cities=["Noida"], name="Rm One", society=["X"])
    give("rm@openhouse.in", "read")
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


PRESETS = {"presets": [None, None, None]}


def test_levels():
    """Hidden = 403 on everything; read = GET only; full = writes too, and then Direct's own role rules decide. Set by nobody = full for a
    Direct RM, hidden for a Direct manager or admin."""
    throwaway.reset()
    for who, level in (("unset", None), ("nothing", ""), ("read", "read"), ("full", "full")):
        seed_direct_user(f"{who}@openhouse.in", role="rm")
        if level is not None:
            give(f"{who}@openhouse.in", level)
    seed_direct_user("boss@openhouse.in", role="manager"); seed_direct_user("dadmin@openhouse.in", role="admin")
    for who in ("boss", "dadmin", "nothing"):            # nobody has set it, or saved with nothing given
        for method, path, body in (("GET", "auth/me", None), ("GET", "inventory", None), ("PUT", "presets", PRESETS)):
            assert send(method, path, f"{who}@openhouse.in", body) == NO_ACCESS, (who, method, path)
    for who in ("read", "full", "unset"):
        assert send("GET", "inventory", f"{who}@openhouse.in")[0] == 200 and send("GET", "presets", f"{who}@openhouse.in")[0] == 200, who
        assert send("GET", "ai-calls", f"{who}@openhouse.in") == (403, {"error": "forbidden"}), who       # Direct: admins only
    for method, path, body in (("PUT", "presets", PRESETS), ("POST", "users", {"email": "n@openhouse.in", "role": "rm"}), ("DELETE", "inventory/society-fixes/1", None),
                               ("PATCH", "inventory/X", {}), ("POST", "bonvoice/incoming/ack", {})):
        assert send(method, path, "read@openhouse.in", body) == READ_ONLY, (method, path)
    assert one("direct", "SELECT count(*) AS n FROM filter_presets")["n"] == 0
    for who in ("full", "unset"):
        assert send("PUT", "presets", f"{who}@openhouse.in", PRESETS) == (200, {"ok": True}), who
        assert send("POST", "users", f"{who}@openhouse.in", {"email": "n@openhouse.in", "role": "rm"}) == (403, {"error": "forbidden"}), who


def test_no_row_refused():
    """The setting opens nothing without an active Direct row, and no row opens anything once Forms says inactive."""
    throwaway.reset()
    give("norow@openhouse.in", "full")
    give("off@openhouse.in", "full")
    seed_direct_user("off@openhouse.in", role="admin", active=False)
    seed_direct_user("gone@openhouse.in", role="admin")
    seed_forms_user("gone@openhouse.in", active=False, supplycrm_access={"direct": "full"})
    for who in ("norow", "off", "gone", "nobody"):
        email = f"{who}@openhouse.in"
        assert send("GET", "auth/me", email) == send("PUT", "presets", email, PRESETS) == NO_ACCESS, who
        p = people.who(email)
        assert p is None or not [k for k in access.pages(p) if k.startswith("direct_")], who


def test_role_rule_is_directs():
    throwaway.reset()
    for role in ("admin", "manager"):
        seed_direct_user(f"{role}@openhouse.in", role=role)
        give(f"{role}@openhouse.in", "read")
    r = client.get("/api/test-manager-only", headers=bearer("admin@openhouse.in"))
    assert r.status_code == 403 and r.get_json() == {"error": "forbidden"}, (r.status_code, r.get_json())
    assert client.get("/api/test-manager-only", headers=bearer("manager@openhouse.in")).status_code == 200


def test_admin_with_a_row():
    """A Supply CRM admin has Direct's role admin, whatever their row there says, and what they save is that row's."""
    throwaway.reset()
    seed("direct", "oh_id_counter", city_code="N", counter=0, suffix="")
    rm = seed_direct_user("rm@openhouse.in", role="rm", cities=["Noida"])
    for role, flag in (("rm", "is_admin"), ("manager", "is_super")):
        email = f"{role}.boss@openhouse.in"
        row = seed_direct_user(email, role=role, cities=["Gurgaon"], name=role)
        seed_forms_user(email, supplycrm_access={}, **{flag: True})         # a stored map never limits an admin
        assert send("GET", "auth/me", email) == (200, {"user": {"id": row["id"], "email": email, "name": role, "role": "admin", "cities": ["Gurgaon"],
                                                                "society": [], "micro_market": []}})
        code, lead = send("POST", "inventory", email, {"city": "Noida", "society": "Palm Grove", "tower": role, "unit_no": "1", "assigned_rm_id": rm["id"]})
        assert code == 201, lead
        assert lead["oh_id"] in [i["oh_id"] for i in send("GET", "inventory", email)[1]["items"]]     # another RM's lead, in another city
        log = one("direct", "SELECT actor_user_id, actor_email FROM activity_log WHERE entity_id = %s AND action = 'create'", (lead["oh_id"],))
        assert log == {"actor_user_id": row["id"], "actor_email": email}, log
        assert send("GET", "users", email)[0] == 200 and send("POST", "users/recompute-societies", email)[0] == 200                  # admins only in Direct
        assert access.level(people.who(email), "direct_users") == "full"


def test_admin_without_a_row():
    """No active row there: an admin with no id, who sees what an admin sees and may only look. The same answer as access.level."""
    throwaway.reset()
    for who in ("new", "off"):
        seed_forms_user(f"{who}@openhouse.in", name=who, is_admin=True)
    seed_direct_user("off@openhouse.in", role="admin", active=False)
    for who in ("new", "off"):
        email = f"{who}@openhouse.in"
        assert send("GET", "auth/me", email.upper()) == (200, {"user": {"id": None, "email": email, "name": who, "role": "admin", "cities": [], "society": [],
                                                                       "micro_market": []}})
        assert send("GET", "ai-calls", email)[0] == 200                      # admins only in Direct
        for method, path, body in (("PUT", "presets", PRESETS), ("POST", "users", {"email": "n@openhouse.in", "role": "rm"}), ("PATCH", "inventory/X", {})):
            assert send(method, path, email, body) == NO_ROW, (who, method, path)
        assert {v for k, v in access.levels(people.who(email)).items() if k.startswith("direct_")} == {"read"}, who
    assert one("direct", "SELECT count(*) AS n FROM users")["n"] == 1 and one("direct", "SELECT count(*) AS n FROM filter_presets")["n"] == 0


ANY = {"direct_home", "direct_leads", "direct_qualified", "direct_follow_ups", "direct_visits", "direct_pipeline",
       "direct_rejected", "direct_my_report", "direct_profile"}
ADMIN_ONLY = {"direct_track_tasks", "direct_users", "direct_ai_calls"}


def test_pages():
    """With the setting on, Direct's own role picks the pages, as in Direct."""
    throwaway.reset()
    for role in ("rm", "manager", "admin"):
        seed_direct_user(f"{role}@openhouse.in", role=role)
        give(f"{role}@openhouse.in", "read")

    def direct_pages(role):
        return {k for k in access.pages(people.who(f"{role}@openhouse.in")) if k.startswith("direct_")}

    assert direct_pages("rm") == ANY | {"direct_call_log"}, direct_pages("rm")
    assert direct_pages("manager") == ANY | {"direct_call_log", "direct_report"}, direct_pages("manager")
    assert direct_pages("admin") == ANY | ADMIN_ONLY | {"direct_call_log", "direct_report"}, direct_pages("admin")


if __name__ == "__main__":
    test_throwaway_blanks_direct_config()
    test_direct_me_shape()
    test_db_shim_none_when_unset()
    test_token_refused()
    test_levels()
    test_no_row_refused()
    test_role_rule_is_directs()
    test_admin_with_a_row()
    test_admin_without_a_row()
    test_pages()
    throwaway.reset()
    print("ok")
