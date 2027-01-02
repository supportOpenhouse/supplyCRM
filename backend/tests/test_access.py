"""Self-check for page access and flat scope (access.py) and that every flat-serving API applies it (throwaway DB).
Run: python -m backend.tests.test_access"""
import re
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
throwaway.no_http()
app = create_app()
client = app.test_client()


def forms(**kw):
    """A Forms row as people.who returns it; access None = never set."""
    return {"id": 1, "name": "P", "is_admin": False, "is_super": False, "is_manager": False, "is_top_manager": False, "managed_team": [], "access": None, "allowed_forms": [], **kw}


def person(direct=None, forms=None, tracker=None, cp=None, name="P"):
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
    p = person(forms=forms(name="Ravi"))
    assert not access.sees(p, flat(forms={"assigned_by": "Ravi Kumar"}))
    assert not access.sees(p, flat(forms={"assigned_by": "ravi"}))       # case as stored
    assert access.sees(p, flat(forms={"assigned_by": " Ravi "}))         # trimmed
    assert not access.sees(p, flat(forms={"assigned_by": None}))


def test_union_of_roles():
    p = person(direct={"id": 7, "role": "rm", "cities": []}, forms=forms(name="Asha K"))
    assert access.sees(p, flat(forms={"assigned_by": "Asha K"}))
    assert access.sees(p, flat(direct={"assigned_rm_ids": [7]}))
    assert not access.sees(p, flat(forms={"assigned_by": "Someone"}, direct={"assigned_rm_ids": [8]}))


def test_forms_team_and_tracker_name():
    p = person(forms=forms(name="Boss", managed_team=["Ravi", "Asha K"], is_manager=True))
    assert access.sees(p, flat(forms={"assigned_by": "Asha K"})) and not access.sees(p, flat(forms={"assigned_by": "Asha"}))
    t = person(tracker={"role": "member"}, name="Tara")                   # Tracker only: match on the person's name
    assert access.sees(t, flat(forms={"assigned_by": "Tara"})) and not access.sees(t, flat(forms={"assigned_by": "Tara S"}))
    both = person(tracker={"role": "member"}, forms=forms(name="Forms Name", managed_team=None), name="Tara")
    assert not access.sees(both, flat(forms={"assigned_by": "Tara"}))   # with a Forms row, the Forms name decides


def test_team_field_exec():
    boss = person(forms=forms(name="Boss", managed_team=["Ravi "], is_top_manager=True))
    assert access.sees(boss, flat(forms={"assigned_by": "Other", "field_exec": " Ravi"}))       # a team member did the visit (Tracker rule)
    assert access.sees(boss, flat(forms={"assigned_by": "Other", "field_exec": "Boss"}))        # and their own visits (user, Dec 28: they move them here)
    assert not access.sees(boss, flat(forms={"assigned_by": "Other", "field_exec": None}))
    assert access.sees(person(forms=forms(name="Ravi", managed_team=None)), flat(forms={"assigned_by": "Other", "field_exec": "Ravi"}))


def test_team_only_for_managers():
    """A manager made an RM keeps the stored list and stops seeing the team's flats at once (as POC or field exec); their own stay."""
    was = {"name": "Boss", "managed_team": ["Ravi", " ", None]}
    team, visit, own = flat(forms={"assigned_by": "Ravi"}), flat(forms={"assigned_by": "Other", "field_exec": "Ravi"}), flat(forms={"assigned_by": "Boss"})
    for flag in ("is_manager", "is_top_manager"):
        m = person(forms=forms(**was, **{flag: True}))
        assert access.forms_team(m) == {"Ravi"} and access.forms_names(m) == {"Ravi", "Boss"} and access.visible(m, [team, visit, own]) == [team, visit, own], flag
    rm = person(forms=forms(**was))
    assert access.forms_team(rm) == set() and access.forms_names(rm) == {"Boss"} and access.visible(rm, [team, visit, own]) == [own]
    assert access.forms_team(person(forms=forms(**was, is_admin=True))) == {"Ravi"}        # four admins have teams
    assert access.forms_team(person(tracker={"role": "manager"})) == set()                  # no Forms row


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


TRACKER_READ = {"home": "read", "units": "read", "visits": "read", "price_checks": "read", "performance": "read"}


