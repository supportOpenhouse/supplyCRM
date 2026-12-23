"""WhatsApp follow-up reminders to POCs, twice a day (the Supply Closure Tracker's api/cron/whatsapp-followups.js, spec §10).

Same selection (live properties with a POC + LEGACY rows built only from legacy_edits, no status filter), pending rule, grouping
by trim(assigned_by), templates, Interakt body, log row first, wa_interakt_id row and details update as the Tracker. Our fixes:
- phone = ACTIVE Forms user whose lower(trim(name)) equals the POC's, nothing else (no first-name / email fallback);
  two such users = skipped_ambiguous_name.
- once per (kind, IST day, POC): a POC with a whatsapp_followup_reminder row of that type today, from the Tracker or us, is skipped
  (already_sent_today); a re-run after a partial day finishes the rest. Real runs hold an advisory lock, so two can't both pass that check.
- routing is decided before the log row; the log row must be saved before sending; dashboard = 'Supply CRM'. Every send goes through senders.route.
- any failed / error POC (all are still tried) raises SendFailed at the end, so the cron exits 1. The cron prints summary() only.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone

import requests

from .. import config, db, senders, writes
from ..db import get_props_conn

_log = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
TEMPLATES = {"morning": "supply_tracker_auto_reminder", "evening": "supply_tracker_pending_message"}
ACTION = "whatsapp_followup_reminder"
URL = "https://api.interakt.ai/v1/public/message/"
LOCK_KEY = 7426001   # pg_advisory_lock key of a real reminders run


def ist_date(v) -> str:
    """The Tracker's istDateStr: the IST calendar day of a value, '' when empty or unreadable. Naive datetimes are UTC (NOW() columns)."""
    if not v:
        return ""
    if isinstance(v, datetime):
        dt = v
    else:
        s = str(v)
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
                return date.fromisoformat(s).isoformat()
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return ""
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(IST).date().isoformat()


def latest_date(history) -> str:
    """The last entry's date (the Tracker's getLatestFollowupDate)."""
    if not isinstance(history, list) or not history or not isinstance(history[-1], dict):
        return ""
    return history[-1].get("date") or ""


def normalize_phone(raw) -> str | None:
    if not raw:
        return None
    p = re.sub(r"\D", "", str(raw))
    if len(p) == 10:
        p = "91" + p
    if len(p) == 12 and p.startswith("91"):
        return p
    if len(p) == 11 and p.startswith("0"):
        return "91" + p[1:]
    return None


def _rows() -> list[dict]:
    conn = get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT uid, assigned_by, followup_dates, poc_comments_at FROM properties WHERE assigned_by IS NOT NULL AND assigned_by != ''")
            live = [dict(r) for r in cur.fetchall()]
            cur.execute("SELECT uid, field, value, updated_at FROM legacy_edits WHERE field IN ('followup_dates', 'poc_comments', 'assigned_by')")
            edits = cur.fetchall()
    finally:
        conn.close()
    legacy: dict[str, dict] = {}
    for e in edits:
        if not e["uid"].startswith("LEGACY-"):
            continue
        row = legacy.setdefault(e["uid"], {"uid": e["uid"]})
        if e["field"] == "assigned_by":
            row["assigned_by"] = e["value"]
        elif e["field"] == "followup_dates":
            try:
                row["followup_dates"] = json.loads(e["value"])
            except (TypeError, ValueError):
                row["followup_dates"] = []
        else:
            row["poc_comments_at"] = e["updated_at"]
    return live + [r for r in legacy.values() if r.get("assigned_by")]


def _followups(now: datetime) -> list[dict]:
    today = now.astimezone(IST).date().isoformat()
    out = []
    for p in _rows():
        latest = ist_date(latest_date(p.get("followup_dates")))
        if not latest or latest > today:
            continue
        seen = ist_date(p.get("poc_comments_at"))
        if seen and seen >= latest:
            continue
        out.append(p)
    return out


def _group(rows: list[dict]) -> dict[str, list[str]]:
    by_poc: dict[str, list[str]] = {}
    for p in rows:
        poc = (p["assigned_by"] or "").strip()
        if poc:
            by_poc.setdefault(poc, []).append(p["uid"])
    return by_poc


