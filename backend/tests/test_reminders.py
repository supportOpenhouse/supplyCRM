"""Self-check for the WhatsApp follow-up reminders job (services/reminders.py), throwaway DB; Interakt is never called.
Run: python -m backend.tests.test_reminders"""
import json
import os
from datetime import datetime, timedelta, timezone

from backend import jobs
from backend.services import reminders
from backend.tests import throwaway
from backend.tests.throwaway import one, seed

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
TODAY, YDAY, TOMORROW = "2026-12-23", "2026-12-22", "2026-12-24"

posts = []


class Resp:
    def __init__(self, status=201, body=None):
        self.status_code, self.ok = status, 200 <= status < 300
        self.text = json.dumps(body if body is not None else {"result": True, "id": "msg-1"})


def fake_post(url, headers=None, json=None, timeout=None):
    posts.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
    return Resp()


reminders.requests.post = fake_post


def env(**kw):
    for k in [k for k in os.environ if k.startswith(("SEND_", "TEST_"))]:
        del os.environ[k]
    os.environ.update(kw)
    reminders.config.INTERAKT_API_KEY = "abc"


def fu(d):
    return [{"date": "2026-12-01", "set_by": "x@openhouse.in", "set_at": "2026-12-01T05:00:00.000Z"},
            {"date": d, "set_by": "x@openhouse.in", "set_at": "2026-12-20T05:00:00.000Z"}]


def setup():
    throwaway.use(); throwaway.reset(); posts.clear()
    for email, name, phone, active in (("asha@openhouse.in", "Asha Kumari", "98100 00001", True),
                                       ("rahul1@openhouse.in", "Rahul Verma", "9810000002", True),
                                       ("old@openhouse.in", "Gone Person", "9810000003", False),
                                       ("dup1@openhouse.in", "Same Name", "9810000004", True),
                                       ("dup2@openhouse.in", " same name ", "9810000005", True),
                                       ("nophone@openhouse.in", "No Phone", "", True)):
        seed("props", "users", email=email, name=name, phone=phone, is_active=active)
    P = lambda uid, poc, dates, pca=None: seed("props", "properties", uid=uid, assigned_by=poc, followup_dates=json.dumps(dates), poc_comments_at=pca)
    P("A1", "Asha Kumari", fu(TODAY))                                     # due today
    P("A2", "Asha Kumari ", fu(YDAY), datetime(2026, 12, 21, 12, 0))     # comment before the date: still pending (trimmed group)
    P("A3", "Asha Kumari", fu(YDAY), datetime(2026, 12, 21, 20, 0))      # 20:00 UTC = 22 Dec 01:30 IST: cleared
    P("A4", "Asha Kumari", fu(TOMORROW))                                  # future
    P("A5", "Asha Kumari", fu(YDAY) + [{"date": "", "set_by": "x", "set_at": "y"}])   # cleared date
    P("A6", "Asha Kumari", [])
    P("R1", "Rahul", fu(TODAY))                                           # first name only: no phone (Tracker sent to Rahul Verma)
    P("G1", "Gone Person", fu(TODAY))                                     # inactive user
    P("D1", "Same Name", fu(TODAY))                                       # two active users with this name
    P("N1", "No Phone", fu(TODAY))
    P("Z1", "", fu(TODAY))                                                # no POC: not selected
    P("A7", "asha kumari", fu(TODAY))                                     # case variant = its own group, same phone
    L = lambda uid, field, value, at=datetime(2026, 12, 20, 5, 0): seed("props", "legacy_edits", uid=uid, field=field, value=value, updated_at=at)
    L("LEGACY-0001", "assigned_by", "Asha Kumari"); L("LEGACY-0001", "followup_dates", json.dumps(fu(YDAY)))
    L("LEGACY-0002", "assigned_by", "Asha Kumari"); L("LEGACY-0002", "followup_dates", "")                      # '' = []
    L("LEGACY-0003", "assigned_by", "Asha Kumari"); L("LEGACY-0003", "followup_dates", json.dumps(fu(YDAY)))
    L("LEGACY-0003", "poc_comments", "seen", datetime(2026, 12, 22, 3, 0))                                      # cleared
    L("LEGACY-0004", "followup_dates", json.dumps(fu(YDAY)))                                                    # no POC edit
    L("X-1", "assigned_by", "Asha Kumari"); L("X-1", "followup_dates", json.dumps(fu(YDAY)))                    # not LEGACY-