def test_admin_sees_all_and_pages():
    a = person(forms=forms(is_admin=True))
    assert access.sees(a, flat(direct={"assigned_rm_ids": []})) and access.sees(a, {"city": "X", "records": []})
    assert all(access.can(a, p) for p in access.PAGES) and access.pages(a) == sorted(access.PAGES)
    # everyone else, whatever their role in an old app, starts with the defaults: Supply Tracker, read
    for p in (person(direct={"id": 7, "role": "admin", "cities": []}), person(direct={"id": 7, "role": "manager", "cities": []}),
              person(forms=forms(is_top_manager=True)), person(tracker={"role": "admin"})):
        assert access.levels(p) == TRACKER_READ and access.pages(p) == sorted(TRACKER_READ), p
    cp = person(cp={"kind": "rm", "id": 1, "role": "manager", "city": None})
    assert access.levels(cp) == {**TRACKER_READ, "cp_submissions": "read"}
    assert {p for p in access.PAGES if not p.startswith(("direct_", "cp_", "forms_"))} == {
        "home", "units", "visits", "price_checks", "performance", "analytics", "approvals", "payouts", "partners", "match_review", "logs", "users"}


def test_defaults():
    """Access never set: Full on each dashboard they are an RM of, by that app's own role, and nothing new for anyone else. A saved map wins."""
    direct, cp = (lambda role: {"id": 7, "role": role, "cities": []}), (lambda role: {"kind": "rm", "id": 1, "role": role, "city": None})
    of = lambda **kw: access.defaults(person(**kw))
    assert of(forms=forms()) == {"tracker": "full", "cp": "read"}
    assert of(forms=forms(), direct=direct("rm")) == {"tracker": "full", "cp": "read", "direct": "full"}
    assert of(forms=forms(), cp=cp("rm")) == {"tracker": "full", "cp": "full"}
    assert of(forms=forms(), direct=direct("rm"), cp=cp("rm")) == dict.fromkeys(("tracker", "cp", "direct"), "full")
    assert of(direct=direct("rm"), cp=cp("rm")) == {"tracker": "read", "cp": "full", "direct": "full"}          # no Forms row
    assert of(forms=forms(is_manager=True), direct=direct("rm")) == {"tracker": "read", "cp": "read", "direct": "full"}
    for kw in (dict(forms=forms(is_manager=True)), dict(forms=forms(is_top_manager=True)), dict(direct=direct("manager")), dict(direct=direct("admin")),
               dict(cp=cp("manager")), dict(cp=cp("viewer")), dict(cp={**cp("admin"), "kind": "admin"}), dict(tracker={"role": "commenter"})):
        assert of(**kw) == {"tracker": "read", "cp": "read"}, kw
    for given, want in (({}, {"forms": "full"}), ({"cp": "read", "forms": ""}, {"cp": "read"})):
        p = person(forms=forms(access=given), direct=direct("rm"), cp=cp("rm"))
        assert {k: at for k in access.SETTINGS if (at := access.granted(p, k))} == want


def test_levels():
    rm = person(forms=forms(access=None))
    assert access.levels(rm) == {"home": "read", "units": "full", "visits": "full", "price_checks": "full", "performance": "full"}
    assert access.level(person(forms=forms(access={})), "units") is None               # saved, nothing given
    assert access.level(person(forms=forms(access={})), "home") == "read"              # always on
    m = person(forms=forms(access={"tracker": "full", "match_review": "full", "logs": "full"}))
    assert [access.level(m, k) for k in ("performance", "match_review", "logs", "users")] == ["full", "read", "full", None]
    a = person(forms=forms(is_admin=True, access={}))                                  # a map never limits an admin
    assert access.level(a, "payouts") == "full" and access.level(a, "users") == "read"
    assert access.level(a, "match_review") == "full"        # `max` is for grants, not admins
    assert access.level(a, "direct_users") == "read" and access.level(a, "cp_submissions") == "read"   # no rows there
    assert access.level(person(forms=forms(is_admin=True, is_super=True)), "users") == "full"
    sup = {**a, "email": next(iter(config.SUPER_ADMINS))}
    assert access.level(sup, "users") == "full" and access.level({**rm, "email": sup["email"]}, "users") is None   # admins only
    assert access.level({**rm, "email": "rajnish@openhouse.in"}, "users") == "full"                                # config.USER_EDITORS
    assert access.level({**rm, "email": "rajnish@openhouse.in", "forms": None}, "users") is None                  # but only with a Forms row
    # anything but read / full in the map gives nothing
    assert access.levels(person(forms=forms(access={"tracker": "hidden", "logs": None, "users": "full", "team": "full"}))) == {"home": "read"}


