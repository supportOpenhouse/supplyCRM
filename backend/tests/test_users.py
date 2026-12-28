"""Self-check for the Users page's API (services/users.py, api/users.py) on the throwaway DB. Run: python -m backend.tests.test_users"""
import inspect
import re
from threading import Barrier, Thread

from psycopg2.errors import UndefinedColumn
from psycopg2.extras import Json

from backend import config, writes
from backend.api import users as users_api
from backend.app import create_app
from backend.services import access, logs, people, users
from backend.tests import throwaway
from backend.tests.test_people import seed_cp_admin, seed_direct_user, seed_forms_user, seed_rm
from backend.tests.throwaway import bearer, one, rows, seed

throwaway.use()
app = create_app()
client = app.test_client()
BOSS = "boss@openhouse.in"
CHANGED = "Someone has just changed this person. Reload to see it"


def setup():
    """boss = a Forms super user (may save), adm = an admin, lead / top = managers, ravi and sita = RMs, gone = left. {key: id}"""
    throwaway.reset()
    mk = lambda key, name, **kw: (key, seed_forms_user(f"{key}@openhouse.in", name=name, **kw)["id"])
    return dict([
        mk("boss", "Boss B", is_admin=True, is_super=True),
        mk("adm", "Adm A", is_admin=True, phone="9810000009"),
        mk("lead", "Lead L", is_manager=True, managed_team=Json(["Ghost One", " Ravi R ", "Ghost Two"])),
        mk("top", "Top T", is_top_manager=True, managed_team=Json([])),
        mk("ravi", "Ravi R", phone="9810000001", allowed_forms=["visit", "admin_p", "token-deal", "cp-bill"], can_visit=True),
        mk("sita", "Sita S", supplycrm_access={"tracker": "full", "logs": "read"}),
        mk("gone", "Gone G", active=False, is_manager=True, managed_team=Json(["Sita S"])),
    ])


def get(email=BOSS):
    r = client.get("/api/users", headers=bearer(email))
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def person(user_id):
    return next(p for p in get()["people"] if p["id"] == user_id)


def save(user_id, changes, seen=None, by=BOSS):
    """PATCH with what the page would send: seen = what the list shows now, unless given."""
    if seen is None:
        shown = person(user_id)
        seen = {f: shown.get(f) for f in changes}
    r = client.patch(f"/api/users/{user_id}", json={"changes": changes, "seen": seen}, headers=bearer(by))
    return r.status_code, r.get_json()


def saved(user_id, changes, **kw):
    code, got = save(user_id, changes, **kw)
    assert code == 200, (changes, code, got)
    assert got == person(user_id), got                          # the answer is the person as the list has them
    return got


def written():
    """Everything a save can have touched."""
    return rows("props", "SELECT * FROM users ORDER BY id"), rows("props", "SELECT * FROM activity_logs ORDER BY id")


def refused(user_id, code, changes, text=None, **kw):
    """Refused with `code` and a text, and nothing written."""
    before = written()
    got, body = save(user_id, changes, **kw)
    assert got == code and set(body) == {"error"} and (text is None or text in body["error"]), (changes, got, body)
    assert written() == before, changes


def post(code=200, by=BOSS, **body):
    r = client.post("/api/users", json=body, headers=bearer(by))
    assert r.status_code == code, (body, r.status_code, r.get_json())
    return r.get_json()


def row(user_id):
    return dict(one("props", "SELECT * FROM users WHERE id = %s", (user_id,)))


def team(user_id):
    return row(user_id)["managed_team"]


def log():
    """The one log row there is."""
    found = rows("props", "SELECT uid, action, category, actor_email, actor_name, dashboard, details FROM activity_logs")
    assert len(found) == 1, found
    return found[0]


# ── reading ──────────────────────────────────────────────────────────

def test_the_list():
    ids = setup()
    seed_direct_user("ravi@openhouse.in"); seed_direct_user("sita@openhouse.in", active=False)
    seed_rm("Sita@openhouse.in", name="S", phone="1", is_active=None)               # NULL is active for a CP rm, not for a CP admin
    seed_cp_admin("9000000001", email="adm@openhouse.in"); seed_cp_admin("9000000002", email="ravi@openhouse.in", active=None)
    seed_cp_admin("9000000003", email="lead@openhouse.in", role="cp")               # a partner isn't staff
    d = get()
    assert set(d) == {"people", "settings", "forms", "defaults", "can_save"} and d["can_save"] is True
    assert [p["name"] for p in d["people"]] == ["Adm A", "Boss B", "Gone G", "Lead L", "Ravi R", "Sita S", "Top T"], d["people"]
    by = {p["id"]: p for p in d["people"]}
    assert by[ids["ravi"]] == {
        "id": ids["ravi"], "name": "Ravi R", "email": "ravi@openhouse.in", "phone": "9810000001", "role": "rm", "is_super": False, "is_active": True,
        "allowed_forms": ["visit", "admin_p", "token-deal", "cp-bill"], "can_assign": False, "can_visit": True, "managers": [ids["lead"]], "team": [],
        "can_lead": False, "access": None, "levels": {"tracker": "full", "direct": "full", "cp": "read", "forms": "full"}, "no_row": ["cp"],        # an RM in Direct too
        "defaults": {"rm": {"tracker": "full", "direct": "full", "cp": "read"}, **dict.fromkeys(("manager", "top_manager"), {"tracker": "read", "direct": "full", "cp": "read"})}}, by[ids["ravi"]]
    assert d["defaults"] == {"rm": {"tracker": "full", "cp": "read"}, **dict.fromkeys(("manager", "top_manager"), {"tracker": "read", "cp": "read"})}      # someone new
    for p in d["people"]:                                                                                   # what the page says is what they get
        if p["is_active"]:
            assert p["levels"] == {k: at for k in access.SETTINGS if (at := access.granted(people.who(p["email"]), k))}, p
    of = lambda f: {k: by[i][f] for k, i in ids.items()}
    assert of("role") == {"boss": "admin", "adm": "admin", "lead": "manager", "top": "top_manager", "ravi": "rm", "sita": "rm", "gone": "manager"}
    assert of("managers") == {**dict.fromkeys(ids, []), "ravi": [ids["lead"]], "sita": [ids["gone"]]}        # Gone can't lead any more, and is still told
    assert by[ids["lead"]]["team"] == ["Ghost One", "Ravi R", "Ghost Two"] and by[ids["boss"]]["phone"] == "" and by[ids["boss"]]["allowed_forms"] == []
    assert of("no_row") == {"boss": ["direct", "cp"], "adm": ["direct"], "lead": ["direct", "cp"], "top": ["direct", "cp"], "ravi": ["cp"], "sita": ["direct"], "gone": ["direct", "cp"]}
    for p in d["people"]:                                                                                   # the rows they would be signed in with
        assert p["no_row"] == [k for k, find in (("direct", people.direct_user), ("cp", people.cp_user)) if not find(p["email"])], p
    everything = dict.fromkeys(access.SETTINGS, "full")
    assert by[ids["adm"]]["levels"] == by[ids["boss"]]["levels"] == everything
    assert by[ids["sita"]]["access"] == {"tracker": "full", "logs": "read"} and by[ids["sita"]]["levels"] == {"tracker": "full", "logs": "read", "forms": "full"}
    assert by[ids["gone"]]["levels"] == {"tracker": "read", "cp": "read", "forms": "full"}                                   # what they'd have if active
    assert d["settings"] == [{"key": k, "label": s["label"], "max": s["max"]} for k, s in access.SETTINGS.items()] and {"key": "match_review", "label": "Match review", "max": "read"} in d["settings"]
    assert [(f["key"], f["label"]) for f in d["forms"]] == [("visit", "Audit"), ("token-request", "Token Req"),
                                                            ("ama-details", "Co-owner & Loan"), ("final", "Key Handover")]


