"""Self-check for the Tracker rules (services/tracker.py) and LEGACY rows in units.fetch (throwaway DB).
Run: python -m backend.tests.test_tracker"""
import re
from datetime import datetime, timedelta, timezone

from backend import config
from backend.api import units as api_units
from backend.services import tracker, units as u
from backend.tests import throwaway
from backend.tests.test_units import NOW, rec
from backend.tests.throwaway import one, seed

RAHOOL = "rahool@openhouse.in"


FULL = {"access": {"tracker": "full"}}
ROLES = {"commenter": FULL, "manager": {**FULL, "is_manager": True}, "admin": {"is_admin": True}}    # the Forms row that gives each


def person(role=None, email="p@openhouse.in", direct=None, forms=None, name="Google Name", tracker=None):
    if role or forms is not None:
        forms = {"id": 1, "name": None, "is_admin": False, "is_super": False, "is_manager": False, "is_top_manager": False, "managed_team": [], "access": None,
                 **ROLES[role or "commenter"], **(forms or {})}
    return {"email": email, "name": name, "direct": direct, "tracker": tracker and {"role": tracker}, "forms": forms, "cp": None}


def raises(exc, fn):
    try:
        fn()
    except exc as e:
        return e
    raise AssertionError(f"{exc.__name__} not raised")


def test_role():
    assert [tracker.role(person(r)) for r in ("commenter", "manager", "admin")] == ["commenter", "manager", "admin"]
    assert tracker.role(person("commenter", forms={"is_top_manager": True})) == "manager"
    # the level doesn't change the role: on Read, require_page refuses the save and the screen still draws the controls, greyed
    assert tracker.role(person("manager", forms={"access": {"tracker": "read"}})) == "manager" and tracker.role(person("commenter", forms={"access": None})) == "commenter"
    assert tracker.role(person("admin", forms={"access": {}})) == "admin"
    # neither the Tracker's own user list nor a Direct role gives rights here
    for t in ("admin", "manager", "viewer"):
        assert tracker.role(person(tracker=t)) == tracker.role(person("commenter", tracker=t)) == "commenter"
    assert tracker.role(person(direct={"id": 1, "role": "admin", "cities": []})) == "commenter"


def test_may():
    COMM, MGR = "Commenters can only edit comments and status", "Managers can edit comments, status, and POC only"
    OFFER, SCORE = "Only admins can edit offer price", "Only Rahool can edit Property Score / Price Score"
    want = {   # field: (commenter, manager, admin)
        "status_override": (None, None, None),
        "offer_price": (OFFER, OFFER, None),
        "supply_dash_brokerage": (None, None, None),
        "followup_date": (None, None, None),
        "pricing_comments": (None, None, None),
        "assigned_by": (COMM, None, None),
        "is_high_priority": (COMM, MGR, None),
        "property_score": (SCORE, SCORE, SCORE),
        "price_score": (SCORE, SCORE, SCORE),
        "notes": (None, None, None),
    }
    people_ = [person("commenter"), person("manager"), person("admin")]
    for field, row in want.items():
        got = tuple(tracker.may(p, field) for p in people_)
        assert got == row, (field, got)
    # Rahool: scores in any role, and the role lists are skipped for them.
    for role in ("commenter", "manager", "admin"):
        assert tracker.may(person(role, email=RAHOOL), "property_score") is None and tracker.may(person(role, email=RAHOOL), "price_score") is None
    assert tracker.may(person("commenter", email=RAHOOL), "offer_price") == OFFER           # offer only if admin
    assert tracker.may(person("admin", email=RAHOOL), "offer_price") is None
    raises(ValueError, lambda: tracker.may(person("admin"), "poc_comments"))               # not ported


def test_actor_stamp():
    assert tracker.actor(person("commenter", forms={"name": "Asha K"})) == ("p@openhouse.in", "Asha K")
    assert tracker.actor(person("commenter")) == ("p@openhouse.in", "Google Name")
    assert tracker.actor(person("commenter", forms={"name": " "})) == ("p@openhouse.in", "Google Name")   # blank Forms name
    assert tracker.actor(person("commenter", forms={"name": None}, name="")) == ("p@openhouse.in", "p@openhouse.in")
    s = tracker.stamp()
    assert re.fullmatch(r"\d\d/\d\d/\d{4}, \d\d:\d\d:\d\d", s), s
    ist = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    assert abs(datetime.strptime(s, "%d/%m/%Y, %H:%M:%S") - ist.replace(tzinfo=None)) < timedelta(seconds=5)


def flat_with(*recs):
    return u.merge(list(recs), {}, {}, NOW)


