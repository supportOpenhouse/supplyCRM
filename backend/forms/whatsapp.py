"""The forms' WhatsApps through Interakt (Forms utils/whatsapp.js, the live ones): same templates, texts, recipients and log rows. The log row is
saved first so every wa_interakt_id row carries its id, then the outcome per person goes into the same row. Channel off = nothing sent or logged."""
from __future__ import annotations

import json
import logging
import re
from datetime import date

import requests

from .. import config, senders, writes
from ..services.reminders import URL
from . import store
from .history import date_str

log = logging.getLogger(__name__)

# The properties columns these messages read. The numbers of the seller, co-owner and CP are only used by key_handover.
VISIT_COLS = ("uid", "schedule_date", "schedule_time", "field_exec", "assigned_by", "token_requested_by", "society_name", "tower_no", "unit_no")
TOKEN_COLS = ("uid", "deal_token_amount", "deal_model", "society_name", "tower_no", "unit_no", "token_requested_by", "owner_broker_name", "assigned_by", "field_exec")
HANDOVER_COLS = ("uid", "society_name", "tower_no", "unit_no", "key_handover_date", "contact_no", "co_owner_number", "cp_phone")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sept Oct Nov Dec".split()


def _on() -> bool:
    return senders.allowed("whatsapp") and bool(config.INTERAKT_API_KEY)


def _people() -> list[dict]:
    return store.query("SELECT name, phone, is_top_manager, is_manager, managed_team FROM users WHERE is_active AND COALESCE(name, '') <> '' ORDER BY id")


def _phone(people: list[dict], name: str) -> str | None:
    return next((p["phone"] for p in people if p["phone"] and p["name"].lower() == name.strip().lower()), None)


def _recipients(people: list[dict], prop: dict, direct: list) -> list[str]:
    """The people named, every top manager, and each manager who is, or whose team has, someone on this flat."""
    direct = [n for n in direct if n]
    involved = {n.strip().lower() for n in (prop.get("assigned_by"), prop.get("field_exec"), prop.get("token_requested_by"), *direct) if n}
    out = [*direct, *(p["name"] for p in people if p["is_top_manager"])]
    for p in people:
        team = json.loads(p["managed_team"] or "[]") if isinstance(p["managed_team"], str) else p["managed_team"] or []
        if p["is_manager"] and team and involved & {n.strip().lower() for n in (p["name"], *team) if n}:
            out.append(p["name"])
    return list(dict.fromkeys(out))


def _send(phone: str, template: str, values: list[str], uid: str, log_id: int) -> bool:
    key = config.INTERAKT_API_KEY
    try:
        r = requests.post(URL, timeout=20, headers={"Authorization": key if key.startswith("Basic ") else "Basic " + key},
                          json={"countryCode": "+91", "phoneNumber": phone, "callbackData": "openhouse_notify", "type": "Template",
                                "template": {"name": template, "languageCode": "en", "bodyValues": values}})
    except requests.RequestException:
        log.warning("whatsapp %s for %s: Interakt not reached", template, uid)
        return False
    try:
        body = json.loads(r.text)
    except ValueError:
        body = None
    body = body if isinstance(body, dict) else {}
    result = body.get("result") if isinstance(body.get("result"), bool) else None
    try:                        # the message is out: a failed note must not stop the others
        writes.run("props", lambda cur: cur.execute("INSERT INTO wa_interakt_id (phone, result, id, template, uid, log_id) VALUES (%s, %s, %s, %s, %s, %s)",
                                                    (phone, result, body.get("id") or None, template, uid, log_id)))
    except Exception:
        log.exception("whatsapp %s for %s: Interakt's id not saved", template, uid)
    return r.ok


def _broadcast(prop: dict, template: str, action: str, values: list, people: list[dict], names: list[str], actor: dict | None, extra=()) -> None:
    """`extra` = (name, phone) sent after the people, to numbers nobody was reached on yet."""
    uid, values = prop["uid"], [str(v) if v else "-" for v in values]
    log_id = writes.run("props", lambda cur: store.note(cur, uid, f"wa_{action}", "whatsapp", actor, {"template": action, "recipients": names}))
    results, tried = [], set()
    for name in names:
        phone = senders.route("whatsapp", _phone(people, name), uid)
        if phone and phone not in tried:
            tried.add(phone)
            results.append({"name": name, "phone": phone, "ok": _send(phone, template, values, uid, log_id)})
    reached = {r["phone"] for r in results if r["ok"]}
    for name, number in extra:
        phone = senders.route("whatsapp", number, uid)
        if phone and phone not in reached:
            reached.add(phone)
            results.append({"name": name, "phone": phone, "ok": _send(phone, template, values, uid, log_id)})
    writes.run("props", lambda cur: cur.execute("UPDATE activity_logs SET details = details || %s::jsonb WHERE id = %s", (json.dumps({"recipients": results}), log_id)))