def test_settings():
    assert list(access.SETTINGS) == ["tracker", "direct", "cp", "forms", "match_review", "approvals", "payouts", "partners", "analytics", "logs"]
    assert [k for k, s in access.SETTINGS.items() if s["max"] == "read"] == ["match_review"]
    in_settings = [p for s in access.SETTINGS.values() for p in s["pages"]]
    assert sorted([*in_settings, "home", "users"]) == sorted(access.PAGES)     # every page in exactly one setting


def test_section_rows():
    """Direct and CP pages need the setting AND the person's own row there; Direct's role picks which of its pages."""
    direct = lambda role, lvl="full": person(forms=forms(access={"direct": lvl}), direct=role and {"id": 7, "role": role, "cities": []})
    of = lambda p: {k: v for k, v in access.levels(p).items() if k != "home"}
    rm = of(direct("rm"))
    assert rm["direct_leads"] == rm["direct_call_log"] == "full" and not {"direct_users", "direct_report"} & set(rm), rm
    assert "direct_report" in of(direct("manager")) and "direct_users" not in of(direct("manager"))
    assert set(of(direct("rm", "read")).values()) == {"read"} and of(direct("rm", "read")).keys() == rm.keys()
    assert of(direct(None)) == {}
    cp = {"kind": "rm", "id": 1, "role": "rm", "city": None}
    assert of(person(forms=forms(access={"cp": "full"}))) == {} and of(person(forms=forms(access={"cp": "full"}), cp=cp)) == {"cp_submissions": "full"}
    assert of(person(forms=forms(access={}), cp=cp, direct={"id": 7, "role": "rm", "cities": []})) == {}
    # an admin with a row in a section has it in full, every page, whatever their role there
    a = person(forms=forms(is_admin=True), direct={"id": 7, "role": "rm", "cities": []}, cp=cp)
    assert access.level(a, "direct_users") == access.level(a, "direct_report") == access.level(a, "cp_submissions") == "full"


def test_manager_is_the_forms_flag():
    assert access.is_manager(person(forms=forms(is_manager=True))) and access.is_manager(person(forms=forms(is_top_manager=True)))
    assert not access.is_manager(person(direct={"id": 1, "role": "manager", "cities": []}, tracker={"role": "manager"},
                                        cp={"kind": "rm", "id": 1, "role": "manager", "city": None}, forms=forms()))


def test_hidden_tracker_shows_no_flats():
    f = flat(forms={"assigned_by": "P"})
    assert access.visible(person(forms=forms()), [f]) == [f] and access.visible(person(forms=forms(access={"approvals": "full"})), [f]) == []
    every = [f, flat(direct={"assigned_rm_ids": []})]
    assert access.visible(person(forms=forms(is_admin=True, access={})), every) is every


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
        ours = [k for k in me["pages"] if not k.startswith(("direct_", "cp_"))]  # test_direct_auth / test_cp_auth check their own
        assert ours == sorted(TRACKER_READ), me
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
        assert client.get("/api/performance", headers=H).status_code == 200        # whose numbers: test_performance
        assert client.get("/api/price-checks", headers=H).status_code == 200


def _refs(unit_id):
    from backend.api import units as api_units
    u = api_units._data()["by_ref"][unit_id.upper()]
    return {r["ref"] for r in u["records"]}


def _flat_of(unit_id):
    from backend.api import units as api_units
    return api_units._data()["by_ref"][unit_id.upper()]