def test_target():
    real = api_units._data
    mine = flat_with(rec("D", "OH1", "Qualified", owner="Somebody"),
                     rec("F", "F1", "Lost", lead_id="OH1", days=40, owner="Asha K", field_exec=None, legacy=False),
                     rec("F", "F2", "Negotiation", lead_id="OH1", days=2, owner="Asha K", field_exec="Fe", legacy=False))
    theirs = flat_with(rec("F", "F9", "Negotiation", tower="B", owner="Other", field_exec=None, legacy=False))
    handed = flat_with(rec("F", "F3", "Lost", tower="D", days=40, owner="Asha K", field_exec=None, legacy=False),     # Asha's old visit
                       rec("F", "F4", "Negotiation", tower="D", days=2, owner="Other", field_exec=None, legacy=False))
    teamed = flat_with(rec("F", "F6", "Lost", tower="E", days=40, owner="Ravi", field_exec=None, legacy=False),
                       rec("F", "F5", "Negotiation", tower="E", days=2, owner="Other", field_exec="Ravi", legacy=False))
    bare = flat_with(rec("D", "OH5", "New", tower="C", owner="Asha K"))
    by_ref = {r["ref"].upper(): f for f in (mine, theirs, handed, teamed, bare) for r in f["records"]}
    api_units._data = lambda: {"by_ref": by_ref}
    try:
        asha = person("commenter", forms={"name": "Asha K"})
        assert tracker.target(asha, "oh1") == {"uid": "F2", "legacy": False, "assigned_by": "Asha K", "field_exec": "Fe"}   # the current visit
        assert tracker.target(asha, "F1")["uid"] == "F2"
        raises(PermissionError, lambda: tracker.target(asha, "F9"))                          # outside their scope: 403
        assert tracker.target(person("admin"), "F9")["uid"] == "F9"
        raises(PermissionError, lambda: tracker.target(asha, "F3"))                          # sees the flat (old record) but the current one isn't hers
        raises(PermissionError, lambda: tracker.target(asha, "F5"))
        lead = person("manager", forms={"name": "Lead", "managed_team": [" Ravi "]})
        assert tracker.target(lead, "F6")["uid"] == "F5"                                     # field exec in their team
        raises(PermissionError, lambda: tracker.target(lead, "F4"))
        ex = person("commenter", forms={"name": "Lead", "managed_team": [" Ravi "]})         # a manager made an RM: the team is gone
        raises(PermissionError, lambda: tracker.target(ex, "F6"))
        raises(LookupError, lambda: tracker.target(person("admin"), "OH5"))                 # no Forms record yet
        raises(LookupError, lambda: tracker.target(person("admin"), "NOPE"))
    finally:
        api_units._data = real


def test_log():
    throwaway.use(); throwaway.reset()
    run = tracker.log("U1", "poc_changed", "assignment", {"field": "poc", "old": "A", "new": "B"}, person("manager", forms={"name": "Asha K"}))
    conn = throwaway._connect("props")
    with conn, conn.cursor() as cur:
        run(cur)
        cur.execute("SELECT action, category, actor_email, actor_name, dashboard, details::text AS d FROM activity_logs WHERE uid = 'U1'")
        r = cur.fetchone()
    conn.close()
    assert (r["action"], r["category"], r["actor_email"], r["actor_name"], r["dashboard"]) == ("poc_changed", "assignment", "p@openhouse.in", "Asha K", "Supply CRM")
    keys = re.findall(r'"(\w+)":', r["d"])
    assert sorted(keys) == sorted(["field", "old", "new", "source", "timestamp_ist"]), keys
    details = one("props", "SELECT details FROM activity_logs WHERE uid = 'U1'")["details"]
    assert details["source"] == "supply_crm" and re.fullmatch(r"\d\d/\d\d/\d{4}, \d\d:\d\d:\d\d", details["timestamp_ist"])
    # key order as handed to psycopg (jsonb itself sorts keys): the caller's first, source and timestamp last
    captured = []
    real = tracker.writes.props_log
    tracker.writes.props_log = lambda *a, **kw: captured.append((a, kw))
    try:
        tracker.log("U1", "x", "y", {"b": 1, "a": 2}, person("admin"))
    finally:
        tracker.writes.props_log = real
    (args, kw), = captured
    assert list(args[5]) == ["b", "a", "source", "timestamp_ist"] and kw == {"dashboard": "Supply CRM"}, (args, kw)
    throwaway.reset()


def test_legacy_upsert():
    throwaway.use(); throwaway.reset()
    conn = throwaway._connect("props")
    with conn, conn.cursor() as cur:
        assert tracker.legacy_value(cur, "LEGACY-0001", "offer_price") is None
        tracker.legacy_upsert("LEGACY-0001", "offer_price", "90")(cur)
        assert tracker.legacy_value(cur, "LEGACY-0001", "offer_price") == "90"
        cur.execute("SELECT updated_at FROM legacy_edits WHERE uid = 'LEGACY-0001'")
        first = cur.fetchone()["updated_at"]
    with conn, conn.cursor() as cur:
        tracker.legacy_upsert("LEGACY-0001", "offer_price", None)(cur)                     # cleared = '', never NULL
        assert tracker.legacy_value(cur, "LEGACY-0001", "offer_price") == ""
        tracker.legacy_upsert("LEGACY-0001", "is_high_priority", True)(cur)
        assert tracker.legacy_value(cur, "LEGACY-0001", "is_high_priority") == "true"
        cur.execute("SELECT count(*) AS n, max(updated_at) AS at FROM legacy_edits")
        r = cur.fetchone()
    conn.close()
    assert r["n"] == 2 and r["at"] >= first
    utc_now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert abs(first - utc_now) < timedelta(minutes=1), (first, utc_now)                   # NOW() = naive UTC
    # an error in the read propagates (here: the transaction is already aborted)
    conn = throwaway._connect("props")
    with conn.cursor() as cur:
        raises(Exception, lambda: cur.execute("SELECT nope FROM legacy_edits"))
        raises(Exception, lambda: tracker.legacy_value(cur, "LEGACY-0001", "offer_price"))
    conn.close()
    throwaway.reset()