def by_poc(out):
    return {r["poc"]: r for r in out["results"]}


def logs():
    conn = throwaway._connect("props")
    with conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM activity_logs ORDER BY id")
        rows = cur.fetchall()
    conn.close()
    return rows


def test_selection_and_dry():
    setup(); env()   # SEND_WHATSAPP off = dry
    out = reminders.run("morning", now=NOW)
    assert out["ok"] and out["type"] == "morning" and out["template"] == "supply_tracker_auto_reminder", out
    assert out["total_followup_rows"] == 8, out          # A1 A2 R1 G1 D1 N1 A7 LEGACY-0001
    assert out["poc_count"] == 6, out
    r = by_poc(out)
    assert r["Asha Kumari"] == {"poc": "Asha Kumari", "phone": "919810000001", "count": 3, "status": "dry_run",
                                "bodyValues": ["Asha Kumari", "3"]}, r["Asha Kumari"]
    assert r["asha kumari"]["count"] == 1 and r["asha kumari"]["status"] == "dry_run"
    assert r["Rahul"]["status"] == "skipped_no_phone"
    assert r["Gone Person"]["status"] == "skipped_no_phone"
    assert r["No Phone"]["status"] == "skipped_no_phone"
    assert r["Same Name"]["status"] == "skipped_ambiguous_name"
    assert reminders.pending_uids(now=NOW)["Asha Kumari"] == ["A1", "A2", "LEGACY-0001"]
    assert posts == [] and logs() == []
    assert reminders.run("evening", now=NOW, dry=True)["template"] == "supply_tracker_pending_message"
    env(SEND_WHATSAPP="1")
    assert reminders.run("morning", now=NOW, dry=True)["results"][0]["status"] == "dry_run" and posts == [] and logs() == []


def test_send_then_once_a_day():
    setup(); env(SEND_WHATSAPP="1")
    out = reminders.run("morning", now=NOW)
    r = by_poc(out)
    assert r["Asha Kumari"]["status"] == "sent" and r["asha kumari"]["status"] == "sent", r
    assert len(posts) == 2
    p = posts[0]
    assert p["url"] == "https://api.interakt.ai/v1/public/message/" and p["timeout"] == 20
    assert p["headers"] == {"Authorization": "Basic abc", "Content-Type": "application/json"}
    assert p["json"] == {"countryCode": "+91", "phoneNumber": "9810000001", "callbackData": "supply_tracker_followup", "type": "Template",
                         "template": {"name": "supply_tracker_auto_reminder", "languageCode": "en", "bodyValues": ["Asha Kumari", "3"]}}, p["json"]
    lg = logs()
    assert len(lg) == 2
    a = lg[0]
    assert (a["uid"], a["action"], a["category"], a["actor_email"], a["actor_name"], a["dashboard"]) == \
        ("A1", "whatsapp_followup_reminder", "whatsapp", "system@openhouse.in", "Auto Reminder Bot", "Supply CRM"), a
    assert a["details"] == {"template": "supply_tracker_auto_reminder", "type": "morning", "poc": "Asha Kumari", "phone": "919810000001",
                            "count": 3, "uids": ["A1", "A2", "LEGACY-0001"],
                            "recipients": [{"name": "Asha Kumari", "phone": "919810000001", "ok": True}], "interakt_status": 201}, a["details"]
    wa = one("props", "SELECT phone, result, id, template, uid, log_id FROM wa_interakt_id ORDER BY id_seq LIMIT 1")
    assert wa == {"phone": "919810000001", "result": True, "id": "msg-1", "template": "supply_tracker_auto_reminder", "uid": "A1", "log_id": a["id"]}, wa
    # second run same kind, same IST day: nothing sent, nothing logged
    again = reminders.run("morning", now=NOW + timedelta(hours=5))
    assert {r["status"] for r in again["results"] if r["poc"] in ("Asha Kumari", "asha kumari")} == {"already_sent_today"}, again
    assert len(posts) == 2 and len(logs()) == 2
    # evening is its own run; the next day is too
    assert reminders.run("evening", now=NOW + timedelta(hours=8))["results"] and len(posts) == 4
    reminders.run("morning", now=NOW + timedelta(days=1))
    assert len(posts) == 6