def test_roles_and_who_can_lead():
    setup()
    r = dict(is_active=True, is_admin=False, is_super=False, is_top_manager=False, is_manager=False, managed_team=[])
    of = lambda **kw: users.role({**r, **kw})
    assert [of(), of(is_manager=True), of(is_manager=True, is_top_manager=True), of(is_manager=True, is_admin=True), of(is_super=True), of(is_manager=None)] == \
        ["rm", "manager", "top_manager", "admin", "admin", "rm"]
    can = lambda **kw: users.can_lead({**r, **kw})
    assert can(is_manager=True) and can(is_top_manager=True) and can(is_admin=True, managed_team=["A"]) and can(is_super=True, managed_team=["A"])
    assert not (can() or can(managed_team=["A"]) or can(is_admin=True) or can(is_admin=True, managed_team=[" ", None]) or can(is_manager=True, is_active=False)
                or can(is_manager=True, is_active=None))
    # whoever can lead is who has a team that counts (access.forms_team), for everyone active
    for i, kw in enumerate((dict(), dict(is_manager=True), dict(is_top_manager=True), dict(is_admin=True), dict(is_super=True))):
        e = f"t{i}@openhouse.in"
        seed_forms_user(e, name=f"T{i}", managed_team=Json(["Ravi R"]), **kw)
        assert bool(access.forms_team(people.who(e))) == next(p for p in get()["people"] if p["email"] == e)["can_lead"], kw


def test_who_may():
    """Admins look, super users save, nobody else opens it. While viewing as someone nothing can be saved."""
    ids = setup()
    seed_forms_user("full@openhouse.in", name="Full F", is_manager=True, supplycrm_access=dict.fromkeys(access.SETTINGS, "full"))
    sup = next(iter(config.SUPER_ADMINS))
    seed_forms_user(sup, name="Sup", is_admin=True)             # not a super user in Forms, but in config
    change = {"changes": {"can_assign": True}, "seen": {"can_assign": False}}
    for who, look, act, text in (("adm", 200, 403, config.READ_ONLY_TEXT), ("lead", 403, 403, None), ("ravi", 403, 403, None), ("full", 403, 403, None)):
        h = bearer(f"{who}@openhouse.in")
        r = client.get("/api/users", headers=h)
        assert r.status_code == look and (look == 403 or r.get_json()["can_save"] is False), (who, r.get_json())
        for r in (client.patch(f"/api/users/{ids['ravi']}", json=change, headers=h), client.post("/api/users", json={"email": "n@openhouse.in", "name": "N"}, headers=h)):
            assert r.status_code == act and (text is None or r.get_json()["error"] == text), (who, r.get_json())
    assert not row(ids["ravi"])["can_assign"] and not one("props", "SELECT 1 FROM users WHERE email = 'n@openhouse.in'")
    assert get(sup)["can_save"] is True and save(ids["ravi"], {"can_assign": True}, by=sup)[0] == 200
    as_boss = {**bearer(sup), "X-View-As": BOSS}
    assert client.get("/api/users", headers=as_boss).get_json()["can_save"] is False
    assert client.patch(f"/api/users/{ids['ravi']}", json=change, headers=as_boss).status_code == 403


def test_mail_tokens_never_leave():
    ids = setup()
    one("props", "UPDATE users SET google_access_token = 'sekret', google_refresh_token = 'sekret' RETURNING id")
    for module in (users, users_api):
        assert not re.search(r"google|(select|returning)\s+(\w+\.)?\*", inspect.getsource(module), re.I), module
    everything = get()
    assert not any(k.startswith("google") for p in everything["people"] for k in p)
    answers = [everything, saved(ids["ravi"], {"name": "Ravi Rao", "managers": [ids["top"]]}), post(email="new@openhouse.in", name="New N"), post(email="gone@openhouse.in", name="Gone G"),
               rows("props", "SELECT details::text FROM activity_logs")]
    assert "sekret" not in repr(answers) and "google" not in repr(answers)
    assert row(ids["ravi"])["google_refresh_token"] == "sekret"          # Forms and Transaction Management still send mail with it


