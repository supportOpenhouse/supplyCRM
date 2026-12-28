"""Self-check for the combined Logs page (services/logs.py, api/logs.py) on the throwaway DB. Run: python -m backend.tests.test_logs"""
import csv
import io
from datetime import date, datetime, timedelta

from psycopg2.extras import Json

from backend.api import logs as api_logs
from backend.api import units as api_units
from backend.app import create_app
from backend.services import logs
from backend.services.units import IST
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user, seed_rm
from backend.tests.throwaway import bearer, seed

throwaway.use()
client = create_app().test_client()
ADMIN, ASHA = "boss@openhouse.in", "asha@openhouse.in"
NEWEST = ["p-loan", "d-night", "p-night", "c-flag", "c-edit", "c-offer", "d-bank", "p-lan", "d-sync1", "p-start", "d-sync2"]


def setup():
    """The action is the row's name (d- = Direct, c- = CP, p- = Properties), so a list of actions says which rows came. Times are IST."""
    throwaway.reset()
    seed_forms_user(ADMIN, name="Boss B", is_admin=True); seed_forms_user("rm@openhouse.in", name="Rm R")
    seed_direct_user("Asha@openhouse.in", name="Asha K")
    rm = seed_rm("ASHA@openhouse.in", name="Asha K")["id"]
    cp = seed("cp", "channel_partners", name="Pavan P", phone="1", cp_code="CP77")["id"]
    sub = seed("cp", "submissions", cp_id=cp, society_name="S", public_id="S1")["id"]
    seed("props", "properties", uid="OHGD1", city="Gurgaon", society_name="S", tower_no="T", unit_no="1", assigned_by="Asha K", schedule_submitted_at="2026-12-01")

    direct = lambda action, at, who, uid, kind="inventory", **kw: seed("direct", "activity_log", action=action, created_at=f"2026-12-{at}+05:30", actor_email=who, entity_id=uid, entity_type=kind, **kw)
    direct("d-night", "20 23:59:30", ASHA, "OHGD1", field="status", before_value="New", after_value="Called back")
    direct("d-sync1", "20 00:00:01", "apps-script:direct-inventory:batch-1/7", None, "sheet")
    direct("d-sync2", "19 23:59", "apps-script:direct-inventory:batch-2/7", None, "sheet")
    direct("d-bank", "20 09:00", ASHA, "D2", field="bank_account", before_value="987654", after_value="987655")

    seed("cp", "activity_log", action="c-edit", category="submission", actor_type="rm", actor_id=rm, entity_uid="S1", entity_type="submission", entity_id=sub,
         created_at="2026-12-20 11:00+05:30", details=Json({"to": "Offer"}))
    event = lambda kind, at, text, **who: seed("cp", "submission_events", submission_id=sub, kind=kind, text=text, created_at=f"2026-12-20 {at}+05:30", **who)
    event("c-twin", "11:00", "the same edit again", actor_rm_id=rm)
    event("c-flag", "11:00", "Unit flagged 100%_sure", actor_rm_id=rm)
    event("c-offer", "10:00", "offer made", to_status="Offer", actor_cp_id=cp)

    props = lambda action, at, uid, app, name, email, details: seed("props", "activity_logs", action=action, category="visit", created_at=f"2026-12-{at}", uid=uid, dashboard=app,
                                                                    actor_name=name, actor_email=email, details=Json(details))
    props("p-start", "20 00:00", "ohgd1", "Forms", "Asha K", "asha@OPENHOUSE.in", {"occupancy_status": "Vacant", "company": "Acme Homes"})
    props("p-night", "20 23:59", "P2", "Supply Tracker", "=1+1", None, {"field": "price", "old": 90, "new": 95})
    props("p-lan", "20 08:00", "P3", "Forms", "Zed", "zed@openhouse.in", {"field": "LAN", "value": "55512345", "note": "beside it"})
    props("p-loan", "21 00:00", "OLD1", "Forms", "Zed", "zed@openhouse.in", {"changes": [{"Loan_Bank": {"old": "Quietbank"}, "city": "Noida"}]})


def find(sort="at", desc=True, n=99, **f):
    return logs.rows(logs.find(f, sort, desc, n)[1])


def names(q=None, **f):
    return [r["action"] for r in find(**f, q=q)]


def test_one_list():
    """Newest first; c-twin is left out, c-flag and c-offer stay."""
    out = find()
    assert [r["action"] for r in out] == NEWEST, out
    assert all(r["at"].utcoffset() == timedelta(hours=5, minutes=30) for r in out)
    by = {r["action"]: r for r in out}
    of = lambda a: [by[a][k] for k in ("app", "uid", "actor", "email", "action", "category")]
    assert of("d-night") == ["Direct", "OHGD1", "Asha K", ASHA, "d-night", "inventory"], by["d-night"]
    assert of("c-edit") == ["CP", "S1", "Asha K", "ASHA@openhouse.in", "c-edit", "submission"], by["c-edit"]
    assert of("c-offer") == ["CP", "S1", "Pavan P", "CP77", "c-offer", "submission"], by["c-offer"]
    assert of("p-start") == ["Forms", "ohgd1", "Asha K", "asha@OPENHOUSE.in", "p-start", "visit"], by["p-start"]
    assert [by[a]["at"] for a in ("c-edit", "p-lan")] == [datetime(2026, 12, 20, h, tzinfo=IST) for h in (11, 8)]


