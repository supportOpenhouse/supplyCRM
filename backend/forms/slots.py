"""One rule for everything that puts a visit on a person's calendar (Forms utils/slot-guard.js): a visit holds 30 minutes, and two live visits of
the same field exec may not overlap. The check and the write share one transaction and an advisory lock on (exec, date), the same lock key as Forms."""
from __future__ import annotations

import re

from . import store
from .history import date_str

SLOT_MIN = 30
DAY_START, DAY_END = 8 * 60, 20 * 60       # suggested slots stay within 8 AM - 8 PM
LIVE = "is_dead IS NOT TRUE AND is_token_refunded IS NOT TRUE AND replicated IS NOT TRUE"


def to_min(t) -> int | None:
    """'HH:MM' or 'HH:MM:SS' -> minutes since midnight, anything else None."""
    m = re.fullmatch(r"([0-9]{1,2}):([0-9]{2})(?::[0-9]{2})?", str(t or "").strip())
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        return None
    return int(m[1]) * 60 + int(m[2])


def _fmt12(t: int) -> str:
    h, m = divmod(t, 60)
    return f"{h - 12 if h > 12 else h or 12}:{m:02d} {'PM' if h >= 12 else 'AM'}"


def check(cur, field_exec, date, time, exclude_uid: str | None = None) -> None:
    """Inside store.run, before the write: Stop 409 {error, conflict, suggested_times} when the slot is taken, 400 for a time that isn't HH:MM.
    The arguments are the visit AFTER the write; exclude_uid = the visit being moved. Without a person, a date or a time it holds no slot."""
    field_exec, date, time = str(field_exec or "").strip(), date_str(date), str(time or "").strip()
    if not (field_exec and date and time):
        return
    sel = to_min(time)
    if sel is None:
        raise store.Stop("Schedule time must be HH:MM (24-hour), e.g. 14:30")
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"slot:{field_exec.lower()}:{date}",))
    cur.execute(f"""SELECT uid, schedule_time, society_name, tower_no, unit_no FROM properties
                    WHERE LOWER(TRIM(field_exec)) = LOWER(TRIM(%s)) AND schedule_date = %s AND uid IS DISTINCT FROM %s AND {LIVE}""", (field_exec, date, exclude_uid))
    busy = [(start, r) for r in cur.fetchall() if (start := to_min(r["schedule_time"])) is not None]
    overlaps = lambda t: next((b for b in busy if abs(t - b[0]) < SLOT_MIN), None)
    hit = overlaps(sel)
    if not hit:
        return
    start, r = hit
    before = [t for t in range(sel - 30, DAY_START - 1, -30) if t <= DAY_END and not overlaps(t)][:3]
    after = [t for t in range(sel + 30, DAY_END + 1, 30) if t >= DAY_START and not overlaps(t)][:3]
    free = [_fmt12(t) for t in [*reversed(before), *after]]
    where = " ".join(filter(None, [r["society_name"], "-".join(filter(None, [r["tower_no"], r["unit_no"]]))])) or "another property"
    raise store.Stop({"error": f"{field_exec} already has a visit at {_fmt12(start)} on {date} ({where}, UID {r['uid']}). "
                               + (f"Free slots: {', '.join(free)}" if free else "No free slots left that day"),
                      "conflict": {"uid": r["uid"], "time": r["schedule_time"], "society": r["society_name"], "tower": r["tower_no"], "unit": r["unit_no"],
                                   "field_exec": field_exec, "schedule_date": date},
                      "suggested_times": free}, 409)