# ── saving one field ─────────────────────────────────────────────────

def test_only_what_changed_is_written():
    ids = setup()
    before = {i: row(i) for i in ids.values()}
    p = saved(ids["ravi"], {"can_assign": True, "can_visit": False, "phone": "9810000002"})
    assert (p["can_assign"], p["can_visit"], p["phone"]) == (True, False, "9810000002")
    before[ids["ravi"]].update(can_assign=True, can_visit=False, phone="9810000002")
    assert {i: row(i) for i in ids.values()} == before
    assert saved(ids["ravi"], {"is_active": False})["is_active"] is False and people.who("ravi@openhouse.in") is None
    assert saved(ids["ravi"], {"is_active": True})["is_active"] is True and people.who("ravi@openhouse.in")


def test_phone():
    ids = setup()
    for typed, want in (("+91 98100-00002", "9810000002"), ("09810000003", "9810000003"), ("9198100000", "9198100000"), ("  ", ""), ("9810000004", "9810000004"), (None, "")):
        assert saved(ids["ravi"], {"phone": typed})["phone"] == want, typed
        assert row(ids["ravi"])["phone"] == (want or None)           # empty = NULL, as Forms stores it
    for typed in ("98100", "919810000001234", "981000000123", "abc", 9810000001, ["9810000001"]):
        refused(ids["ravi"], 400, {"phone": typed}, "phone" if not isinstance(typed, str) else "10 digits")


def test_role():
    """A new role = all three flags. The same role = none of them, so an admin who is a manager too stays both."""
    ids = setup()
    flags = lambda i: tuple(row(i)[f] for f in ("is_admin", "is_top_manager", "is_manager"))
    for role, want in (("manager", (False, False, True)), ("top_manager", (False, True, False)), ("admin", (True, False, False)), ("rm", (False, False, False))):
        assert saved(ids["ravi"], {"role": role})["role"] == role and flags(ids["ravi"]) == want, role
        assert row(ids["ravi"])["is_super"] is False
    both = seed_forms_user("both@openhouse.in", name="Both", is_admin=True, is_manager=True, is_top_manager=True)["id"]
    assert saved(both, {"phone": "9810000005", "role": "admin"})["role"] == "admin" and flags(both) == (True, True, True)
    assert saved(both, {"role": "manager"})["role"] == "manager" and flags(both) == (False, False, True)
    for bad in ("Admin", "", None, ["rm"], "super"):
        refused(ids["ravi"], 400, {"role": bad}, "role")


def test_super_user():
    """is_super is its own field: the role's flags don't move with it, and it makes an admin. So a super user can't be made anything less."""
    ids = setup()
    p = saved(ids["lead"], {"is_super": True})
    assert (p["role"], p["is_super"]) == ("admin", True) and row(ids["lead"])["is_manager"] and not row(ids["lead"])["is_admin"]
    refused(ids["lead"], 400, {"role": "rm"}, "Turn Super user off too")
    assert saved(ids["lead"], {"is_super": False})["role"] == "manager"                 # back to what they were
    saved(ids["adm"], {"is_super": True})
    p = saved(ids["adm"], {"is_super": False, "role": "rm", "access": {"tracker": "full"}})             # no admin any more: access can be set at once
    assert (p["role"], p["is_super"], p["access"]) == ("rm", False, {"tracker": "full"})
    assert people.who("adm@openhouse.in")["forms"]["is_admin"] is False
    # a super user without the admin flag: without Super user they are what their flags say, unless Admin is asked for in the same save
    only = [seed_forms_user(f"only{i}@openhouse.in", name=f"Only {i}", is_super=True)["id"] for i in range(3)]
    assert person(only[0])["role"] == "admin" and saved(only[0], {"is_super": False})["role"] == "rm"
    assert saved(only[1], {"is_super": False, "role": "rm"})["role"] == "rm"
    assert saved(only[2], {"is_super": False, "role": "admin"})["role"] == "admin" and row(only[2])["is_admin"] is True


def test_allowed_forms():
    """Forms that are closed now survive every save but "all forms"; the page may send them back or leave them out."""
    ids = setup()
    of = lambda new, **kw: set(saved(ids["ravi"], {"allowed_forms": new}, **kw)["allowed_forms"])
    assert of(["visit", "final"]) == {"visit", "final", "admin_p", "token-deal", "cp-bill"}                                        # left out
    assert of(["visit", "token-deal", "cp-bill"]) == {"visit", "admin_p", "token-deal", "cp-bill"}                                 # sent back
    assert of(["token-request"], seen={"allowed_forms": ["visit"]}) == {"token-request", "admin_p", "token-deal", "cp-bill"}                 # not shown either
    assert of([]) == {"admin_p", "token-deal", "cp-bill"}
    assert row(ids["ravi"])["allowed_forms"] == ["admin_p", "token-deal", "cp-bill"]
    assert of(["*", "visit"]) == {"*"} and row(ids["ravi"])["allowed_forms"] == ["*"]                                   # as Forms' own editor stores it
    assert of(["visit"]) == {"visit"}                                                                                   # and * can be taken away again
    for bad in (["nope"], ["token-deal"], "visit", None, [1], [["visit"]]):
        refused(ids["ravi"], 400, {"allowed_forms": bad}, "orm")
    one("props", "UPDATE users SET allowed_forms = NULL WHERE id = %s RETURNING id", (ids["ravi"],))
    assert of(["visit"], seen={"allowed_forms": []}) == {"visit"}


