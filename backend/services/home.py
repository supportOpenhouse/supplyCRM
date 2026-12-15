"""Home: today's work, what needs attention, and this month by channel. Pure maths on the merged flats."""
from __future__ import annotations

from datetime import date, timedelta

from .units import IST, RANK

QUEUE_ROWS = 8
_FLAT = ("society", "tower", "unit", "partial", "city", "micro_market")


def channel(u: dict) -> str:
    """The flat's one channel: its linked source, else whichever source brought it first."""
    return (u["linked"] or {}).get("kind") or u["records"][0]["channel"]


def same_day_last_month(today: date) -> date:
    last = today.replace(day=1) - timedelta(days=1)
    return last.replace(day=min(today.day, last.day))


def month(units: list[dict], visits: list[dict], today: date) -> list[dict]:
    """Direct / CP / both. Each measure is [this month so far, last month up to the same day]."""
    then = same_day_last_month(today)
    spans = ((today.replace(day=1), today), (then.replace(day=1), then))

    def count(stamps):
        days = [t.astimezone(IST).date() for t in stamps if t]
        return [sum(a <= d <= b for d in days) for a, b in spans]

    def row(label, us, vs):
        return {"channel": label, "open": sum(u["state"] == "open" for u in us), "new": count(u["opened_at"] for u in us),
                "visits": count(v["done_at"] for v in vs), "tokens": count(v["token_at"] for v in vs)}
    return [row(c, [u for u in units if channel(u) == c], [v for v in visits if v["channel"] == c]) for c in ("Direct", "CP")] + [row("Total", units, visits)]


def queues(due: list[dict], visits: list[dict], tokens: list[dict], today: date) -> dict:
    """The four lists of today's work: {name: {count, items}}."""
    def visit_rows(vs):
        return [{"id": v["id"], "who": v["exec"], "date": v["date"], "time": v["time"], "stage": v["stage"], **{k: v[k] for k in _FLAT}}
                for v in sorted(vs, key=lambda v: (v["date"], v["time"] or ""))]
    flats = sorted(due, key=lambda u: -RANK[u["stage"]])
    out = {
        "visits_today": visit_rows(v for v in visits if v["date"] == today and v["status"] != "cancelled"),
        "follow_ups": [{"id": u["id"], "who": u["owner"], "date": u["follow_up"], "time": None, "stage": u["stage"], **{k: u[k] for k in _FLAT}} for u in flats],
        "visits_overdue": visit_rows(v for v in visits if v["status"] == "overdue"),
        "tokens": [{"id": t["uid"], "who": t["owner"], "date": t["requested_at"].astimezone(IST).date(), "time": None, "stage": t["stage"], **{k: t[k] for k in _FLAT}}
                   for t in sorted(tokens, key=lambda t: t["requested_at"])],
    }
    return {k: {"count": len(rows), "items": rows[:QUEUE_ROWS]} for k, rows in out.items()}
