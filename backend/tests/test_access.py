"""Self-check for page access and flat scope (access.py) and that every flat-serving API applies it (throwaway DB).
Run: python -m backend.tests.test_access"""
from datetime import date, datetime, timedelta, timezone

from psycopg2.extras import Json

from backend import config
from backend.api import auth
from backend.api import units as units_api
from backend.app import create_app
from backend.services import access
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user, seed_rm
from backend.tests.throwaway import seed

throwaway.use()
app = create_app()
client = app.test_client()


def person(direct=None, forms=None, tracker=None, cp=None, name="P"):
    if forms is not None:
        forms = {"id": 1, "is_admin": False, "is_manager": False, "is_top_manager": False, **forms}
    return {"email": "p@openhouse.in", "name": name, "direct": direct, "tracker": tracker, "forms": forms, "cp": cp}


def flat(direct=None, cp=None, forms=None, city="Gurgaon"):
    recs = []
    if direct is not None:
        recs.append({"kind": "D", "ref": "D1", "city": city, **direct})
    if cp is not None:
        recs.append({"kind": "C", "ref": "C1", "city": city, "rm_id": None, **cp})
    if forms is not None:
        recs.append({"kind": "F", "ref": "F1", "city": city, "owner": forms["assigned_by"], "field_exec": forms.get("field_exec")})
    return {"city": city, "records": recs}


def bearer_for(email):
    return {"Authorization": "Bearer " + auth._issue_jwt({"email": email, "name": "x"})}


# ── access.sees / access.can, no database ───────────────────────────

def test_rm_sees_only_own():
    p = person(direct={"id": 7, "role": "rm", "cities": []})
    assert access.sees(p, flat(direct={"assigned_rm_ids": [7]}))
    assert not access.sees(p, flat(direct={"assigned_rm_ids": [8]}))
    assert not access.sees(p, flat(direct={"assigned_rm_ids": None}))


def test_exact_name_not_substring():
    p = person(forms={"name": "Ravi", "managed_team": []})
    assert not access.sees(p, flat(forms={"assigned_by": "Ravi Kumar"}))
    assert not access.sees(p, flat(forms={"assigned_by": "ravi"}))       # case as stored
    assert access.sees(p, flat(forms={"assigned_by": " Ravi "}))         # trimmed
    assert not access.sees(p, flat(forms={"assigned_by": None}))


def test_union_of_roles():
    p = person(direct={"id": 7, "role": "rm", "cities": []}, forms={"name": "Asha K", "managed_team": []})
    assert access.sees(p, flat(forms={"assigned_by": "Asha K"}))
    assert access.sees(p, flat(direct={"assigned_rm_ids": [7]}))
    assert not access.sees(p, flat(forms={"assigned_by": "Someone"}, direct={"assigned_rm_ids": [8]}))


def test_forms_team_and_tracker_name():
    p = person(forms={"name": "Boss", "managed_team": ["Ravi", "Asha K"]})
    assert access.sees(p, flat(forms={"assigned_by": "Asha K"})) and not access.sees(p, flat(forms={"assigned_by": "Asha"}))
    t = person(tracker={"role": "member"}, name="Tara")                   # Tracker only: match on the person's name
    assert access.sees(t, flat(forms={"assigned_by": "Tara"})) and not access.sees(t, flat(forms={"assigned_by": "Tara S"}))
    both = person(tracker={"role": "member"}, forms={"name": "Forms Name", "managed_team": None}, name="Tara")
    assert not access.sees(both, flat(forms={"assigned_by": "Tara"}))   # with a Forms row, the Forms name decides


def test_team_field_exec():
    boss = person(forms={"name": "Boss", "managed_team": ["Ravi "]})
    assert access.sees(boss, flat(forms={"assigned_by": "Other", "field_exec": " Ravi"}))       # a team member did the visit (Tracker rule)
    assert not access.sees(boss, flat(forms={"assigned_by": "Other", "field_exec": "Boss"}))    # their own name counts as POC only
    assert not access.sees(boss, flat(forms={"assigned_by": "Other", "field_exec": None}))
    assert not access.sees(person(forms={"name": "Ravi", "managed_team": None}), flat(forms={"assigned_by": "Other", "field_exec": "Ravi"}))