SHEET = [{"uid": "LEGACY-0001", "isLegacy": True, "source": "99acres", "demandPrice": "150", "ownerName": "Seller S", "contactNo": "9876543210",
          "city": "Gurgaon", "society": "Mapsko Paradise", "unitNo": "404", "towerNo": "", "configuration": "3", "areaSqft": "1340",
          "fieldExec": "", "assignedBy": "Asha K", "visitSubmittedAt": "Yes", "statusOverride": "Negotiation", "offerPrice": "140", "leadId": ""},
         {"uid": "LEGACY-0002", "city": "Noida", "society": "Ace", "unitNo": "Test 1", "assignedBy": "X", "statusOverride": "Negotiation"}]


class FakeResponse:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise u.requests.HTTPError(f"{self.status_code}")

    def json(self):
        return self.data


def test_legacy_rows():
    throwaway.use(); throwaway.reset()
    real_get, real_url, calls = u.requests.get, config.LEGACY_SHEET_URL, []
    u.requests.get = lambda url, timeout: calls.append((url, timeout)) or FakeResponse(SHEET)
    try:
        config.LEGACY_SHEET_URL = ""
        assert not [r for r in u.fetch()["records"] if r.get("legacy")] and calls == []       # no sheet URL, no legacy rows
        config.LEGACY_SHEET_URL = "https://sheet.example/legacy.json"
        seed("props", "legacy_edits", uid="LEGACY-0001", field="status_override", value="Token Requested")
        seed("props", "legacy_edits", uid="LEGACY-0001", field="followup_dates", value='[{"date":"2026-12-20","set_by":"a@b","set_at":"x"}]')
        seed("props", "legacy_edits", uid="LEGACY-0009", field="offer_price", value="1")    # a row the sheet doesn't have: ignored
        raw = u.fetch()
        recs = raw["records"]
        assert calls == [("https://sheet.example/legacy.json", 20)]
        legacy = [r for r in recs if r.get("legacy")]
        assert [r["ref"] for r in legacy] == ["LEGACY-0001"], legacy                          # without_tests drops the 'Test 1' unit
        r = legacy[0]
        assert (r["kind"], r["status"], r["stage"], r["owner"], r["field_exec"]) == ("F", "Token Requested", "Token", "Asha K", None), r
        assert (r["ask"], r["offer"], r["area"], r["unit"], r["tower"], r["seller"], r["phone"]) == (15_000_000, 14_000_000, 1340, "404", "", "Seller S", "9876543210"), r
        assert r["follow_up"].isoformat() == "2026-12-20" and r["lead_id"] is None
        seed("props", "properties", uid="F1", city="Noida", society_name="Ace", tower_no="A", unit_no="1")
        assert [x["legacy"] for x in u.fetch()["records"] if x["ref"] == "F1"] == [False]
        # one LEGACY record re-read after a write: legacy_edits now, the sheet row from fetch() (never downloaded again)
        def no_network(*a, **k):
            raise AssertionError("fetch_one downloaded the sheet")
        u.requests.get = no_network
        seed("props", "legacy_edits", uid="LEGACY-0001", field="offer_price", value="141")
        got = u.fetch_one("F", "LEGACY-0001", raw)
        assert [(x["ref"], x["status"], x["offer"], x["legacy"]) for x in got] == [("LEGACY-0001", "Token Requested", 14_100_000, True)], got
        assert u.fetch_one("F", "LEGACY-0404", raw) == []
        # the same through a worker's cache: a LEGACY write (supplycrm_changes) is applied while the sheet is down
        from backend.api import units as api_units
        u.requests.get = lambda url, timeout: FakeResponse(SHEET)
        api_units._flats.refresh()
        u.requests.get = no_network
        seed("props", "legacy_edits", uid="LEGACY-0001", field="assigned_by", value="Ravi R")
        seed("direct", "supplycrm_changes", kind="F", ref="LEGACY-0001")
        flat = api_units._data()["by_ref"]["LEGACY-0001"]
        assert [r["owner"] for r in flat["records"] if r["ref"] == "LEGACY-0001"] == ["Ravi R"], flat
        # a sheet error fails the load
        u.requests.get = lambda url, timeout: FakeResponse(None, 500)
        raises(u.requests.HTTPError, u.fetch)
    finally:
        u.requests.get, config.LEGACY_SHEET_URL = real_get, real_url
        throwaway.reset()


if __name__ == "__main__":
    for f in (test_role, test_may, test_actor_stamp, test_target, test_log, test_legacy_upsert, test_legacy_rows):
        f()
    print("ok")