def test_access():
    ids = setup()
    p = saved(ids["ravi"], {"access": {"tracker": "full", "match_review": "read", "logs": "full"}})
    assert {**p["access"], "forms": "full"} == p["levels"] and p["access"] == {"tracker": "full", "match_review": "read", "logs": "full"} == row(ids["ravi"])["supplycrm_access"]
    assert access.levels(people.who("ravi@openhouse.in"))["units"] == "full"
    assert saved(ids["ravi"], {"access": {"approvals": "read", "forms": ""}})["levels"] == {"approvals": "read"}                     # the whole map: the rest is hidden
    p = saved(ids["ravi"], {"access": {}})
    assert p["access"] == {} and p["levels"] == {"forms": "full"}                                                                      # nothing given, not the defaults
    for bad in ({"team": "full"}, {"match_review": "full"}, {"tracker": "hidden"}, {"tracker": None}, {"tracker": ["full"]}, {"users": "read"}, {"units": "read"}, {"home": "read"},
                None, [], "full"):
        refused(ids["ravi"], 400, {"access": bad})
    refused(ids["ravi"], 400, {"access": {"match_review": "full"}}, "Match review can only be given Read")
    refused(ids["adm"], 400, {"access": {"tracker": "read"}}, "An admin has everything")
    refused(ids["ravi"], 400, {"role": "admin", "access": {"tracker": "read"}}, "An admin has everything")
    saved(ids["ravi"], {"role": "admin"})
    assert row(ids["ravi"])["supplycrm_access"] == {}                                                                   # kept for when they aren't one any more


# ── names and teams ──────────────────────────────────────────────────

def test_name():
    ids = setup()
    assert saved(ids["ravi"], {"name": "  Ravi   Kumar  "})["name"] == "Ravi Kumar" == row(ids["ravi"])["name"]
    for bad in ("", "   ", None, 5, ["x"]):
        refused(ids["ravi"], 400, {"name": bad}, "Name is required")
    for taken in ("Sita S", "sita s", " SITA  S "):
        refused(ids["ravi"], 409, {"name": taken}, "sita@openhouse.in")
    refused(ids["gone"], 409, {"name": "Sita S"})                                                                       # whoever takes it
    assert saved(ids["ravi"], {"name": "Gone G"})["name"] == "Gone G"                                                   # a leaver's name is free
    refused(ids["gone"], 409, {"is_active": True}, "ravi@openhouse.in")                                                 # until they come back
    assert saved(ids["ravi"], {"name": "GONE g"})["name"] == "GONE g"                                                   # their own name in another case


def test_a_rename_follows_in_every_team():
    ids = setup()
    one("props", "UPDATE users SET managed_team = %s WHERE id = %s RETURNING id", (Json(["ravi r", "Sita S"]), ids["top"]))
    one("props", "UPDATE users SET managed_team = %s WHERE id = %s RETURNING id", (Json(["Ravi R", "Ghost", "Ravi Rao"]), ids["gone"]))
    one("props", "UPDATE users SET managed_team = %s WHERE id = %s RETURNING id", (Json(["RAVI R", "x"]), ids["ravi"]))               # their own team too
    p = saved(ids["ravi"], {"name": "Ravi Rao"})
    assert set(p["managers"]) == {ids["lead"], ids["top"], ids["gone"]} and p["team"] == ["Ravi Rao", "x"], p                          # themselves aside
    assert team(ids["lead"]) == ["Ghost One", "Ravi Rao", "Ghost Two"] and team(ids["top"]) == ["Ravi Rao", "Sita S"]                  # same place, others kept
    assert team(ids["gone"]) == ["Ravi Rao", "Ghost"]                                                                                  # not twice
    assert access.forms_names(people.who("lead@openhouse.in")) == {"Lead L", "Ghost One", "Ravi Rao", "Ghost Two"}


def test_a_name_two_people_have():
    """Someone who left and an active namesake: the entries in the teams are the active one's. Renaming the one who left (to bring them
    back) must not take them along, and their managers can't be changed under the shared name."""
    ids = setup()
    old = seed_forms_user("old@openhouse.in", name="ravi r", active=False)["id"]
    assert person(old)["managers"] == person(ids["ravi"])["managers"] == [ids["lead"]]
    refused(old, 409, {"managers": [ids["top"]]}, "Change this name first")
    refused(old, 409, {"is_active": True}, "ravi@openhouse.in")
    p = saved(old, {"name": "Ravi Two", "is_active": True, "managers": [ids["lead"], ids["top"]]})
    assert p["managers"] == [ids["lead"], ids["top"]] and person(ids["ravi"])["managers"] == [ids["lead"]], p
    assert team(ids["lead"]) == ["Ghost One", "Ravi R", "Ghost Two", "Ravi Two"] and team(ids["top"]) == ["Ravi Two"]
    # and with the managers left alone or taken away
    old = seed_forms_user("old2@openhouse.in", name="Ravi R", active=False)["id"]
    assert saved(old, {"name": "Ravi Three"})["managers"] == [ids["lead"]] == person(ids["ravi"])["managers"]
    old = seed_forms_user("old3@openhouse.in", name="Ravi R", active=False)["id"]
    assert saved(old, {"name": "Ravi Four", "managers": []})["managers"] == [] and person(ids["ravi"])["managers"] == [ids["lead"]]
    # the other way round, the active one is renamed and the entries go with them
    assert saved(ids["ravi"], {"name": "Ravi Five"})["managers"] == [ids["lead"]] and team(ids["lead"]) == ["Ghost One", "Ravi Five", "Ghost Two", "Ravi Two", "Ravi Three"]