def test_granted_approvals_are_company_wide():
    """Approvals given to an RM shows everyone's requests, as an admin sees them, with or without Supply Tracker; Home's count of
    sent-back tokens equals that list. Without Supply Tracker, Home and the flat APIs show no flats."""
    seed_world()
    seed("props", "properties", uid="FT", city="Gurgaon", society_name="Soc", tower_no="T", unit_no="404", assigned_by="Someone Else", source="Direct",
         schedule_date=date.today(), schedule_submitted_at=T0, created_at=T0, visit_submitted_at=T0, token_submitted_at=T0, token_approval="not_approved")
    seed("props", "activity_logs", uid="FT", action="email_token_request", category="x", actor_email="", dashboard="Forms", created_at=T0)
    seed_forms_user("ad@openhouse.in", name="Ad", is_admin=True)
    seed_forms_user("ap@openhouse.in", name="Ap", supplycrm_access={"approvals": "read"})
    seed_forms_user("both@openhouse.in", name="Asha K", supplycrm_access={"approvals": "read", "tracker": "read"})
    refresh_flats()
    from backend.services import approvals
    approvals._requests.refresh()
    for who in ("ad", "ap", "both"):
        h = bearer_for(f"{who}@openhouse.in")
        got = client.get("/api/approvals?queue=not_approved", headers=h).get_json()
        assert [i["uid"] for i in got["items"]] == ["FT"], (who, got)
        assert client.get("/api/approvals/options", headers=h).get_json()["owners"] == ["Someone Else"], who
        back = [a["count"] for a in client.get("/api/home", headers=h).get_json()["attention"] if a["key"] == "sent_back"]
        assert back == [1], (who, back)
    h = bearer_for("ap@openhouse.in")
    home = client.get("/api/home", headers=h).get_json()
    assert [a["key"] for a in home["attention"]] == ["sent_back"] and not any(q["count"] for q in home["queues"].values()), home
    assert all(client.get(u, headers=h).status_code == 403 for u in ("/api/units", "/api/units/FU0", "/api/visits", "/api/performance", "/api/price-checks"))


def test_an_rm_saves_on_their_own_dashboards():
    """Signed in, nothing set on the Users page: an RM saves in the apps they are an RM of, on their own flats. A manager still only looks."""
    seed_world()
    seed_forms_user("lead@openhouse.in", name="Lead L", is_manager=True, managed_team=Json(["Asha K"]))
    seed_direct_user("dm@openhouse.in", role="manager", name="Direct Manager", cities=["Noida"])
    refresh_flats()
    def ask(who, method, url, body):
        r = client.open(url, method=method, json=body, headers=bearer_for(f"{who}@openhouse.in"))
        return r.status_code, (r.get_json() or {}).get("error")
    look = (403, config.READ_ONLY_TEXT)
    slots, note = {"presets": [{"name": "Mine", "filters": {}}, None, None]}, {"note": "Called the seller"}
    for who, direct, cp in (("rm", (200, None), (403, "No CP Inventory access")), ("cprm", (403, "No Direct Inventory access"), (200, None)),
                            ("dm", (403, "No Direct Inventory access"), (403, "No CP Inventory access")), ("boss", (403, "No Direct Inventory access"), look)):
        assert (ask(who, "PUT", "/api/direct/presets", slots), ask(who, "PUT", "/api/cp/presets", slots)) == (direct, cp), who
    assert ask("poc", "POST", "/api/notes/FU0", note) == (200, None) and ask("poc", "POST", "/api/notes/FU1", note) == (403, "Not your flat: FU1")
    assert ask("lead", "POST", "/api/notes/FU0", note) == ask("rm", "POST", "/api/notes/FU0", note) == look       # rm has no Forms row


def test_refresh_is_admin_only():
    from backend.api import units as api_units
    throwaway.reset()
    seed_forms_user("rm@openhouse.in", supplycrm_access={"tracker": "full"})
    seed_forms_user("ad@openhouse.in", is_admin=True)
    real, calls = api_units._flats.refresh, []
    api_units._flats.refresh = lambda: calls.append(1)      # no portal read in the test
    try:
        assert client.post("/api/units/refresh", headers=bearer_for("rm@openhouse.in")).status_code == 403 and not calls
        assert client.post("/api/units/refresh", headers=bearer_for("ad@openhouse.in")).status_code == 200 and calls == [1]
    finally:
        api_units._flats.refresh = real