def test_tracker_row_blocks_too():
    setup(); env(SEND_WHATSAPP="1")
    for poc in ("Asha Kumari", "asha kumari"):
        seed("props", "activity_logs", uid="A1", action="whatsapp_followup_reminder", category="whatsapp", details={"type": "morning", "poc": poc},
             dashboard="Supply Dashboard", created_at=datetime(2026, 12, 23, 10, 0, 5))
    seed("props", "activity_logs", uid="A1", action="whatsapp_followup_reminder", category="whatsapp", details={"type": "evening", "poc": "Asha Kumari"},
         dashboard="Supply Dashboard", created_at=datetime(2026, 12, 22, 18, 0, 5))   # yesterday's evening: no block
    out = by_poc(reminders.run("morning", now=NOW))
    assert out["Asha Kumari"]["status"] == out["asha kumari"]["status"] == "already_sent_today" and posts == []
    assert by_poc(reminders.run("evening", now=NOW))["Asha Kumari"]["status"] == "sent" and len(posts) == 2


def test_partial_day_finishes_the_rest():
    setup(); env(SEND_WHATSAPP="1")
    seed("props", "activity_logs", uid="A1", action="whatsapp_followup_reminder", category="whatsapp", details={"type": "morning", "poc": "Asha Kumari"},
         dashboard="Supply CRM", created_at=datetime(2026, 12, 23, 10, 0, 5))
    out = by_poc(reminders.run("morning", now=NOW))
    assert out["Asha Kumari"]["status"] == "already_sent_today" and out["asha kumari"]["status"] == "sent", out
    assert [p["json"]["template"]["bodyValues"] for p in posts] == [["asha kumari", "1"]]


def test_test_uid_routed():
    setup(); env(SEND_WHATSAPP="1", TEST_WHATSAPP_TO="9999900000")
    seed("props", "properties", uid="OHGC1001", assigned_by="Rahul Verma", followup_dates=json.dumps(fu(TODAY)))
    seed("props", "properties", uid="R2", assigned_by="Rahul Verma", followup_dates=json.dumps(fu(TODAY)))
    reminders.run("morning", now=NOW)
    sent = [p["json"]["phoneNumber"] for p in posts]
    assert "9999900000" in sent and "9810000002" not in sent, sent
    assert one("props", "SELECT phone FROM wa_interakt_id WHERE phone = '919999900000'")
    # test UID with no TEST_WHATSAPP_TO: never the real number
    setup(); env(SEND_WHATSAPP="1")
    seed("props", "properties", uid="OHGC1001", assigned_by="Rahul Verma", followup_dates=json.dumps(fu(TODAY)))
    out = by_poc(reminders.run("morning", now=NOW))
    assert out["Rahul Verma"]["status"] == "skipped_routing" and "9810000002" not in [p["json"]["phoneNumber"] for p in posts]
    assert [l["details"]["poc"] for l in logs()] == ["Asha Kumari", "asha kumari"]   # no log row for the unrouted POC
    conn = throwaway._connect("props")
    with conn, conn.cursor() as cur:
        cur.execute("DELETE FROM wa_interakt_id; DELETE FROM activity_logs")
    conn.close()
    posts.clear()
    later = by_poc(reminders.run("morning", now=NOW + timedelta(hours=1)))
    assert later["Asha Kumari"]["status"] == "sent" and later["Rahul Verma"]["status"] == "skipped_routing" and len(posts) == 2


def test_failed_log_means_no_send():
    setup(); env(SEND_WHATSAPP="1")
    real = reminders._insert_log

    def broken(details, uid):
        raise RuntimeError("db down")
    reminders._insert_log = broken
    try:
        reminders.run("morning", now=NOW)
        raise AssertionError("a failed log must fail the run")
    except reminders.SendFailed as e:
        out = by_poc(e.result)
        assert "'error': 2" in str(e) and "981" not in str(e), str(e)
    finally:
        reminders._insert_log = real
    assert out["Asha Kumari"]["status"] == out["asha kumari"]["status"] == "error" and posts == [], out


def test_interakt_failure_and_key():
    setup(); env(SEND_WHATSAPP="1")
    reminders.config.INTERAKT_API_KEY = "Basic zzz"
    reminders.requests.post = lambda url, headers=None, json=None, timeout=None: (posts.append(headers), Resp(400, {"result": False, "message": "bad"}))[1]
    try:
        reminders.run("morning", now=NOW)
        raise AssertionError("failed sends must fail the run")
    except reminders.SendFailed as e:
        out = by_poc(e.result)
    finally:
        reminders.requests.post = fake_post
    assert out["Asha Kumari"]["status"] == out["asha kumari"]["status"] == "failed" and len(posts) == 2 and posts[0]["Authorization"] == "Basic zzz"
    d = logs()[0]["details"]
    assert d["recipients"][0]["ok"] is False and d["interakt_status"] == 400
    assert one("props", "SELECT result, id FROM wa_interakt_id LIMIT 1") == {"result": False, "id": None}