def test_managers():
    ids = setup()
    p = saved(ids["ravi"], {"managers": [ids["top"], ids["lead"]]})                         # one more: only Top's row is touched
    assert set(p["managers"]) == {ids["lead"], ids["top"]} and team(ids["top"]) == ["Ravi R"] and team(ids["lead"]) == ["Ghost One", " Ravi R ", "Ghost Two"]
    p = saved(ids["ravi"], {"managers": [ids["top"]]})                                      # one less: names that match nobody stay, in order
    assert p["managers"] == [ids["top"]] and team(ids["lead"]) == ["Ghost One", "Ghost Two"]
    assert "Ravi R" in access.forms_names(people.who("top@openhouse.in"))
    assert saved(ids["top"], {"managers": [ids["lead"]]})["managers"] == [ids["lead"]]      # a manager can have one too
    # their own name in their own team isn't a manager, and stays there
    one("props", "UPDATE users SET managed_team = managed_team || '[\"Top T\"]' WHERE id = %s RETURNING id", (ids["top"],))
    assert saved(ids["top"], {"managers": []})["managers"] == [] and team(ids["top"]) == ["Ravi R", "Top T"] and team(ids["lead"]) == ["Ghost One", "Ghost Two"]
    # only someone who can lead: not an RM, an admin with no team, someone who left, nobody, or themselves
    for bad in ("sita", "adm", "boss", "gone"):
        refused(ids["ravi"], 400, {"managers": [ids["top"], ids[bad]]}, "isn't an active manager")
    refused(ids["ravi"], 400, {"managers": [99999]}, "99999")
    refused(ids["lead"], 400, {"managers": [ids["lead"]]}, "their own manager")
    for bad in (None, "x", [str(ids["top"])], [True], [None], {"a": 1}):
        refused(ids["ravi"], 400, {"managers": bad}, "managers")
    # a manager they have who can't lead any more blocks nothing, may stay, and can be taken off
    assert saved(ids["sita"], {"phone": "9810000007"})["managers"] == [ids["gone"]]
    assert set(saved(ids["sita"], {"managers": [ids["gone"], ids["top"]]})["managers"]) == {ids["gone"], ids["top"]}
    assert saved(ids["sita"], {"managers": [ids["top"]]})["managers"] == [ids["top"]] and team(ids["gone"]) == []
    # an admin leads while they have a team
    one("props", "UPDATE users SET managed_team = %s WHERE id = %s RETURNING id", (Json(["Ghost"]), ids["adm"]))
    assert person(ids["adm"])["can_lead"] and saved(ids["ravi"], {"managers": [ids["adm"]]})["managers"] == [ids["adm"]] and team(ids["adm"]) == ["Ghost", "Ravi R"]
    # nobody can be on a team without a name
    blank = seed_forms_user("blank@openhouse.in", name=" ")["id"]
    refused(blank, 400, {"managers": [ids["top"]]}, "name first")
    assert set(saved(blank, {"name": "Blank B", "managers": [ids["top"]]})["managers"]) == {ids["top"]}


def test_team():
    """The other side of the same data: a manager's own team, picked by name (the Teams view and the popup)."""
    ids = setup()
    lead, adm = ids["lead"], ids["adm"]
    p = saved(lead, {"team": ["Ghost One", "ravi r", "Sita S"]})                                       # Ghost Two off, Sita on
    assert p["team"] == team(lead) == ["Ghost One", "Ravi R", "Sita S"], p                              # stored order and spelling, the new one last
    assert log()["details"]["changes"] == {"managed_team": {"old": ["Ghost One", "Ravi R", "Ghost Two"], "new": ["Ghost One", "Ravi R", "Sita S"]}}
    assert set(person(ids["sita"])["managers"]) == {lead, ids["gone"]}
    refused(lead, 409, {"team": []}, CHANGED, seen={"team": ["Ghost One", "Ravi R", "Ghost Two"]})
    refused(lead, 400, {"team": [*p["team"], "Nobody Here"]}, "called Nobody Here")
    refused(lead, 400, {"team": [*p["team"], "Lead L"]}, "called Lead L")                               # not themselves
    for bad in (None, "x", [1], {"a": 1}):
        refused(lead, 400, {"team": bad}, "team")
    refused(ids["ravi"], 400, {"team": ["Sita S"]}, "An RM has no team")
    refused(lead, 403, {"team": []}, by="adm@openhouse.in")                                             # an admin who isn't a super user looks
    assert saved(lead, {"team": [*p["team"], "Gone G"]})["team"][-1] == "Gone G"                        # people who left still need someone who sees their flats
    assert saved(adm, {"team": ["Ravi R"]})["can_lead"] and not saved(adm, {"team": []})["can_lead"]    # an admin leads while they have a team
    r = saved(ids["ravi"], {"role": "manager", "team": ["Sita S"], "name": "Ravi Rao"})                 # one save: a role, a team and a new name
    assert r["can_lead"] and r["team"] == ["Sita S"] and team(lead) == ["Ghost One", "Ravi Rao", "Sita S", "Gone G"], (r, team(lead))
    n = post(email="new@openhouse.in", name="New N", role="manager", team=["Sita S"])
    assert n["team"] == ["Sita S"] and n["can_lead"]


def test_managed_team_as_text_or_nothing():
    """managed_team as the Tracker's parseTeam reads it: a JSON text of a list, or nothing at all."""
    ids = setup()
    one("props", "UPDATE users SET managed_team = %s WHERE id = %s RETURNING id", (Json('["Ghost", "Sita S"]'), ids["lead"]))
    one("props", "UPDATE users SET managed_team = NULL WHERE id = %s RETURNING id", (ids["top"],))
    assert person(ids["lead"])["team"] == ["Ghost", "Sita S"] and person(ids["top"])["team"] == []
    saved(ids["ravi"], {"managers": [ids["lead"], ids["top"]]})
    assert team(ids["lead"]) == ["Ghost", "Sita S", "Ravi R"] and team(ids["top"]) == ["Ravi R"]
    one("props", "UPDATE users SET managed_team = %s WHERE id = %s RETURNING id", (Json(["Sita S", "Ghost", "Sita S"]), ids["lead"]))
    assert person(ids["lead"])["team"] == ["Sita S", "Ghost"] and saved(ids["lead"], {"team": ["Ghost"]})["team"] == team(ids["lead"]) == ["Ghost"]    # a name stored twice shows, and goes, once