def pending_uids(now: datetime | None = None) -> dict[str, list[str]]:
    """{POC as stored, trimmed: [uids with a pending follow-up]}."""
    return _group(_followups(now or datetime.now(IST)))


def _phones() -> tuple[dict[str, str], set[str]]:
    """lower(trim(name)) → phone of ACTIVE Forms users with a phone, and the names two or more of them share."""
    conn = get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT name, phone FROM users WHERE is_active AND phone IS NOT NULL AND phone <> ''")
            users = [((u["name"] or "").strip().lower(), u["phone"]) for u in cur.fetchall()]
    finally:
        conn.close()
    users = [(n, p) for n, p in users if n]
    counts = Counter(n for n, _ in users)
    return dict(users), {n for n, c in counts.items() if c > 1}


def _sent_today(kind: str, now: datetime) -> set[str]:
    """POCs that already have a reminder of this type today (IST; created_at is naive IST), from the Tracker or us."""
    day = datetime.combine(now.astimezone(IST).date(), datetime.min.time())
    conn = get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT DISTINCT details->>'poc' AS poc FROM activity_logs
                           WHERE action = %s AND details->>'type' = %s AND dashboard IN ('Supply Dashboard', 'Supply CRM')
                           AND created_at >= %s AND created_at < %s""", (ACTION, kind, day, day + timedelta(days=1)))
            return {r["poc"] for r in cur.fetchall()}
    finally:
        conn.close()


def _insert_log(details: dict, uid: str) -> int:
    """Saved and committed before the send; returns its id (wa_interakt_id.log_id)."""
    def fn(cur):
        cur.execute("""INSERT INTO activity_logs (uid, action, category, actor_email, actor_name, details, dashboard)
                       VALUES (%s, %s, 'whatsapp', 'system@openhouse.in', 'Auto Reminder Bot', %s, 'Supply CRM') RETURNING id""",
                    (uid, ACTION, json.dumps(details)))
        return cur.fetchone()["id"]
    return writes.run("props", fn)


def _send(to10: str, template: str, body_values: list[str]) -> tuple[bool, int, dict]:
    key = config.INTERAKT_API_KEY
    payload = {"countryCode": "+91", "phoneNumber": to10, "callbackData": "supply_tracker_followup", "type": "Template",
               "template": {"name": template, "languageCode": "en", "bodyValues": body_values}}
    try:
        res = requests.post(URL, headers={"Authorization": key if key.startswith("Basic ") else "Basic " + key, "Content-Type": "application/json"},
                            json=payload, timeout=20)
    except requests.RequestException as e:   # the Tracker records a network failure as fetch_failed
        return False, 0, {"error": "fetch_failed", "message": str(e)}
    try:
        body = json.loads(res.text)
    except ValueError:
        body = {"raw": res.text}
    return res.ok, res.status_code, body


def _record(phone12: str, template: str, body, uid: str, log_id: int, details: dict):
    result = body.get("result") if isinstance(body, dict) and isinstance(body.get("result"), bool) else None
    msg_id = str(body["id"]) if isinstance(body, dict) and body.get("id") else None

    def fn(cur):
        cur.execute("INSERT INTO wa_interakt_id (phone, result, id, template, uid, log_id) VALUES (%s, %s, %s, %s, %s, %s)",
                    (phone12, result, msg_id, template, uid, log_id))
        cur.execute("UPDATE activity_logs SET details = %s WHERE id = %s", (json.dumps(details), log_id))
    writes.run("props", fn)


class SendFailed(RuntimeError):
    """Some POCs failed or errored (every POC was still tried). `.result` = run()'s full dict."""
    def __init__(self, result: dict):
        super().__init__(f"reminders {result['type']}: some sends failed: {summary(result)}")
        self.result = result


def summary(result: dict) -> dict:
    """What the cron prints: counts per status and POC names only (no phones, numbers or Interakt bodies)."""
    statuses = Counter(r["status"] for r in result.get("results", []))
    names: dict[str, list[str]] = {}
    for r in result.get("results", []):
        names.setdefault(r["status"], []).append(r["poc"])
    return {"type": result.get("type"), "total_followup_rows": result.get("total_followup_rows"), "poc_count": result.get("poc_count"),
            "statuses": dict(statuses), "pocs": names, **({"message": result["message"]} if "message" in result else {})}