def test_every_write_needs_full():
    """Every write route of ours, for an RM and a manager on the defaults, someone given Read everywhere and someone given Full everywhere:
    refused with the page's own answer, or on to the route's own rules. A new route is in here by itself."""
    throwaway.reset()
    seed_forms_user("rm@openhouse.in", name="Ravi")
    seed_forms_user("mgr@openhouse.in", name="Mona", is_manager=True)
    seed_forms_user("read@openhouse.in", name="Reader", is_manager=True, supplycrm_access=dict.fromkeys(access.SETTINGS, "read"))
    seed_forms_user("full@openhouse.in", name="Fuller", is_manager=True, supplycrm_access=dict.fromkeys(access.SETTINGS, "full"))
    seed_forms_user("ad@openhouse.in", name="Ad", is_admin=True)
    text, none = config.READ_ONLY_TEXT, "You don't have access to this page"
    assert text == "READ ONLY FOR YOU AS OF NOW", text
    writes = [(m, r.rule) for r in app.url_map.iter_rules() for m in r.methods - {"GET", "HEAD", "OPTIONS"}
              if r.rule.startswith("/api/") and not r.rule.startswith(("/api/direct/", "/api/cp/", "/api/auth/"))]
    assert len(writes) >= 17, writes

    def want(rule):       # for (an RM's defaults, a manager's, Read, Full); None = past the page's check
        if rule == "/api/units/refresh":
            return ("forbidden",) * 4                          # a job control: admins only
        if rule.startswith("/api/users"):
            return (none,) * 4                                 # never granted
        if rule.startswith(("/api/forms/admin/", "/api/forms/visit/update/", "/api/forms/visit/notify/")):
            shut = "This saves on the live site only"              # the Supply Tracker's Edit: its level, then FORMS_OPEN
            return shut, text, text, shut
        if rule.startswith("/api/forms/"):
            return (none,) * 4                                 # by Forms' own allowed_forms, and closed until FORMS_OPEN (test_forms_base)
        if rule.startswith("/api/external/"):
            return (None,) * 4                                 # the portals' own key, no person
        if rule.startswith("/api/matches"):
            return none, none, text, text                      # Read is the most that can be given
        return (none, none, text, None) if rule.startswith(("/api/analytics", "/api/approvals")) else (None, text, text, None)
    named = {"ref": "F1", "uid": "F1", "field": "pricing_comments", "name": "cp"}
    for method, rule in writes:
        url = re.sub(r"<(?:int:)?(\w+)>", lambda m: named.get(m[1], "1"), rule)
        for who, expected in zip(("rm", "mgr", "read", "full"), want(rule)):
            r = client.open(url, method=method, headers=bearer_for(f"{who}@openhouse.in"), json={})
            error = (r.get_json(silent=True) or {}).get("error")
            assert (r.status_code, error) == (403, expected) if expected else error not in (text, none, "This saves on the live site only"), (method, rule, who, r.status_code, error)
    upload = client.post("/api/notes/upload-ticket", json={}, headers=bearer_for("ad@openhouse.in")).get_json()
    assert upload["error"] == "File uploads are not configured", upload                 # an admin is past it too
    ticketed = client.post("/api/price-checks/F1/submit", json={}, headers={"X-Supply-Ticket": "x"})
    assert ticketed.status_code == 401, ticketed.get_json()                             # the Tracker's tickets are judged on their own


def test_admin_sees_everything():
    seed_world()
    seed_forms_user("ad@openhouse.in", is_admin=True)
    refresh_flats()
    H.clear(); H.update(bearer_for("ad@openhouse.in"))
    from backend.api import units as api_units
    first, rows = all_pages("/api/units?sort=uid:asc")
    assert first["total"] == len(rows) == sum(map(units_api.supply, api_units._data()["units"]))   # every supply flat
    csv_rows = client.get("/api/units/export.csv?sort=uid:asc", headers=H).get_data(as_text=True).strip().splitlines()[1:]
    assert len(csv_rows) == len(rows), len(csv_rows)
    me = client.get("/api/auth/me", headers=H).get_json()["user"]
    assert me["pages"] == sorted(access.PAGES)
    assert client.get("/api/approvals", headers=H).status_code == 200          # payouts needs TMD, which tests can't reach


if __name__ == "__main__":
    test_rm_sees_only_own()
    test_exact_name_not_substring()
    test_union_of_roles()
    test_forms_team_and_tracker_name()
    test_team_field_exec()
    test_team_only_for_managers()
    test_direct_manager_by_city()
    test_cp_rules()
    test_admin_sees_all_and_pages()
    test_defaults()
    test_levels()
    test_settings()
    test_section_rows()
    test_manager_is_the_forms_flag()
    test_hidden_tracker_shows_no_flats()
    test_cp_team_recursive()
    test_every_list_matches_its_scope()
    test_granted_approvals_are_company_wide()
    test_an_rm_saves_on_their_own_dashboards()
    test_refresh_is_admin_only()
    test_every_write_needs_full()
    test_admin_sees_everything()
    throwaway.reset()
    print("ok")