# ── who saves, and on what they saw ──────────────────────────────────

def test_not_yourself():
    ids = setup()
    for changes in ({"role": "rm"}, {"is_active": False}, {"is_super": False}, {"role": "manager", "is_super": False}, {"name": "B", "is_active": False}):
        refused(ids["boss"], 400, changes, "You can't change your own")
    p = saved(ids["boss"], {"phone": "9810000008", "name": "Boss Bee", "role": "admin", "is_active": True, "is_super": True})               # the rest, and what stays as it is
    assert (p["name"], p["phone"], p["role"], p["is_super"]) == ("Boss Bee", "9810000008", "admin", True)
    other = seed_forms_user("boss2@openhouse.in", name="Boss Two", is_admin=True, is_super=True)["id"]
    assert saved(other, {"is_super": False, "role": "rm"})["role"] == "rm"                  # another super user, yes


def test_changed_meanwhile():
    """The second of two saves on what is no longer there gets a 409, and nothing of it is saved."""
    ids = setup()
    stale = {"name": "Ravi X", "phone": "9810000099", "role": "manager", "is_super": True, "is_active": False, "allowed_forms": ["final"], "can_assign": True, "can_visit": False,
             "managers": [], "team": ["Sita S"], "access": {}}
    new = {"name": "Ravi Y", "phone": "9810000098", "role": "top_manager", "is_super": False, "is_active": True, "allowed_forms": ["visit"], "can_assign": False, "can_visit": True,
           "managers": [ids["top"]], "team": [], "access": {"tracker": "read"}}
    assert set(stale) == set(users.FIELDS)
    for f in stale:
        refused(ids["ravi"], 409, {f: new[f]}, CHANGED, seen={f: stale[f]})
        refused(ids["ravi"], 409, {"can_assign": True, f: new[f]}, CHANGED, seen={"can_assign": False, f: stale[f]} if f != "can_assign" else {f: True})
    refused(ids["ravi"], 409, {"access": {"tracker": "full"}}, CHANGED, seen={"access": {}})                       # never set and nothing given are not the same
    refused(ids["sita"], 409, {"access": {"tracker": "full"}}, CHANGED, seen={"access": None})
    # what the page can't tell apart isn't a difference: order, and nothing at all
    saved(ids["ravi"], {"allowed_forms": ["final"]}, seen={"allowed_forms": ["cp-bill", "admin_p", "token-deal", "visit"]})
    one("props", "UPDATE users SET phone = '', can_assign = NULL, allowed_forms = NULL WHERE id = %s RETURNING id", (ids["ravi"],))
    for changes, seen in (({"phone": "9810000002"}, {"phone": None}), ({"can_assign": True}, {"can_assign": False}), ({"allowed_forms": ["visit"]}, {"allowed_forms": None}),
                          ({"managers": [ids["top"], ids["lead"]]}, {"managers": [ids["lead"]]}), ({"managers": []}, {"managers": [ids["top"], ids["lead"]]}),
                          ({"managers": [ids["top"]]}, {"managers": None})):
        saved(ids["ravi"], changes, seen=seen)
    # only the fields being changed count
    one("props", "UPDATE users SET can_assign = false WHERE id = %s RETURNING id", (ids["ravi"],))
    assert saved(ids["ravi"], {"can_visit": False}, seen={"can_visit": True, "can_assign": True})["can_visit"] is False


def test_bad_requests():
    ids = setup()
    refused(99999, 404, {"can_assign": True}, "No such person", seen={"can_assign": False})
    refused(ids["ravi"], 400, {"can_assign": True}, "can_assign", seen={})
    refused(ids["ravi"], 400, {"email": "x@openhouse.in"}, "email", seen={"email": "ravi@openhouse.in"})
    refused(ids["ravi"], 400, {"managed_team": []}, "managed_team")
    for f in users.FLAGS:
        for bad in ("true", 1, None):
            refused(ids["ravi"], 400, {f: bad}, f)
    for body in ([], "x", None, {}, {"changes": {"can_assign": True}}, {"changes": [], "seen": {}}, {"changes": {}, "seen": None}):
        r = client.patch(f"/api/users/{ids['ravi']}", json=body, headers=bearer(BOSS))
        assert r.status_code == 400 and r.get_json()["error"], (body, r.get_json())
    assert client.post("/api/users", json=[], headers=bearer(BOSS)).status_code == 400


# ── adding ───────────────────────────────────────────────────────────

