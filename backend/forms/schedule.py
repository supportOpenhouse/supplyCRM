"""A new visit's row and its UID (Forms routes/schedule.js), for the external API: visits are booked in Direct and CP. Form 1's page is not here (user, Dec 28)."""
from __future__ import annotations

import re

import psycopg2
from flask import jsonify
from psycopg2.extras import Json

from . import history, options, store


def db_refusals(blueprint) -> None:
    """A value the column can't take (a price with decimals, a date that isn't one): Forms' answer, 500 with the database's words."""
    blueprint.register_error_handler(psycopg2.DataError, lambda e: (jsonify({"error": e.diag.message_primary}), 500))


def number(v) -> str | None:
    """JavaScript's parseFloat(v) || null, as text: the column's own type decides whether it fits."""
    m = re.match(r"\s*([+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)", str(v if v is not None else ""))
    n = float(m[1]) if m else 0
    return None if not n else str(int(n)) if n.is_integer() else repr(n)


def prefix(city, source) -> str:
    c, s = options.UID_LETTERS["city"].get(city), options.UID_LETTERS["source"].get(source)
    if not c or not s:
        raise store.Stop("Invalid city or source")
    return f"OH{c}{s}"


LAST = "SELECT MAX(CAST(REPLACE(uid, %s, '') AS INTEGER)) AS n FROM properties WHERE uid LIKE %s"


def next_uid(cur, pre: str) -> str:
    """The next free UID of a prefix, inside store / writes.run: whoever gives a number out holds the lock until their row is saved."""
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"uid:{pre}",))
    cur.execute(LAST, (pre, pre + "%"))
    return f"{pre}{(cur.fetchone()['n'] or 1000) + 1}"


def society_open(society, locality) -> None:
    if store.query("""SELECT bool_and(active) AS active FROM master_societies WHERE LOWER(TRIM(society_name)) = LOWER(TRIM(%s))
                      AND (%s::text = '' OR LOWER(TRIM(locality)) = LOWER(TRIM(%s)))""", (society, locality or "", locality or ""))[0]["active"] is False:
        raise store.Stop(f"Submissions are blocked for {society}{', ' + locality if locality else ''} — this society is inactive. Please contact admin.", 403)


def new_visit(cur, d: dict) -> dict:
    """Insert the visit under the next UID of its city and source; returns the row as saved (the slot is checked by the caller)."""
    row = {"uid": next_uid(cur, prefix(d.get("city"), d.get("source"))),
           **{c: d.get(c) or None for c in ("schedule_date", "schedule_time", "lead_id", "source", "first_name", "last_name", "contact_no", "city",
                                            "society_name", "locality", "unit_no", "tower_no", "floor", "configuration", "assigned_by", "field_exec")},
           "owner_broker_name": " ".join(filter(None, [d.get("first_name"), d.get("last_name")])) or None,
           "area_sqft": number(d.get("area_sqft")), "demand_price": number(d.get("demand_price")),
           "visit_date_history": Json(history.initial(d.get("schedule_date")))}
    cur.execute(f"INSERT INTO properties ({', '.join(row)}, schedule_submitted_at) VALUES ({', '.join(['%s'] * len(row))}, NOW())", list(row.values()))
    return {**row, "token_requested_by": None}
