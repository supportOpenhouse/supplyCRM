"""Self-check for the combined logs. Run: python -m backend.tests.test_logs (needs the throwaway DB for the last test)"""
from datetime import datetime, timedelta, timezone

from backend.services import logs
from backend.services.units import IST
from backend.tests import throwaway
from backend.tests.throwaway import seed

T = datetime(2026, 12, 20, 12, 0, tzinfo=IST)


def r(app, minutes):
    return {"at": T + timedelta(minutes=minutes), "app": app, "action": "a", "actor": None, "ref": None, "details": {}}


def test_merge_order():
    a, b, c = [r("Direct", 5), r("Direct", 1)], [r("CP", 4), r("CP", 2)], [r("Properties", 3), r("Properties", 0)]
    out = logs.merge([a, b, c], 4)
    assert [x["at"] for x in out] == [T + timedelta(minutes=m) for m in (5, 4, 3, 2)]
    assert len(logs.merge([a, b, c], 50)) == 6
    # the same moment stored naive-UTC (CP-style) and naive-IST (Properties) comes out equal
    utc, ist = logs.ist(datetime(2026, 12, 20, 6, 30), timezone.utc), logs.ist(datetime(2026, 12, 20, 12, 0), IST)
    assert utc == ist and utc.utcoffset() == ist.utcoffset() == timedelta(hours=5, minutes=30)
    assert logs.ist(datetime(2026, 12, 20, 6, 30, tzinfo=timezone.utc)) == ist


def test_page_from_four_tables():
    throwaway.use(); throwaway.reset()
    sub = seed("cp", "submissions", cp_id=seed("cp", "channel_partners", name="P", phone="1", cp_code="C1")["id"], society_name="S")
    seed("direct", "activity_log", entity_type="inventory", entity_id="D1", action="note", actor_email="a@x", created_at="2026-12-20 10:00+05:30")
    seed("cp", "activity_log", actor_type="rm", actor_id=7, action="edit", category="c", entity_uid="C1", created_at="2026-12-20 09:00+05:30")
    seed("cp", "submission_events", submission_id=sub["id"], kind="status", to_status="Offer", actor_rm_id=7, created_at="2026-12-20 08:00+05:30")
    seed("props", "activity_logs", uid="P1", action="visit", category="v", actor_email="p@x", dashboard="Forms", created_at="2026-12-20 07:00")
    out = logs.page(None, 10, {})
    assert [x["app"] for x in out] == ["Direct", "CP", "CP", "Properties"], out
    assert [x["ref"] for x in out] == ["D1", "C1", str(sub["id"]), "P1"]
    assert out[3]["at"] == datetime(2026, 12, 20, 7, 0, tzinfo=IST)
    assert [x["app"] for x in logs.page(datetime(2026, 12, 20, 9, 30, tzinfo=IST), 10, {})] == ["CP", "CP", "Properties"]
    assert [x["ref"] for x in logs.page(None, 10, {"app": "Properties", "dashboard": "Forms"})] == ["P1"]
    assert logs.page(None, 10, {"app": "Properties", "dashboard": "Nope"}) == []
    assert [x["ref"] for x in logs.page(None, 10, {"actor": "a@x"})] == ["D1"]
    assert [x["ref"] for x in logs.page(None, 10, {"action": "edit"})] == ["C1"]
    assert len(logs.page(None, 2, {})) == 2


def test_sensitive_hidden():
    throwaway.use(); throwaway.reset()
    from psycopg2.extras import Json
    seed("props", "activity_logs", uid="P1", action="resubmit", category="v", actor_email="p@x", dashboard="Forms", created_at="2026-12-20 07:00",
         details=Json({"changes": {"loan_account_number": {"old": "1", "new": "2"}, "city": {"old": "A", "new": "B"}}}))
    seed("direct", "activity_log", entity_type="inventory", entity_id="D1", action="edit", field="bank_account", before_value="1", after_value="2",
         created_at="2026-12-20 10:00+05:30")
    out = {x["app"]: x["details"] for x in logs.page(None, 10, {})}
    assert out["Properties"] == {"changes": {"loan_account_number": "hidden", "city": {"old": "A", "new": "B"}}}, out
    assert out["Direct"]["before"] == out["Direct"]["after"] == "hidden" and out["Direct"]["field"] == "bank_account", out
    assert logs.hide([{"UPI_id": 1, "x": [{"kyc": 2, "ok": 3}]}]) == [{"UPI_id": "hidden", "x": [{"kyc": "hidden", "ok": 3}]}]


if __name__ == "__main__":
    test_sensitive_hidden()
    test_merge_order()
    test_page_from_four_tables()
    print("ok")