def test_add():
    ids = setup()
    p = post(email=" New.Person@Openhouse.in ", name=" New  Person ", phone="+919810000050", managers=[ids["top"]], access={"tracker": "full"}, allowed_forms=["visit"], can_visit=True)
    assert p == person(p["id"]) and (p["email"], p["name"], p["phone"], p["role"], p["is_active"], p["is_super"]) == ("new.person@openhouse.in", "New Person", "9810000050", "rm", True, False), p
    assert p["managers"] == [ids["top"]] and p["access"] == {"tracker": "full"} and p["allowed_forms"] == ["visit"] and (p["can_visit"], p["can_assign"]) == (True, False)
    assert people.who("new.person@openhouse.in")["forms"]["id"] == p["id"]
    p = post(email="m@openhouse.in", name="M", role="manager", access=None)
    assert (p["role"], p["access"], p["levels"], p["managers"], p["phone"]) == ("manager", None, {"tracker": "read", "cp": "read", "forms": "full"}, [], "") and row(p["id"])["phone"] is None
    assert post(email="a@openhouse.in", name="A", role="admin")["levels"] == dict.fromkeys(access.SETTINGS, "full")
    before = written()
    for code, text, body in ((409, "already here", dict(email="RAVI@openhouse.in", name="Someone")), (409, "sita@openhouse.in", dict(email="b@openhouse.in", name="sita  s")),
                             (400, "Name", dict(email="b@openhouse.in")), (400, "Name", dict(email="b@openhouse.in", name=" ")), (400, "openhouse.in", dict(name="B")),
                             (400, "openhouse.in", dict(email="b@gmail.com", name="B")), (400, "openhouse.in", dict(email="@openhouse.in", name="B")),
                             (400, "openhouse.in", dict(email="b@x@openhouse.in", name="B")), (400, "openhouse.in", dict(email="b@openhouse.in.evil.com", name="B")),
                             (400, "openhouse.in", dict(email="b@notopenhouse.in", name="B")), (400, "openhouse.in", dict(email=["b@openhouse.in"], name="B")),
                             (400, "is_active", dict(email="b@openhouse.in", name="B", is_active=True)), (400, "nope", dict(email="b@openhouse.in", name="B", nope=1)),
                             (400, "Phone", dict(email="b@openhouse.in", name="B", phone="123")), (400, "An admin", dict(email="b@openhouse.in", name="B", role="admin", access={})),
                             (400, "isn't an active manager", dict(email="b@openhouse.in", name="B", managers=[ids["ravi"]])), (400, "Unknown form", dict(email="b@openhouse.in", name="B", allowed_forms=["token-deal"])),
                             (400, "Super user", dict(email="b@openhouse.in", name="B", role="rm", is_super=True))):
        assert text in post(code, **body)["error"], body
    assert written() == before
    # a name that still stands in a team (someone deleted in Forms): the entry is theirs again, not doubled, and nobody else's goes
    p = post(email="ghost@openhouse.in", name="Ghost One", managers=[ids["top"]])
    assert set(p["managers"]) == {ids["lead"], ids["top"]} and team(ids["lead"]) == ["Ghost One", " Ravi R ", "Ghost Two"]
    p = post(email="ghost2@openhouse.in", name="Ghost Two", managers=[ids["lead"]])
    assert p["managers"] == [ids["lead"]] and team(ids["lead"]) == ["Ghost One", "Ravi R", "Ghost Two"]


def test_bring_back():
    """The inactive person with that email comes back with the values given, and nothing of their old rights."""
    ids = setup()
    old = seed_forms_user("old@openhouse.in", name="Old O", active=False, phone="9810000060", is_admin=True, is_super=True, is_manager=True, can_assign=True,
                          allowed_forms=["final", "token-deal"], supplycrm_access={"payouts": "full"}, managed_team=Json(["Ghost"]))["id"]
    one("props", "UPDATE users SET managed_team = managed_team || '[\"Old O\"]' WHERE id = %s RETURNING id", (ids["top"],))
    p = post(email="Old@openhouse.in", name="Old New", managers=[ids["lead"]], allowed_forms=["visit"])
    assert p["id"] == old and (p["name"], p["role"], p["is_super"], p["is_active"], p["can_assign"], p["access"]) == ("Old New", "rm", False, True, False, None), p
    assert p["phone"] == "9810000060" and p["allowed_forms"] == ["visit", "token-deal"] and p["team"] == ["Ghost"]          # the page showed none of these
    assert set(p["managers"]) == {ids["lead"], ids["top"]} and team(ids["top"]) == ["Old New"], p                           # still on Top's team, under the new name
    assert people.is_admin(people.who("old@openhouse.in")) is False
    d = log()
    assert d["action"] == "user_updated" and d["details"]["changes"]["is_active"] == {"old": False, "new": True}, d           # as Forms: they were there
    assert d["details"]["changes"]["is_super"] == {"old": True, "new": False} and d["details"]["changes"]["supplycrm_access"] == {"old": {"payouts": "full"}, "new": None}
    assert one("props", "SELECT count(*) AS n FROM users WHERE lower(email) = 'old@openhouse.in'")["n"] == 1
    post(409, email="old@openhouse.in", name="Old New")
    seed_forms_user("TWICE@openhouse.in", name="Twice One", active=False); seed_forms_user("twice@openhouse.in", name="Twice Two")
    post(409, email="twice@openhouse.in", name="Twice Three")                                                              # the active one counts


# ── the log ──────────────────────────────────────────────────────────

def test_log():
    """One row per save, in Forms' own shape (utils/logger.js logUserChange)."""
    ids = setup()
    saved(ids["ravi"], {"name": "Ravi Rao", "phone": "", "role": "manager", "allowed_forms": ["visit", "final"], "managers": [ids["top"]], "access": {"tracker": "full"}, "can_visit": True})
    d = log()
    assert {k: v for k, v in d.items() if k != "details"} == {"uid": None, "action": "user_updated", "category": "user_mgmt", "actor_email": BOSS, "actor_name": "Boss B", "dashboard": "Supply CRM"}, d
    assert d["details"] == {"target_email": "ravi@openhouse.in", "target_id": ids["ravi"], "changes": {
        "name": {"old": "Ravi R", "new": "Ravi Rao"}, "phone": {"old": "9810000001", "new": None}, "is_manager": {"old": False, "new": True},
        "allowed_forms": {"old": ["visit", "admin_p", "token-deal", "cp-bill"], "new": ["visit", "final", "admin_p", "token-deal", "cp-bill"]},
        "managers": {"old": ["Lead L"], "new": ["Top T"]}, "supplycrm_access": {"old": None, "new": {"tracker": "full"}}}}, d["details"]
    shown = logs.rows(logs.find({"action": ["user_updated"]}, "at", True, 10)[1])
    assert len(shown) == 1 and shown[0]["uid"] is None and shown[0]["details"] == d["details"], shown                         # and our Logs page hides none of it
    both = seed_forms_user("both@openhouse.in", name="Both", is_admin=True, is_manager=True)["id"]
    one("props", "DELETE FROM activity_logs RETURNING id")
    saved(both, {"role": "rm"})
    assert log()["details"]["changes"] == {"is_admin": {"old": True, "new": False}, "is_manager": {"old": True, "new": False}}
    one("props", "DELETE FROM activity_logs RETURNING id")
    p = post(email="new@openhouse.in", name="New N", role="top_manager", managers=[ids["top"]])
    d = log()
    assert (d["action"], d["uid"]) == ("user_created", None) and (d["details"]["target_email"], d["details"]["target_id"]) == ("new@openhouse.in", p["id"])
    assert d["details"]["changes"] == {**{f: {"old": None, "new": False} for f in ("is_admin", "is_manager", "is_super", "can_assign", "can_visit")}, "name": {"old": None, "new": "New N"},
                                       "phone": {"old": None, "new": None}, "allowed_forms": {"old": None, "new": []}, "is_top_manager": {"old": None, "new": True},
                                       "is_active": {"old": None, "new": True}, "supplycrm_access": {"old": None, "new": None}, "managers": {"old": [], "new": ["Top T"]}}, d