def run(kind: str, now: datetime | None = None, dry: bool = False) -> dict:
    if kind not in TEMPLATES:
        raise ValueError(f"kind must be morning or evening, not {kind!r}")
    now = now or datetime.now(IST)
    dry = dry or not senders.allowed("whatsapp")
    if dry:
        return _run(kind, now, dry=True)
    if not config.INTERAKT_API_KEY:
        raise RuntimeError("INTERAKT_API_KEY is not set")
    lock = db.get_props_write_conn()   # one real run at a time: a second one waits, then sees the first's log rows
    try:
        with lock.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
        lock.commit()
        try:
            out = _run(kind, now, dry=False)
        finally:
            with lock.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
            lock.commit()
    finally:
        lock.close()
    if any(r["status"] in ("failed", "error") for r in out["results"]):
        raise SendFailed(out)
    return out


def _run(kind: str, now: datetime, dry: bool) -> dict:
    template = TEMPLATES[kind]
    followups = _followups(now)
    if not followups:
        return {"ok": True, "message": "No follow-ups today", "sent": 0, "type": kind, "total_followup_rows": 0, "results": []}
    by_poc = _group(followups)
    phones, ambiguous = _phones()
    done = set() if dry else _sent_today(kind, now)
    results = []
    for poc, uids in by_poc.items():
        key = poc.lower()
        if key in ambiguous:
            results.append({"poc": poc, "count": len(uids), "status": "skipped_ambiguous_name"})
            continue
        raw = phones.get(key)
        if not raw:
            results.append({"poc": poc, "count": len(uids), "status": "skipped_no_phone"})
            continue
        phone = normalize_phone(raw)
        if not phone:
            results.append({"poc": poc, "count": len(uids), "status": "skipped_bad_phone", "raw": raw})
            continue
        body_values = [poc, str(len(uids))]
        if dry:
            results.append({"poc": poc, "phone": phone, "count": len(uids), "status": "dry_run", "bodyValues": body_values})
            continue
        if poc in done:
            results.append({"poc": poc, "count": len(uids), "status": "already_sent_today"})
            continue
        route_uid = next((u for u in uids if u.strip().upper() in senders.TEST_UIDS), uids[0])
        to = senders.route("whatsapp", phone, route_uid)
        if not to:
            results.append({"poc": poc, "phone": phone, "count": len(uids), "status": "skipped_routing"})
            continue
        details = {"template": template, "type": kind, "poc": poc, "phone": phone, "count": len(uids), "uids": uids,
                   "recipients": [{"name": poc, "phone": phone, "ok": None}]}
        try:
            log_id = _insert_log(details, uids[0])
        except Exception as e:   # no log row = no send (fix: the Tracker sent anyway)
            _log.exception("reminder log for %s not saved; not sent", poc)
            results.append({"poc": poc, "phone": phone, "count": len(uids), "status": "error", "error": str(e)})
            continue
        try:
            to10 = re.sub(r"\D", "", to)[-10:]
            ok, status, body = _send(to10, template, body_values)
            results.append({"poc": poc, "phone": phone, "count": len(uids), "status": "sent" if ok else "failed", "response": body})
            details["recipients"] = [{"name": poc, "phone": phone, "ok": ok}]
            details["interakt_status"] = status
            _record("91" + to10, template, body, uids[0], log_id, details)
        except Exception as e:   # the log row stays (it records the attempt); the next POC is still tried, the run fails at the end
            _log.exception("reminder to %s: send or its records failed", poc)
            if results and results[-1]["poc"] == poc:
                results[-1].update(status="error", sent=results[-1]["status"] == "sent", error=str(e))
            else:
                results.append({"poc": poc, "phone": phone, "count": len(uids), "status": "error", "error": str(e)})
    return {"ok": True, "type": kind, "template": template, "total_followup_rows": len(followups), "poc_count": len(by_poc), "results": results}