def test_direct_manager_by_city():
    m = person(direct={"id": 1, "role": "manager", "cities": ["Noida"]})
    assert access.sees(m, flat(direct={"assigned_rm_ids": []}, city="Greater Noida"))
    assert access.sees(m, flat(direct={"assigned_rm_ids": []}, city="Noida"))
    assert not access.sees(m, flat(direct={"assigned_rm_ids": []}, city="Gurgaon"))
    assert not access.sees(m, flat(forms={"assigned_by": "X"}, city="Noida"))   # only flats with a Direct record
    assert not access.sees(person(direct={"id": 1, "role": "manager", "cities": None}), flat(direct={"assigned_rm_ids": []}, city="Noida"))
    gn = person(direct={"id": 1, "role": "manager", "cities": ["Greater Noida"]})   # one way only, as Direct
    assert access.sees(gn, flat(direct={"assigned_rm_ids": []}, city="Greater Noida"))
    assert not access.sees(gn, flat(direct={"assigned_rm_ids": []}, city="Noida"))


def test_cp_rules():
    rm = person(cp={"kind": "rm", "id": 5, "role": "rm", "city": None})
    assert access.sees(rm, flat(cp={"rm_id": 5}), cp_team={5})
    assert not access.sees(rm, flat(cp={"rm_id": 6}), cp_team={5})
    assert access.sees(rm, flat(cp={"rm_id": 6}), cp_team={5, 6})
    admin = person(cp={"kind": "admin", "id": 9, "role": "admin"})
    assert access.sees(admin, flat(cp={"rm_id": None})) and not access.sees(admin, flat(direct={"assigned_rm_ids": []}))
    viewer = person(cp={"kind": "rm", "id": 4, "role": "viewer", "city": "Noida"})
    assert access.sees(viewer, flat(cp={"rm_id": 1}, city=" noida")) and not access.sees(viewer, flat(cp={"rm_id": 1}, city="Greater Noida"))
    assert not access.sees(person(cp={"kind": "rm", "id": 4, "role": "viewer", "city": None}), flat(cp={"rm_id": 1}))


def test_admin_sees_all_and_pages():
    a = person(direct={"id": 1, "role": "admin", "cities": []})
    assert access.sees(a, flat(direct={"assigned_rm_ids": []})) and access.sees(a, {"city": "X", "records": []})
    assert all(access.can(a, p) for p in access.PAGES if not p.startswith("cp_"))
    assert not access.can(a, "cp_submissions")  # CP's pages: CP staff only, our admins too (test_cp_auth)
    rm = person(direct={"id": 7, "role": "rm", "cities": []})
    assert {p for p in access.PAGES if access.can(rm, p) and not p.startswith("direct_")} == {"home", "units", "visits", "price_checks"}
    for mgr in (person(direct={"id": 7, "role": "manager", "cities": []}), person(forms={"name": "M", "managed_team": [], "is_top_manager": True}),
                person(tracker={"role": "manager"}), person(cp={"kind": "rm", "id": 1, "role": "manager", "city": None})):
        assert access.can(mgr, "performance") and not access.can(mgr, "payouts") and not access.can(mgr, "logs"), mgr
    assert not access.can(rm, "performance")
    assert {p for p in access.PAGES if not p.startswith(("direct_", "cp_"))} == {
        "home", "units", "visits", "price_checks", "performance", "analytics", "approvals", "payouts", "partners", "match_review", "logs", "team"}


# ── the database: CP team and every API ─────────────────────────────

T0 = datetime.now(timezone.utc) - timedelta(days=3)


