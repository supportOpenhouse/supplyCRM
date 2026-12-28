"""Self-check for people.who (throwaway DB). Run: python -m backend.tests.test_people"""
from psycopg2.extras import Json

from backend.services import people
from backend.tests import throwaway
from backend.tests.throwaway import seed


def seed_direct_user(email, role="rm", cities=(), active=True, **kw):
    return seed("direct", "users", email=email, role=role, cities=list(cities), is_active=active, **kw)


def seed_forms_user(email, name="X", active=True, **kw):
    return seed("props", "users", email=email, name=name, is_active=active, **kw)


def seed_cp_admin(phone, email=None, active=True, role="admin"):
    return seed("cp", "channel_partners", cp_code="C" + phone[-6:], name="Cp Admin", phone=phone, email=email, role=role, is_active=active)


def seed_rm(email, name="Rm", phone="9111111111", **kw):
    return seed("cp", "rms", email=email, name=name, phone=phone, **kw)


def test_union():
    throwaway.use(); throwaway.reset()
    d = seed_direct_user("a@openhouse.in", role="rm", cities=["Noida"])
    seed_forms_user("a@openhouse.in", name="Asha K", managed_team=Json([]))
    p = people.who("A@openhouse.in")
    assert p["direct"] == {"id": d["id"], "role": "rm", "cities": ["Noida"]}, p
    assert p["forms"]["name"] == "Asha K" and p["forms"]["managed_team"] == [] and p["cp"] is None and p["tracker"] is None
    assert p["email"] == "a@openhouse.in" and p["name"] == "Asha K"
    assert not people.is_admin(p)


def test_inactive_everywhere():
    throwaway.reset()
    seed_direct_user("b@openhouse.in", role="rm", active=False)
    seed_forms_user("b@openhouse.in", active=False)
    seed_rm("b@openhouse.in", is_active=False)
    assert people.who("b@openhouse.in") is None
    assert people.who("nobody@openhouse.in") is None


def test_inactive_forms_row_ends_all_access():
    """An inactive Forms row = nobody, whatever active Direct, CP or Tracker row they have. No Forms row at all = still a person."""
    throwaway.reset()
    for e in ("off@openhouse.in", "none@openhouse.in"):
        seed_direct_user(e, role="admin")
        seed_rm(e, name=e, phone=e)
        seed("props", "dashboard_users", email=e, name="T", role="admin")
    seed_forms_user("Off@openhouse.in", active=False)
    seed_forms_user("null@openhouse.in", active=None)                          # NULL is_active = inactive, as in Forms
    seed("props", "dashboard_users", email="null@openhouse.in", name="N", role="manager")
    assert people.who("off@openhouse.in") is None and people.who("null@openhouse.in") is None
    p = people.who("none@openhouse.in")
    assert p["forms"] is None and p["direct"] and p["cp"] and p["tracker"], p
    # an old inactive row and an active one for one email: the active one
    seed_forms_user("two@openhouse.in", name="Old", active=False)
    now = seed_forms_user("TWO@openhouse.in", name="Now")
    assert people.who("two@openhouse.in")["forms"]["id"] == now["id"]
    assert {p["email"] for p in people.everyone()} == {"none@openhouse.in", "two@openhouse.in"}, people.everyone()


def test_forms_access():
    """The access map as saved: NULL = never set (None), {} = saved with nothing given."""
    throwaway.reset()
    seed_forms_user("a@openhouse.in")
    seed_forms_user("b@openhouse.in", supplycrm_access={})
    seed_forms_user("c@openhouse.in", supplycrm_access={"tracker": "full"}, is_super=True)
    got = [people.who(f"{k}@openhouse.in")["forms"] for k in "abc"]
    assert [f["access"] for f in got] == [None, {}, {"tracker": "full"}] and [f["is_super"] for f in got] == [False, False, True], got


def test_cp_admin_without_email_not_found():
    throwaway.reset()
    seed_cp_admin(phone="9000000001", email=None)
    assert people.who("c@openhouse.in") is None


def test_cp_kinds_and_tracker():
    throwaway.reset()
    seed("props", "dashboard_users", email="d@openhouse.in", name="Dee", role="admin")
    a = seed_cp_admin(phone="9000000002", email="D@openhouse.in")
    seed_cp_admin(phone="9000000003", email="d@openhouse.in", role="cp")  # a plain CP is not a person here
    p = people.who("d@openhouse.in")
    assert p["tracker"] == {"role": "admin"} and p["cp"] == {"kind": "admin", "id": a["id"], "role": "admin"}, p
    assert p["direct"] is None and p["forms"] is None and p["name"] == "Dee"
    assert not people.is_admin(p)  # a Tracker admin is not a Supply CRM admin
    throwaway.reset()
    r = seed_rm("e@openhouse.in", is_manager=True)
    p = people.who("e@openhouse.in")
    assert p["cp"] == {"kind": "rm", "id": r["id"], "role": "manager", "city": None} and p["name"] == "Rm", p
    assert not people.is_admin(p)
    seed_cp_admin(phone="9000000004", email="f@openhouse.in")
    assert not people.is_admin(people.who("f@openhouse.in"))  # CP admin alone is not Supply CRM admin


def test_admin_flags_and_duplicates():
    throwaway.reset()
    seed_direct_user("g@openhouse.in", role="admin")
    assert not people.is_admin(people.who("g@openhouse.in"))  # a Direct admin alone is not a Supply CRM admin
    seed_forms_user("h@openhouse.in", is_super=True)
    seed_forms_user("i@openhouse.in", is_admin=True)
    assert people.is_admin(people.who("h@openhouse.in")) and people.is_admin(people.who("i@openhouse.in"))
    seed_forms_user("t@openhouse.in", is_manager=True, is_top_manager=True)
    assert not people.is_admin(people.who("t@openhouse.in"))
    # two RMs, same email: the inactive one is ignored, then lowest id wins
    seed_rm("j@openhouse.in", name="Old", phone="1", is_active=False)
    second = seed_rm("j@openhouse.in", name="Two", phone="2", city="x")
    seed_rm("J@openhouse.in", name="Three", phone="3")
    assert people.who("j@openhouse.in")["cp"]["id"] == second["id"]
    # NULL is_active, as each login reads it: active for a CP rms row (COALESCE(is_active, TRUE)), inactive for a CP
    # channel_partner (is_active = TRUE, CP's _fetch_active_cp) and in Forms
    seed_rm("l@openhouse.in", is_active=None)
    assert people.who("l@openhouse.in")["cp"]["kind"] == "rm"
    seed_cp_admin(phone="9000000005", email="m@openhouse.in", active=None)
    assert people.who("m@openhouse.in") is None
    seed_forms_user("n@openhouse.in", active=None)
    assert people.who("n@openhouse.in") is None
    # google tokens are never read
    seed_forms_user("k@openhouse.in", google_refresh_token="secret")
    assert "secret" not in repr(people.who("k@openhouse.in"))


if __name__ == "__main__":
    test_union()
    test_inactive_everywhere()
    test_inactive_forms_row_ends_all_access()
    test_forms_access()
    test_cp_admin_without_email_not_found()
    test_cp_kinds_and_tracker()
    test_admin_flags_and_duplicates()
    print("ok")
