"""One Google Calendar event per visit (Forms utils/calendar.js): made in the scheduler's own calendar with the POC and the field exec as guests.
properties.gcal_event_id / gcal_creator_id remember it, so later changes go through the same person's permission."""
from __future__ import annotations

import logging
from datetime import timedelta
from html import escape
from urllib.parse import quote

import requests

from .. import config, senders, writes
from . import google, store
from .slots import to_min

log = logging.getLogger(__name__)

URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
TZ = "Asia/Kolkata"
COLS = ("society_name", "locality", "city", "tower_no", "unit_no", "owner_broker_name", "contact_no", "configuration", "assigned_by", "field_exec",
        "schedule_date", "schedule_time", "gcal_event_id", "gcal_creator_id")


def _user(name) -> dict | None:
    found = store.query("SELECT id, email FROM users WHERE LOWER(name) = LOWER(%s) AND is_active ORDER BY id LIMIT 1", (name,)) if name else []
    return found[0] if found else None


def _event(p: dict, prefix: str = "") -> dict:
    unit = "-".join(filter(None, [p["tower_no"], p["unit_no"]]))
    place = ", ".join(filter(None, [p["tower_no"], p["unit_no"], p["society_name"], p["locality"], p["city"]]))
    maps = quote(", ".join(filter(None, [p["society_name"], p["locality"], p["city"]])), safe="!~*'()")
    guests = [senders.route("calendar", u["email"], p["uid"]) for u in map(_user, (p["assigned_by"], p["field_exec"])) if u]
    show = lambda v: escape(v) if v else "—"
    out = {
        "summary": f"{prefix}🏠 Visit Scheduled — {' '.join(filter(None, [p['society_name'], unit]))}"
                   f"{' · ' + p['owner_broker_name'] if p['owner_broker_name'] else ''} ({p['uid']})",
        "location": place,
        "description": "<br>".join([
            "<b>Openhouse — Property Visit</b>", "",
            f"<b>UID:</b> {p['uid']}",
            f"<b>Property:</b> {show(place)}",
            f"<b>Owner:</b> {show(p['owner_broker_name'])}{' (' + escape(p['contact_no']) + ')' if p['contact_no'] else ''}",
            f"<b>Configuration:</b> {show(p['configuration'])}",
            f"<b>Assigned By:</b> {show(p['assigned_by'])}",
            f"<b>Assigned To:</b> {show(p['field_exec'])}", "",
            f'📍 <a href="https://www.google.com/maps/dir/?api=1&destination={maps}">Directions to the society</a>',
            f'▶️ <a href="{config.FRONTEND_ORIGIN}/forms/visit/{quote(p["uid"])}">Start Visit Form for {p["uid"]}</a>']),
        "attendees": [{"email": e.lower()} for e in dict.fromkeys(guests) if e],
    }
    day, start = p["schedule_date"], to_min(p["schedule_time"])
    if day and start is not None:           # an hour, not past midnight
        at = lambda t: {"dateTime": f"{day}T{t // 60:02d}:{t % 60:02d}:00", "timeZone": TZ}
        out |= {"start": at(start), "end": at(min(start + 60, 23 * 60 + 59))}
    elif day:
        out |= {"start": {"date": str(day)}, "end": {"date": str(day + timedelta(days=1))}}
    return out


def _call(method: str, token: str, event_id: str = "", body: dict | None = None) -> requests.Response:
    r = requests.request(method, f"{URL}/{event_id}" if event_id else URL, params={"sendUpdates": "all"}, json=body,
                         headers={"Authorization": f"Bearer {token}"}, timeout=20)
    r.raise_for_status()
    return r


def _create(p: dict, actor_id: int | None) -> None:
    """In the first calendar we may write to: the signed-in scheduler's, else the POC's, else the field exec's (the external API has no session)."""
    fallback = () if p["uid"].upper() in senders.TEST_UIDS else (p["assigned_by"], p["field_exec"])     # a test visit stays out of real calendars
    if not p["schedule_date"]:
        return
    for user_id in (actor_id, *((_user(n) or {}).get("id") for n in fallback)):
        if not user_id:
            continue
        try:
            token = google.access_token(user_id)
        except google.NotConnected:
            continue
        made = _call("POST", token, body={**_event(p), "reminders": {"useDefault": True}}).json()["id"]
        writes.run("props", lambda cur: store.save(cur, p["uid"], {"gcal_event_id": made, "gcal_creator_id": user_id}))
        return
    log.info("calendar: no event for %s, nobody on it has allowed Google Calendar", p["uid"])


def sync(uid: str, action: str, actor_id: int | None = None) -> None:
    """action: create | update | done | delete. An update of a visit without an event makes one."""
    if not (senders.allowed("calendar") and google.configured()):
        return
    p = store.read(uid, COLS, None)
    if action == "create" or action == "update" and not p["gcal_event_id"]:
        return _create(p, actor_id)
    if not p["gcal_event_id"]:
        return
    try:
        token = google.access_token(p["gcal_creator_id"])
    except google.NotConnected:
        log.info("calendar: %s of %s skipped, the event's creator has no Google permission any more", action, uid)
        return
    if action == "delete":
        _call("DELETE", token, p["gcal_event_id"])
        writes.run("props", lambda cur: store.save(cur, uid, {"gcal_event_id": None}))
    else:
        _call("PATCH", token, p["gcal_event_id"], _event(p, "✅ DONE — " if action == "done" else ""))