def seed_world():
    """Two cities, three people. Returns their emails and the refs each one owns."""
    throwaway.reset()
    rm = seed_direct_user("rm@openhouse.in", role="rm", name="Direct Rm")
    other = seed_direct_user("other@openhouse.in", role="rm", name="Other Rm")
    seed_forms_user("poc@openhouse.in", name="Asha K", managed_team=Json([]))
    boss = seed_rm("boss@openhouse.in", name="Cp Boss", phone="9000000010", is_manager=True)
    mine = seed_rm("cprm@openhouse.in", name="Cp Rm", phone="9000000011", manager_ids=[boss["id"]])
    under = seed_rm("under@openhouse.in", name="Under Rm", phone="9000000012", manager_ids=[mine["id"]])
    stranger = seed_rm("x@openhouse.in", name="Stranger Rm", phone="9000000013")
    for i, (rid, city, tower) in enumerate(((rm["id"], "Noida", "A"), (rm["id"], "Gurgaon", "B"), (other["id"], "Noida", "C"), (other["id"], "Gurgaon", "D"))):
        seed("direct", "inventory", oh_id=f"OHD{i}", city=city, listing_link=f"https://x/{i}", society="Soc", tower=tower, unit_no="101", stage="qualified",
             assigned_rm_ids=[rid], created_at=T0, follow_up_at=T0)
    cpa = seed("cp", "channel_partners", cp_code="CPA", name="Cp A", phone="9100000001", rm_id=mine["id"])
    cpb = seed("cp", "channel_partners", cp_code="CPB", name="Cp B", phone="9100000002", rm_id=stranger["id"])
    # partner RM = mine; listing RM overrides to stranger; partner RM = stranger but listing RM = under (my team); plain stranger
    for i, (cp, listing, tower) in enumerate(((cpa, None, "E"), (cpa, stranger["id"], "F"), (cpb, under["id"], "G"), (cpb, None, "H"))):
        seed("cp", "submissions", cp_id=cp["id"], society_name="Soc", city="Gurgaon", tower=tower, unit_no="202", status="Submitted",
             public_id=f"CPS{i}", listing_rm_id=listing, submitted_at=T0)
    today = date.today()
    for i, (poc, tower) in enumerate((("Asha K", "J"), ("Asha Kumar", "K"), ("Asha K", "L"))):
        seed("props", "properties", uid=f"FU{i}", city="Gurgaon", society_name="Soc", tower_no=tower, unit_no="303", assigned_by=poc,
             source="Direct", schedule_date=today, schedule_submitted_at=T0, created_at=T0, visit_submitted_at=T0 if i == 2 else None)
    # Cp Rm is no manager, so Under Rm's submission (CPS2) is not theirs even though Under Rm reports to them (CP's rule).
    return {"rm@openhouse.in": {"OHD0", "OHD1"}, "cprm@openhouse.in": {"CPS0"}, "boss@openhouse.in": {"CPS0", "CPS2"}, "poc@openhouse.in": {"FU0", "FU2"}}


EVERY_REF = {f"OHD{i}" for i in range(4)} | {f"CPS{i}" for i in range(4)} | {f"FU{i}" for i in range(3)}


def refresh_flats():
    from backend.api import units as api_units
    api_units._flats.refresh()


def all_pages(url):
    """Every row a list endpoint returns across its pages, and its total."""
    first = client.get(url, headers=H).get_json()
    rows = list(first["items"])
    for page in range(2, first["pages"] + 1):
        rows += client.get(f"{url}&page={page}", headers=H).get_json()["items"]
    return first, rows


H = {}


def test_cp_team_recursive():
    seed_world()
    from backend.services import people
    p = people.who("boss@openhouse.in")
    team = access.cp_team(p)
    conn = throwaway._connect("cp")
    with conn.cursor() as cur:
        cur.execute("SELECT id, name FROM rms")
        ids = {r["name"]: r["id"] for r in cur.fetchall()}
    conn.close()
    assert team == {ids["Cp Boss"], ids["Cp Rm"], ids["Under Rm"]}, team
    assert access.cp_team(people.who("cprm@openhouse.in")) == {ids["Cp Rm"]}       # not a manager: only themselves
    assert access.cp_team(people.who("rm@openhouse.in")) == set()


