"""Performance: visits, tokens and signed AMAs per place and per person, one month against the one before.

Every event is a Forms record's own date, so a month never changes because a deal later moved on:
  visits   visit form first submitted
  tokens   token first requested, i.e. the first Token Request mail (approvals have only been recorded since November 2026)
  signed   the AMA's own date, once the signed copy is in
  value    guaranteed sale price of the tokens requested
The person is the deal owner on the Forms record. Managers and admins (by their role in either portal) are not listed as
people, but their deals stay in the totals and places. There are no targets: none are stored in any portal.
Only an admin gets everyone's numbers; anyone else their own and their team's (report's `names`).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from statistics import median

from ..cached import Cached
from ..db import get_conn, get_cp_conn
from .home import same_day_last_month
from .units import IST, _fetch

MEASURES = {"visits": "done_at", "tokens": "token_at", "signed": "signed_at"}
EMPTY = {"visits": 0, "tokens": 0, "signed": 0, "value": 0}


def _fetch_managers() -> set[str]:
    """Names of everyone who is a manager or admin in the Direct or the CP portal."""
    (direct,), (cp,) = (_fetch(get_conn, "SELECT name FROM users WHERE role IN ('manager', 'admin')"), _fetch(get_cp_conn, "SELECT name FROM rms WHERE is_manager"))
    return {(r["name"] or "").strip() for r in (*direct, *cp)}


managers = Cached(_fetch_managers, minutes=10).get


def spans(month: date, today: date) -> tuple[tuple[date, date], tuple[date, date]]:
    """(the month, the one before). The current month runs to today and is compared with the same days of last month."""
    if month == today.replace(day=1):
        then = same_day_last_month(today)
        return (month, today), (then.replace(day=1), then)
    end = (month + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    before = month - timedelta(days=1)
    return (month, end), (before.replace(day=1), before)


def deals(units: list[dict]) -> list[dict]:
    """Every Forms record, with the flat's place on it."""
    return [{**r, "city": u["city"], "micro_market": u["micro_market"] or "Not mapped", "owner": (r["owner"] or "").strip() or "Unallocated"}
            for u in units for r in u["records"] if r["kind"] == "F"]


def _day(t: datetime | None) -> date | None:
    return t.astimezone(IST).date() if t else None


def tally(rows: list[dict], span: tuple[date, date], key) -> dict:
    """{key(row): {visits, tokens, signed, value}} for events inside the span."""
    out = defaultdict(lambda: dict(EMPTY))
    for r in rows:
        for m, field in MEASURES.items():
            if (d := _day(r[field])) and span[0] <= d <= span[1]:
                out[key(r)][m] += 1
                if m == "tokens":
                    out[key(r)]["value"] += r["sale_price"] or 0
    return out


def compare(rows: list[dict], now_span, then_span, key) -> list[dict]:
    """One row per key: each measure is [this period, the one before]. Most tokens first."""
    now, then = tally(rows, now_span, key), tally(rows, then_span, key)
    out = [{"name": k, **{m: [now.get(k, EMPTY)[m], then.get(k, EMPTY)[m]] for m in EMPTY}} for k in now.keys() | then.keys()]
    return sorted(out, key=lambda r: (-r["tokens"][0], -r["visits"][0], r["name"]))


def lag(rows: list[dict], span) -> float | None:
    """Median days from the visit to the token request, for tokens requested in the span."""
    days = [(r["token_at"] - r["done_at"]).days for r in rows
            if r["token_at"] and r["done_at"] and r["token_at"] >= r["done_at"] and span[0] <= _day(r["token_at"]) <= span[1]]
    return median(days) if days else None


def people(units: list[dict], rows: list[dict], now_span, then_span, today: date, skip: set[str]) -> list[dict]:
    """Everyone not in `skip` with an event in either period or an open flat now. Open flats and overdue follow-ups are as of today."""
    by = {r["name"]: r for r in compare(rows, now_span, then_span, lambda r: r["owner"])}
    open_ = [u for u in units if u["state"] == "open"]
    count, overdue = Counter(u["owner"] for u in open_), Counter(u["owner"] for u in open_ if u["follow_up"] and u["follow_up"] < today)
    cities, sources = defaultdict(Counter), defaultdict(Counter)
    for r in (*rows, *open_):
        cities[r["owner"]][r["city"]] += 1
    for r in rows:
        sources[r["owner"]][r["channel"]] += 1
    for u in open_:
        sources[u["owner"]][u["records"][0]["channel"]] += 1
    blank = {m: [0, 0] for m in EMPTY}
    return [{**blank, **by.get(n, {}), "name": n, "city": cities[n].most_common(1)[0][0], "team": sources[n].most_common(1)[0][0],
             "open": count[n], "overdue": overdue[n]} for n in by.keys() | count.keys() if n != "Unallocated" and n not in skip]


def report(units: list[dict], month: date, today: date, by_city: bool, skip: set[str], names: set[str] | None = None) -> dict:
    """skip = names not listed as people. names = only these POCs' records and open flats count, everywhere; None = everyone's."""
    rows, (now, then) = deals(units), spans(month, today)
    if names is not None:
        rows, units = [r for r in rows if r["owner"] in names], [u for u in units if u["owner"] in names]
    total = compare(rows, now, then, lambda r: "Total") or [{"name": "Total", **{m: [0, 0] for m in EMPTY}}]
    return {"from": now[0], "to": now[1], "before_from": then[0], "before_to": then[1], "total": total[0], "lag": [lag(rows, now), lag(rows, then)],
            "places": compare(rows, now, then, lambda r: r["city"] if by_city else r["micro_market"]), "people": people(units, rows, now, then, today, skip)}
