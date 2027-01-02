"""Visits, read off the merged flats (services/units.py): every Forms record is one visit.

Status
  done       the visit form was submitted (or the deal has moved past the visit)
  cancelled  closed before it happened: cancelled, or the flat was rejected first
  overdue    still 'Visit Scheduled' after its date
  scheduled  still to come, today included
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

from .units import IST, RANK

STATUSES = ("scheduled", "overdue", "done", "cancelled")
TOKEN_WINDOW = timedelta(days=30)


def status(r: dict, today: date) -> str:
    if r["done_at"] or RANK.get(r["stage"], -1) > RANK["Visit scheduled"]:
        return "done"
    if r["stage"] not in RANK:
        return "cancelled"
    return "overdue" if r["visit_date"] < today else "scheduled"


def from_units(units: list[dict], today: date) -> list[dict]:
    out = []
    for u in units:
        for r in u["records"]:
            if r["kind"] != "F" or not r["visit_date"]:
                continue
            st = status(r, today)
            out.append({
                "id": r["ref"], "unit_id": u["id"], "society": u["society"], "tower": r["tower"] or u["tower"], "unit": r["unit"] or u["unit"],
                "partial": not ((r["tower"] or u["tower"]) and (r["unit"] or u["unit"])), "city": u["city"], "micro_market": u["micro_market"],
                "date": r["visit_date"], "time": r["visit_time"], "booked_at": r["booked_at"], "booked_on": r["booked_at"].astimezone(IST).date() if r["booked_at"] else r["visit_date"],
                "exec": r["field_exec"] or "Not assigned", "owner": (r["owner"] or "").strip() or "Unallocated", "channel": r["channel"],
                "status": st, "detail": (r["cancel_reason"] or r["detail"]) if st == "cancelled" else None, "stage": u["stage"],
                "moved": r["moved"], "done_at": r["done_at"], "token_at": r["token_at"], "hay": u["hay"],
                # for the board (Supply OS prototype): the flat's facts and the latest submit of the visit form (a resubmission moves it)
                "lead_id": r.get("lead_id"), "tier": u.get("tier"), "bhk": r.get("bhk") or u.get("bhk"), "area": r.get("area") or u.get("area"),
                "ask": r.get("ask") or u.get("ask"), "oh_price": u.get("oh_price"), "submitted_at": r.get("submitted_at") or r["done_at"]})
    return out


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def date_range(name: str, today: date, start: date | None = None, end: date | None = None) -> tuple[date | None, date | None]:
    """(first day, last day) of a named range; None means open-ended."""
    week = monday(today)
    next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    return {
        "today": (today, today), "tomorrow": (today + timedelta(days=1),) * 2, "yesterday": (today - timedelta(days=1),) * 2,
        "week": (week, week + timedelta(days=6)), "next_week": (week + timedelta(days=7), week + timedelta(days=13)),
        "last_week": (week - timedelta(days=7), week - timedelta(days=1)), "month": (today.replace(day=1), next_month - timedelta(days=1)),
        "custom": (start, end), "all": (None, None),
    }[name if name in RANGES else "week"]


RANGES = ("today", "tomorrow", "yesterday", "week", "next_week", "last_week", "month", "custom", "all")


def week_grid(visits: list[dict], start: date, by: str) -> dict:
    """Field exec × day. Busiest person first."""
    days = [start + timedelta(days=i) for i in range(7)]
    cells, cities = defaultdict(Counter), defaultdict(Counter)
    for v in visits:
        if days[0] <= v[by] <= days[6]:
            cells[v["exec"]][v[by]] += 1
            cities[v["exec"]][v["city"]] += 1
    rows = [{"exec": e, "city": cities[e].most_common(1)[0][0], "counts": [c[d] for d in days], "total": sum(c.values())} for e, c in cells.items()]
    rows.sort(key=lambda r: (-r["total"], r["exec"]))
    return {"days": days, "rows": rows, "totals": [sum(r["counts"][i] for r in rows) for i in range(7)]}


def _rate(vs: list[dict]) -> dict:
    done = sum(v["status"] == "done" for v in vs)
    return {"due": len(vs), "done": done, "pct": round(done * 100 / len(vs), 1) if vs else None}


def completion(visits: list[dict], today: date) -> dict:
    """This month's visits whose date has come (cancelled ones included), and how many happened."""
    due = [v for v in visits if v["date"].replace(day=1) == today.replace(day=1) and v["date"] <= today and v["status"] != "scheduled"]
    split = [(c, [v for v in due if v["city"] == c]) for c in sorted({v["city"] for v in due})]
    split += [("Weekday", [v for v in due if v["date"].weekday() < 5]), ("Weekend", [v for v in due if v["date"].weekday() >= 5])]
    # Only visits that have had the full 30 days to reach a token.
    aged = [v for v in visits if v["done_at"] and 30 < (today - v["done_at"].astimezone(IST).date()).days <= 60]
    tokens = sum(1 for v in aged if v["token_at"] and v["token_at"] <= v["done_at"] + TOKEN_WINDOW)
    return {**_rate(due), "cancelled": sum(v["status"] == "cancelled" for v in due), "split": [{"label": l, **_rate(vs)} for l, vs in split if vs],
            "token": {"visits": len(aged), "tokens": tokens, "pct": round(tokens * 100 / len(aged), 1) if aged else None}}


# ── the board (Supply OS prototype): Scheduled → Completed by the FE → Approved by the POC ──
#
#   sched  booked and the visit form not in yet; or in, but the POC sent it back and the FE hasn't resubmitted since
#   comp   the visit form is in and the POC hasn't decided
#   appr   the POC approved it here, or the flat has moved past the visit in the portals (the POC went on without this page)
# Cancelled visits are left off the board (the list and the calendar show them).
# The POC's decisions are rows in Direct's activity_log under REVIEW_ENTITY (no new table), keyed by the visit's UID;
# the notes for the FE under the lead's ref, because the portals book the visit and only then does it get a UID.

REVIEW_ENTITY = "supplycrm_visit"
CHECKS = ("unit", "rooms", "amen", "struct", "bals", "photos", "video")       # the POC's checklist, in the prototype's order


def column(v: dict, review: dict | None) -> str | None:
    if v["status"] == "cancelled":
        return None
    if v["status"] in ("scheduled", "overdue"):
        return "sched"
    if review and review["action"] == "visit_sent_back" and not (v["submitted_at"] and v["submitted_at"] > review["at"]):
        return "sched"
    if review and review["action"] == "visit_approved" and not (v["submitted_at"] and v["submitted_at"] > review["at"]):
        return "appr"
    return "appr" if RANK.get(v["stage"], -1) > RANK["Visit done"] else "comp"


# The drawer's journey stepper: (label, the flat's stages in it)
STEPS = (("Lead", ("New", "Contacted")), ("Qualified", ("Qualified",)), ("Visit", ("Visit scheduled", "Visit done")), ("Offer", ("Negotiation",)),
         ("Closure", ()), ("Token", ("Token",)), ("AMA", ("AMA",)), ("Keys", ("Handover",)), ("Listed", ("Listed",)))


def step_of(stage: str) -> int:
    """Index of the step the flat is on; -1 when it is closed (lost / future prospect)."""
    return next((i for i, (_, s) in enumerate(STEPS) if stage in s), -1)