def test_every_list_matches_its_scope():
    owned = seed_world()
    refresh_flats()
    from backend.services import people
    for email, refs in owned.items():
        H.clear(); H.update(bearer_for(email))
        p = people.who(email)
        team = access.cp_team(p)
        me = client.get("/api/auth/me", headers=H).get_json()["user"]
        manager = email == "boss@openhouse.in"
        ours = [k for k in me["pages"] if not k.startswith(("direct_", "cp_"))]  # test_direct_auth / test_cp_auth check their own
        assert ours == sorted(["home", "units", "visits", "price_checks", *(["performance"] if manager else [])]), me
        assert client.get("/api/payouts", headers=H).status_code == 403
        first, rows = all_pages("/api/units?sort=uid:asc")        # no status picked = ALL: every supply flat this person sees
        got = {row["id"] for row in rows}
        assert first["total"] == len(rows), (email, first["total"], len(rows))
        assert sum(first["statuses"].values()) == len(rows) == first["visible"], first["statuses"]
        detail = [client.get(f"/api/units/{i}", headers=H) for i in got]
        assert all(r.status_code == 200 for r in detail)
        assert all(access.sees(p, _flat_of(i), cp_team=team) for i in got)
        listed = {r for r in refs if units_api.supply(_flat_of(r))}     # the Supply Tracker lists supply flats only
        assert {rec for d in detail for rec in _refs(d.get_json()["id"])} >= listed, (email, got, listed)
        assert {r for i in got for r in _refs(i)} == listed, (email, got)
        for other in EVERY_REF - refs:
            assert client.get(f"/api/units/{other}", headers=H).status_code == 404, (email, other)
        assert client.get("/api/units/export.csv", headers=H).status_code == 403      # the Tracker's CSV is for admins only
        opts = client.get("/api/units/options", headers=H).get_json()
        assert set(opts["pocs"]) <= {r["poc"] for r in rows}, opts
        vfirst, vrows = all_pages("/api/visits?range=all&status=scheduled|done|overdue|cancelled|today")
        assert vfirst["total"] == len(vrows) and all(v["id"] in got for v in vrows), (email, vrows)
        home = client.get("/api/home", headers=H).get_json()
        assert all(a["key"] not in ("matches", "sent_back") for a in home["attention"]), home["attention"]
        for k, q in home["queues"].items():
            assert all(i["id"] in got for i in q["items"]), (k, q)
        assert client.get("/api/performance", headers=H).status_code == (200 if manager else 403)
        assert client.get("/api/price-checks", headers=H).status_code == 200


def _refs(unit_id):
    from backend.api import units as api_units
    u = api_units._data()["by_ref"][unit_id.upper()]
    return {r["ref"] for r in u["records"]}


def _flat_of(unit_id):
    from backend.api import units as api_units
    return api_units._data()["by_ref"][unit_id.upper()]


def test_manager_performance_is_scoped():
    seed_world()
    seed_direct_user("mgr@openhouse.in", role="manager", cities=["Noida"], name="Noida Mgr")
    refresh_flats()
    H.clear(); H.update(bearer_for("mgr@openhouse.in"))
    perf = client.get("/api/performance", headers=H).get_json()
    assert {r["name"] for r in perf["people"]} == {"Direct Rm", "Other Rm"}, perf["people"]   # no CP or Forms people from Gurgaon
    first, rows = all_pages("/api/units?sort=uid:asc")
    assert rows == [] and first["total"] == 0, rows                 # Direct-only leads aren't supply flats: not on the Supply Tracker


def test_refresh_is_admin_only():
    from backend.api import units as api_units
    throwaway.reset()
    seed_direct_user("rm@openhouse.in", role="rm")
    seed_direct_user("ad@openhouse.in", role="admin")
    real, calls = api_units._flats.refresh, []
    api_units._flats.refresh = lambda: calls.append(1)      # no portal read in the test
    try:
        assert client.post("/api/units/refresh", headers=bearer_for("rm@openhouse.in")).status_code == 403 and not calls
        assert client.post("/api/units/refresh", headers=bearer_for("ad@openhouse.in")).status_code == 200 and calls == [1]
    finally:
        api_units._flats.refresh = real