def _date(v) -> str:
    try:
        d = date.fromisoformat(date_str(v) or "")
    except ValueError:
        return "-"
    return f"{d.day:02d} {MONTHS[d.month - 1]} {d.year}"


def _time(t) -> str:
    m = re.match(r"(\d+):(\d+)", t or "")
    if not m:
        return "-"
    h = int(m[1])
    return f"{h - 12 if h > 12 else h or 12}:{m[2]} {'PM' if h >= 12 else 'AM'}"


def _rupees(v) -> str:
    """₹12,34,567 (Forms' toLocaleString('en-IN'))."""
    whole, _, part = f"{float(v):.3f}".rstrip("0").rstrip(".").partition(".")
    head, tail = whole[:-3], whole[-3:]
    return "₹" + (re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head) + "," if head else "") + tail + (f".{part}" if part else "")


def _to_team(p: dict, template: str, action: str, values: list, direct: list, actor: dict | None) -> None:
    if _on():
        people = _people()
        _broadcast(p, template, action, values, people, _recipients(people, p, direct), actor)


def visit_scheduled(p: dict, actor: dict | None) -> None:
    _to_team(p, "visit_scheduled", "visit_scheduled", [p["uid"], _date(p["schedule_date"]), _time(p["schedule_time"]), p["field_exec"], p["assigned_by"],
                                                       p["society_name"], p["tower_no"], p["unit_no"]], [p["field_exec"]], actor)


def visit_completed(p: dict, actor: dict | None) -> None:
    _to_team(p, "visit_completed_1v", "visit_completed_1v", [p["uid"], p["society_name"], p["tower_no"], p["unit_no"], p["field_exec"], p["assigned_by"]],
             [p["assigned_by"]], actor)


def visit_reassigned(p: dict, new_exec: str, actor: dict | None) -> None:
    _to_team(p, "visit_reassigned_2", "visit_reassigned_2", [p["uid"], _date(p["schedule_date"]), _time(p["schedule_time"]), new_exec, p["assigned_by"],
                                                             p["society_name"], p["tower_no"], p["unit_no"]], [new_exec, p["assigned_by"]], actor)


def visit_cancelled(p: dict, by: str, actor: dict | None) -> None:
    _to_team(p, "visit_cancelled", "visit_cancelled", [p["uid"], p["society_name"], p["tower_no"], p["unit_no"], by], [p["assigned_by"], p["field_exec"]], actor)


def token_request(p: dict, actor: dict | None) -> None:
    amount = "₹0 (Brokerage model)" if p["deal_model"] == "Brokerage" else "-" if p["deal_token_amount"] in (None, "") else _rupees(p["deal_token_amount"])
    _to_team(p, "token_request_o8", "token_request", [p["uid"], amount, p["society_name"], p["tower_no"], p["unit_no"], p["token_requested_by"],
                                                      p["owner_broker_name"]], [p["assigned_by"], p["token_requested_by"], "Saurabh"], actor)


def key_handover(p: dict, submitter: str | None, actor: dict | None) -> None:
    """Top managers, Saurabh, the submitter, then one fixed number (Rajnish) and the seller, co-owner and channel partner."""
    if not _on():
        return
    people = _people()
    names = list(dict.fromkeys(["Saurabh", *(u["name"] for u in people if u["is_top_manager"])]))
    if submitter and submitter != "-":
        names.append(submitter)
    direct = [re.sub(r"[^0-9]", "", p[c] or "")[-10:] for c in ("contact_no", "co_owner_number", "cp_phone")]
    _broadcast(p, "key_handover", "key_handover", [p["uid"], p["society_name"], p["tower_no"], p["unit_no"], _date(p["key_handover_date"])], people, names, actor,
               [("Extra", "9560297049"), *(("direct", n) for n in direct if len(n) == 10)])