def test_nothing_changed():
    ids = setup()
    before = written()
    shown = person(ids["ravi"])
    same = {f: shown[f] for f in users.FIELDS if f != "access"}
    assert saved(ids["ravi"], same) == shown
    assert saved(ids["ravi"], {"allowed_forms": ["admin_p", "visit"], "phone": "+91 9810000001", "managers": [ids["lead"], ids["lead"]]}) == shown
    assert saved(ids["sita"], {"access": {"logs": "read", "tracker": "full"}})["access"] == {"tracker": "full", "logs": "read"}
    assert saved(ids["ravi"], {}) == shown
    assert written() == before


def test_one_transaction():
    """A save that fails at its last step, the log, leaves nothing behind: not the person, not the teams."""
    ids = setup()
    boss, before, real = people.who(BOSS), written(), writes.props_log
    writes.props_log = lambda *a, **k: lambda cur, saved=None: cur.execute("INSERT INTO activity_logs (nope) VALUES (1)")
    try:
        for call in (lambda: users.save(ids["ravi"], {"name": "Ravi Rao", "managers": [ids["top"]]}, {"name": "Ravi R", "managers": [ids["lead"]]}, boss),
                     lambda: users.add({"email": "n@openhouse.in", "name": "N", "managers": [ids["top"]]}, boss)):
            try:
                call()
            except UndefinedColumn:
                pass
            else:
                raise AssertionError("the failing log went unnoticed")
    finally:
        writes.props_log = real
    assert written() == before


def test_only_forms_people_are_written():
    """A save touches Properties `users` and the log, and nothing in the other apps' own user lists."""
    ids = setup()
    for e in ("ravi@openhouse.in", "new@openhouse.in"):
        seed_direct_user(e, name="D"); seed_rm(e, name=e, phone=e); seed("props", "dashboard_users", email=e, name="T", role="viewer")
    before = throwaway.snapshot()
    saved(ids["ravi"], {"name": "Ravi Rao", "role": "manager", "managers": [ids["top"]], "access": {"direct": "full", "cp": "full"}})
    post(email="new@openhouse.in", name="New N")
    saved(ids["ravi"], {"is_active": False})
    after = throwaway.snapshot()
    assert {k for k in after if after[k] != before[k]} == {("props", "users"), ("props", "activity_logs")}


def test_saves_at_the_same_time():
    """They queue on the rows and never deadlock; no name is lost from a team, and no name or email is given twice."""
    ids = setup()
    def together(*calls):
        """Run them at once, each on a client of its own; the status codes."""
        gate, out = Barrier(len(calls)), [None] * len(calls)
        def run(i, method, url, body):
            c = app.test_client(); gate.wait()
            out[i] = c.open(url, method=method, json=body, headers=bearer(BOSS)).status_code
        threads = [Thread(target=run, args=(i, *call)) for i, call in enumerate(calls)]
        [t.start() for t in threads]; [t.join(30) for t in threads]
        return sorted(out, key=str)
    patch = lambda key, changes, seen: ("PATCH", f"/api/users/{ids[key]}", {"changes": changes, "seen": seen})
    lead, top = ids["lead"], ids["top"]
    for _ in range(5):
        assert together(patch("ravi", {"managers": [top, lead]}, {"managers": [lead]}), patch("sita", {"managers": [lead, top]}, {"managers": [ids["gone"]]}), patch("lead", {"can_visit": True}, {"can_visit": False})) == [200] * 3
        assert {"Ravi R", "Sita S", "Ghost One", "Ghost Two"} == set(users.parse_team(team(lead))) and set(team(top)) == {"Ravi R", "Sita S"}
        assert together(patch("ravi", {"managers": [lead]}, {"managers": [lead, top]}), patch("sita", {"managers": []}, {"managers": [lead, top]}), patch("lead", {"can_visit": False}, {"can_visit": True})) == [200] * 3
        one("props", "UPDATE users SET managed_team = '[\"Sita S\"]' WHERE id = %s RETURNING id", (ids["gone"],))
    assert together(patch("ravi", {"can_assign": True}, {"can_assign": False}), patch("ravi", {"can_assign": True}, {"can_assign": False})) == [200, 409]
    assert together(patch("ravi", {"name": "Same Name"}, {"name": "Ravi R"}), patch("sita", {"name": "same name"}, {"name": "Sita S"}),
                    ("POST", "/api/users", {"email": "n@openhouse.in", "name": "Same name"})) == [200, 409, 409]
    assert together(*[("POST", "/api/users", {"email": "twice@openhouse.in", "name": f"Twice {i}"}) for i in range(2)]) == [200, 409]


if __name__ == "__main__":
    throwaway.no_http()
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    throwaway.reset()
    print("ok")