def test_members_may_only_look():
    """Every write of ours answers an RM and a manager with the view-only text; an admin and the Tracker's tickets get past it."""
    throwaway.reset()
    seed_direct_user("ad@openhouse.in", role="admin")
    seed_forms_user("rm@openhouse.in", name="Ravi")
    seed_direct_user("mgr@openhouse.in", role="manager", cities=["Noida"])
    text = config.MEMBERS_READ_ONLY
    assert text == "READ ONLY FOR YOU AS OF NOW", text
    writes = [(m, r.rule) for r in app.url_map.iter_rules() for m in r.methods - {"GET", "HEAD", "OPTIONS"}
              if r.rule.startswith("/api/") and not r.rule.startswith(("/api/direct/", "/api/cp/", "/api/auth/"))]
    assert len(writes) >= 17, writes
    for method, rule in writes:
        url = rule.replace("<int:", "<").replace("<ref>", "F1").replace("<uid>", "F1").replace("<field>", "pricing_comments").replace("<name>", "cp")
        for i in ("note_id", "listing_id", "decision_id"):
            url = url.replace(f"<{i}>", "1")
        assert "<" not in url, url
        for who in ("rm@openhouse.in", "mgr@openhouse.in"):
            r = client.open(url, method=method, headers=bearer_for(who), json={})
            want = "forbidden" if rule == "/api/units/refresh" else text                # admins only, for everyone else, whatever the switch
            assert r.status_code == 403 and r.get_json()["error"] == want, (method, rule, who, r.status_code, r.get_json())
    me = lambda who: client.get("/api/auth/me", headers=bearer_for(who)).get_json()["user"]["read_only"]
    assert (me("rm@openhouse.in"), me("mgr@openhouse.in"), me("ad@openhouse.in")) == (text, text, "")
    note = lambda **h: client.post("/api/notes/upload-ticket", json={}, headers=h).get_json()
    assert note(**bearer_for("ad@openhouse.in")).get("error") != text
    ticketed = client.post("/api/price-checks/F1/submit", json={}, headers={"X-Supply-Ticket": "x"})
    assert ticketed.status_code == 401, ticketed.get_json()                             # judged on its ticket, not on the switch


def test_admin_sees_everything():
    seed_world()
    seed_direct_user("ad@openhouse.in", role="admin")
    refresh_flats()
    H.clear(); H.update(bearer_for("ad@openhouse.in"))
    from backend.api import units as api_units
    first, rows = all_pages("/api/units?sort=uid:asc")
    assert first["total"] == len(rows) == sum(map(units_api.supply, api_units._data()["units"]))   # every supply flat
    csv_rows = client.get("/api/units/export.csv?sort=uid:asc", headers=H).get_data(as_text=True).strip().splitlines()[1:]
    assert len(csv_rows) == len(rows), len(csv_rows)
    me = client.get("/api/auth/me", headers=H).get_json()["user"]
    assert me["pages"] == sorted(p for p in access.PAGES if not p.startswith("cp_"))  # no CP row: no CP page
    assert client.get("/api/approvals", headers=H).status_code == 200          # payouts needs TMD, which tests can't reach


if __name__ == "__main__":
    test_rm_sees_only_own()
    test_exact_name_not_substring()
    test_union_of_roles()
    test_forms_team_and_tracker_name()
    test_team_field_exec()
    test_direct_manager_by_city()
    test_cp_rules()
    test_admin_sees_all_and_pages()
    test_cp_team_recursive()
    test_every_list_matches_its_scope()
    test_manager_performance_is_scoped()
    test_refresh_is_admin_only()
    test_members_may_only_look()
    test_admin_sees_everything()
    throwaway.reset()
    print("ok")