def test_people():
    o = logs.options()
    people = dict(o["people"])
    partner = next(w for w in people if w.startswith("cp:"))
    assert people == {ASHA: f"Asha K · {ASHA}", "zed@openhouse.in": "Zed · zed@openhouse.in", "=1+1": "=1+1", "apps-script": "Apps Script Sync", partner: "Pavan P · CP77"}, people
    assert len(o["people"]) == len(people) and [a["app"] for a in o["apps"]] == ["Direct", "CP", "Forms", "Supply Tracker"], o
    assert o["apps"][1] == {"app": "CP", "actions": ["c-edit", "c-flag", "c-offer"], "categories": ["submission"], "actors": [ASHA, partner]}
    assert names(actor=[ASHA]) == ["d-night", "c-flag", "c-edit", "d-bank", "p-start"]
    assert names(actor=["apps-script", partner]) == ["c-offer", "d-sync1", "d-sync2"]


def test_filters():
    assert names(app=["Supply Tracker", "Direct"]) == ["d-night", "p-night", "d-bank", "d-sync1", "d-sync2"]
    assert names(action=["c-offer", "p-lan"]) == ["c-offer", "p-lan"] and names(category=["visit"]) == ["p-loan", "p-night", "p-lan", "p-start"]
    assert names(app=["Direct", "CP"], category=["inventory", "submission"], actor=[ASHA], action=["d-bank", "c-edit", "p-start"]) == ["c-edit", "d-bank"]
    d = date(2026, 12, 20)
    assert names(**{"from": d, "to": d}) == NEWEST[1:-1] and names(**{"from": d}) == NEWEST[:-1] and names(to=d) == NEWEST[1:]
    assert names("ASHA called") == ["d-night"] and names("s1 pavan offer") == ["c-offer"] and names("asha pavan") == []
    assert names("0%_s") == ["c-flag"] and names("%") == ["c-flag"] and names("as_a") == names("as%a") == []


def test_sorts_and_pages():
    for sort in logs.SORTS:
        for desc in (True, False):
            total, keys = logs.find({}, sort, desc, 99)
            out = logs.rows(keys)
            key = lambda r: r["at"] if sort == "at" else (r["actor"] or r["email"] or "").lower() if sort == "actor" else (r[sort] or "").lower()
            want = sorted(sorted(out, key=lambda r: r["at"], reverse=True), key=key, reverse=desc)
            assert total == len(set(keys)) == len(NEWEST) and [(key(r), r["at"]) for r in out] == [(key(r), r["at"]) for r in want], (sort, desc)
            for n in (3, 6):
                assert logs.find({}, sort, desc, n) == (total, keys[:n]), (sort, desc, n)


def test_hidden():
    by = {r["action"]: r["details"] for r in find()}
    assert by["p-loan"] == {"changes": [{"Loan_Bank": "hidden", "city": "Noida"}]} and by["p-lan"] == {"field": "LAN", "value": "hidden", "note": "hidden"}, by
    assert [by["d-bank"][k] for k in ("field", "before_value", "after_value")] == ["bank_account", "hidden", "hidden"], by["d-bank"]
    assert by["p-start"] == {"occupancy_status": "Vacant", "company": "Acme Homes"} and by["d-night"]["after_value"] == "Called back"
    for secret in ("987654", "987655", "55512345", "beside", "Quietbank"):
        assert names(secret) == [], secret
    assert names("vacant") == names("acme") == ["p-start"]


def get(path="", who=ADMIN, code=200):
    r = client.get(f"/api/logs{path}", headers=bearer(who))
    assert r.status_code == code, (path, r.status_code, r.get_data(as_text=True))
    return r


def test_api():
    api_units._flats.refresh(); api_logs._options.refresh()
    d = get().get_json()
    assert [i["action"] for i in d["items"]] == NEWEST and (d["total"], d["page"], d["pages"]) == (11, 1, 1), d
    unit = {i["action"]: i["unit"] for i in d["items"]}
    assert unit["d-night"] and unit["p-start"] and not (unit["p-loan"] or unit["d-bank"] or unit["d-sync1"]), unit
    assert [i["action"] for i in get("?app=CP|Forms&from=2026-12-20&to=2026-12-20&q=asha&sort=action:asc").get_json()["items"]] == ["c-edit", "c-flag", "p-start"]
    assert get("/options").get_json() == logs.options()
    for bad in ("?sort=details:asc", "?sort=at:up", "?from=20-12-2026", "/export.csv?to=soon"):
        assert get(bad, code=400).get_json()["error"], bad
    for path in ("", "/options", "/export.csv"):
        get(path, who="rm@openhouse.in", code=403)
    size, logs.PAGE_SIZE = logs.PAGE_SIZE, 2
    try:
        pages = [get(f"?page={p}").get_json() for p in range(1, 7)]
    finally:
        logs.PAGE_SIZE = size
    assert [i["action"] for p in pages for i in p["items"]] == NEWEST and [(p["page"], p["pages"], p["total"]) for p in pages] == [(n, 6, 11) for n in range(1, 7)]


def test_csv():
    head, *body = csv.reader(io.StringIO(get("/export.csv").get_data(as_text=True)))
    assert head == api_logs.CSV_HEADER and [r[5] for r in body] == NEWEST
    by = {r[5]: r for r in body}
    assert by["d-night"][0] == "2026-12-20 23:59:30" and by["p-start"][0] == "2026-12-20 00:00:00"
    assert by["p-night"][3] == "'=1+1" and not any(c.startswith("=") for r in body for c in r)
    assert [by[a][7:10] for a in ("d-night", "p-night", "d-bank", "p-start")] == [["status", "New", "Called back"], ["price", "90", "95"], ["bank_account", "hidden", "hidden"], ["", "", ""]]


def test_row_without_app():
    """activity_logs.dashboard may be NULL: one such row must not break the filters. Last, because it adds a row."""
    seed("props", "activity_logs", action="p-noapp", category="visit")
    assert "p-noapp" in names() and any("p-noapp" in a["actions"] for a in logs.options()["apps"])


if __name__ == "__main__":
    setup()
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
    print("ok")
