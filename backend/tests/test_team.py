"""Self-check for the Team page (api/team.py) on the throwaway DB. Run: python -m backend.tests.test_team"""
from psycopg2.extras import Json

from backend.api import auth
from backend.app import create_app
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user
from backend.tests.throwaway import one, seed

throwaway.use()
client = create_app().test_client()


def H(email):
    return {"Authorization": "Bearer " + auth._issue_jwt({"email": email, "name": "x"})}


def setup():
    throwaway.use(); throwaway.reset()
    seed_forms_user("admin@openhouse.in", name="Boss B"); seed("props", "dashboard_users", email="admin@openhouse.in", name="Boss B", role="admin")
    seed_direct_user("admin@openhouse.in", role="admin")
    seed_forms_user("lead@openhouse.in", name="Lead L", managed_team=Json([" Ravi ", "", "Sita"]))
    seed("props", "dashboard_users", email="lead@openhouse.in", name="Lead L", role="manager")
    seed_forms_user("lead2@openhouse.in", name="Alpha A", managed_team=Json([])); seed("props", "dashboard_users", email="lead2@openhouse.in", name="x", role="manager")
    seed_forms_user("blank@openhouse.in", name="  "); seed("props", "dashboard_users", email="blank@openhouse.in", name="x", role="manager")
    seed_forms_user("com@openhouse.in", name="Com C"); seed("props", "dashboard_users", email="com@openhouse.in", name="Com C", role="commenter")
    seed_forms_user("free@openhouse.in", name="Free F")                      # no dashboard row: a candidate
    seed("props", "dashboard_users", email="nof@openhouse.in", name="No Forms", role="manager")


def team(email="lead@openhouse.in"):
    return one("props", "SELECT managed_team FROM users WHERE email = %s", (email,))["managed_team"]


def patch(email, **body):
    return client.patch("/api/team", json=body, headers=H(email))


def test_list_shape():
    setup()
    r = client.get("/api/team", headers=H("admin@openhouse.in"))
    assert r.status_code == 200, r.get_json()
    j = r.get_json()
    assert [m["name"] for m in j["managers"]] == ["Alpha A", "Lead L"], j        # blank name and no-Forms-row skipped, sorted
    lead = j["managers"][1]
    assert lead["email"] == "lead@openhouse.in" and lead["employees"] == ["Ravi", "Sita"], lead
    assert j["candidates"] == ["Com C", "Free F"], j["candidates"]              # not managers / admins


def test_add_remove_and_log():
    setup()
    r = patch("admin@openhouse.in", managerEmail="Lead@openhouse.in", employee="Tara", action="add")
    assert r.status_code == 200, r.get_json()
    assert team() == ["Ravi", "Sita", "Tara"], team()
    assert patch("admin@openhouse.in", managerEmail="lead@openhouse.in", employee="sita", action="remove").status_code == 200
    assert team() == ["Ravi", "Tara"], team()
    row = one("props", "SELECT action, category, dashboard, actor_email, details FROM activity_logs WHERE uid = 'lead@openhouse.in' ORDER BY id DESC LIMIT 1")
    assert row["action"] == "team_changed" and row["category"] == "admin" and row["actor_email"] == "admin@openhouse.in", row
    d = row["details"]
    assert d["manager"] == "lead@openhouse.in" and d["employee"] == "sita" and d["action"] == "remove" and d["source"] == "supply_crm" and d["timestamp_ist"], d


def test_duplicate_add_is_not_a_second_entry():
    setup()
    assert patch("admin@openhouse.in", managerEmail="lead@openhouse.in", employee="RAVI", action="add").status_code == 200
    assert team() == [" Ravi ", "", "Sita"], team()           # trimmed compare, nothing appended (and nothing written)


def test_errors():
    setup()
    r = patch("admin@openhouse.in", managerEmail="com@openhouse.in", employee="X", action="add")
    assert r.status_code == 400 and r.get_json()["error"] == "Target user is not a manager"
    r = patch("admin@openhouse.in", managerEmail="nof@openhouse.in", employee="X", action="add")
    assert r.status_code == 404 and r.get_json()["error"] == "Manager not found", r.get_json()
    assert patch("admin@openhouse.in", managerEmail="lead@openhouse.in", employee="X", action="swap").status_code == 400
    assert patch("admin@openhouse.in", managerEmail="lead@openhouse.in", action="add").status_code == 400
    assert team() == [" Ravi ", "", "Sita"]
    assert one("props", "SELECT count(*) n FROM activity_logs")["n"] == 0


def test_non_admin_refused():
    setup()
    for e in ("lead@openhouse.in", "com@openhouse.in"):
        assert client.get("/api/team", headers=H(e)).status_code == 403
        assert patch(e, managerEmail="lead@openhouse.in", employee="X", action="add").status_code == 403
    assert team() == [" Ravi ", "", "Sita"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