def test_send_exception_keeps_going():
    setup(); env(SEND_WHATSAPP="1")
    calls = []

    def flaky(url, headers=None, json=None, timeout=None):
        calls.append(json["template"]["bodyValues"][0])
        if len(calls) == 1:
            raise ValueError("boom")   # not a RequestException: our own bug
        return Resp()
    reminders.requests.post = flaky
    try:
        reminders.run("morning", now=NOW)
        raise AssertionError("an error must fail the run")
    except reminders.SendFailed as e:
        out = by_poc(e.result)
    finally:
        reminders.requests.post = fake_post
    assert out["Asha Kumari"]["status"] == "error" and out["asha kumari"]["status"] == "sent" and calls == ["Asha Kumari", "asha kumari"], out
    assert len(logs()) == 2 and logs()[0]["details"]["recipients"][0]["ok"] is None   # the attempt stays recorded


def test_lock_serialises_runs():
    import threading
    import time
    setup(); env(SEND_WHATSAPP="1")
    holder = throwaway._connect("props")
    with holder.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(%s)", (reminders.LOCK_KEY,))
    holder.commit()
    seen = []
    t = threading.Thread(target=lambda: seen.append(reminders.run("morning", now=NOW)))
    t.start(); time.sleep(1.0)
    assert posts == [] and t.is_alive(), "a second run must wait for the lock"
    with holder.cursor() as cur:   # the "first run" logs Asha, then lets go
        cur.execute("""INSERT INTO activity_logs (uid, action, category, details, dashboard, created_at)
                       VALUES ('A1', 'whatsapp_followup_reminder', 'whatsapp', '{"type": "morning", "poc": "Asha Kumari"}', 'Supply CRM', '2026-12-23 10:00:01')""")
        cur.execute("SELECT pg_advisory_unlock(%s)", (reminders.LOCK_KEY,))
    holder.commit(); holder.close()
    t.join(10)
    r = by_poc(seen[0])
    assert r["Asha Kumari"]["status"] == "already_sent_today" and r["asha kumari"]["status"] == "sent", r


def test_job_prints_counts_and_names_only():
    setup(); env(SEND_WHATSAPP="1")
    s = jobs.reminders_job(datetime(2026, 12, 23, 4, 30, tzinfo=timezone.utc))
    assert s["statuses"] == {"sent": 2, "skipped_no_phone": 3, "skipped_ambiguous_name": 1}, s
    assert s["pocs"]["sent"] == ["Asha Kumari", "asha kumari"] and s["total_followup_rows"] == 8 and s["type"] == "morning", s
    text = str(s)
    assert "98100" not in text and "91981" not in text and "msg-1" not in text and "response" not in text, text


def test_normalize_phone():
    n = reminders.normalize_phone
    assert n("98100 00001") == "919810000001" and n("+91 98100-00001") == "919810000001"
    assert n("09810000001") == "919810000001" and n("919810000001") == "919810000001"
    assert n("12345") is None and n("") is None and n(None) is None


def test_job_picks_kind():
    seen = []
    real = reminders.run
    reminders.run = lambda kind, now=None, dry=False: seen.append(kind) or {"ok": True, "type": kind, "results": []}
    try:
        jobs.reminders_job(datetime(2026, 12, 23, 4, 30, tzinfo=timezone.utc))
        jobs.reminders_job(datetime(2026, 12, 23, 12, 30, tzinfo=timezone.utc))
    finally:
        reminders.run = real
    assert seen == ["morning", "evening"], seen
    assert jobs.JOBS["reminders"] is jobs.reminders_job


if __name__ == "__main__":
    test_normalize_phone()
    test_job_picks_kind()
    test_selection_and_dry()
    test_send_then_once_a_day()
    test_tracker_row_blocks_too()
    test_partial_day_finishes_the_rest()
    test_send_exception_keeps_going()
    test_lock_serialises_runs()
    test_job_prints_counts_and_names_only()
    test_test_uid_routed()
    test_failed_log_means_no_send()
    test_interakt_failure_and_key()
    print("ok")
