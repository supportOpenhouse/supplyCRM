"""The one way Supply CRM writes to the old apps' tables.

update() locks the row (exactly one must match), lets `guard` refuse on the locked row (it sees key + changed + guard_cols
columns only), updates ONLY the given columns, runs the app's own logs (callables taking (cursor, saved row)) in the same
transaction, and commits once. Refusal, missing row or a failing log rolls everything back.
With `change` = (kind, ref) of the merged flats' record (services/units.py), that record is noted in supplycrm_changes once the
commit is done, so every worker re-reads it (api/units.py). Its ref must be exactly as the portal stores it (units.patch matches exact case).
"cp" writes go through db.get_cp_write_conn (CP_WRITE_DB_URL), with cp_event as the log.
"""
from __future__ import annotations

import logging
from typing import Callable

from psycopg2 import sql
from psycopg2.extras import Json

from . import db
from .services import activity
from .services.changes import record as record_change

_log = logging.getLogger(__name__)

_POOLS = {"props": lambda: db.get_props_write_conn(), "direct": lambda: db.get_conn(),
          "cp": lambda: db.get_cp_write_conn()}


NOW = object()   # as a value in update(changes): the column is set to the database's NOW() (its session time zone, naive UTC on Neon)


class Refused(Exception):
    """The guard said no; the message is for the person who clicked."""


def props_log(uid, action, category, actor_email, actor_name, details, dashboard="Supply CRM"):
    """Properties activity_logs row, as a callable(cur). created_at stays the column default (naive IST)."""
    def run(cur, saved=None):
        cur.execute("INSERT INTO activity_logs (uid, action, category, actor_email, actor_name, details, dashboard) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (uid, action, category, actor_email, actor_name, Json(details), dashboard))
    return run


def direct_log(entity_id, action, actor_user_id, actor_email, metadata, entity_type="inventory"):
    """Direct's activity_log row, as a callable(cur), through services.activity.log."""
    return lambda cur, saved=None: activity.log(cur, actor_user_id=actor_user_id, actor_email=actor_email, entity_type=entity_type,
                                    entity_id=entity_id, action=action, metadata=metadata)


def cp_event(submission_id, kind, from_status, to_status, note, actor_cp_id, actor_rm_id):
    """CP submission_events row, as a callable(cur): the columns CP's own admin.py writes (note = its `text`); created_at = column default."""
    def run(cur, saved=None):
        cur.execute("INSERT INTO submission_events (submission_id, actor_cp_id, actor_rm_id, kind, from_status, to_status, text) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (submission_id, actor_cp_id, actor_rm_id, kind, from_status, to_status, note))
    return run


def changes_shape(old: dict, new: dict) -> dict:
    """{field: {"old", "new"}} for the fields whose value differs (TMD reads this shape)."""
    return {k: {"old": old.get(k), "new": v} for k, v in new.items() if old.get(k) != v}


def update(database: str, table: str, key: dict, changes: dict, *, guard: Callable[[dict], str | None] | None, logs: list[Callable],
           guard_cols: tuple[str, ...] = (), change: tuple[str, str] | None = None) -> dict:
    """Only the key, changed and guard_cols columns are ever selected (never SELECT * on these tables: bank/KYC/loan columns).
    The guard gets those columns of the locked row; returns the key + changed columns of the updated row.
    `change` = (kind, ref), ref exactly as the portal stores it (units.patch matches exact case)."""
    if database not in _POOLS:
        raise ValueError(f"writes.update does not support db {database!r}")
    if not changes or not key:
        raise ValueError("key and changes must not be empty")
    where = sql.SQL(" AND ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in key)
    shown = sql.SQL(", ").join(sql.Identifier(c) for c in dict.fromkeys([*key, *changes, *guard_cols]))
    back = sql.SQL(", ").join(sql.Identifier(c) for c in dict.fromkeys([*key, *changes]))
    conn = _POOLS[database]()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql.SQL("SELECT {} FROM {} WHERE {} FOR UPDATE").format(shown, sql.Identifier(table), where), list(key.values()))
            rows = cur.fetchall()
            if not rows:
                raise LookupError(f"No {table} row for {key}")
            if len(rows) > 1:
                raise ValueError(f"key matches {len(rows)} rows")
            refusal = guard(dict(rows[0])) if guard else None
            if refusal is not None:
                raise Refused(refusal)
            sets = sql.SQL(", ").join(sql.SQL("{} = NOW()" if v is NOW else "{} = %s").format(sql.Identifier(c)) for c, v in changes.items())
            cur.execute(sql.SQL("UPDATE {} SET {} WHERE {} RETURNING {}").format(sql.Identifier(table), sets, where, back),
                        [*(Json(v) if isinstance(v, dict) else v for v in changes.values() if v is not NOW), *key.values()])
            saved = dict(cur.fetchone())
            for log in logs:
                log(cur, saved)
    finally:
        conn.close()
    if change:
        try:
            record_change(*change)
        except Exception:   # the write is saved: an error now would invite a second, duplicate write
            _log.exception("write to %s %s saved, but noting change %s failed; other workers catch up at their next full read", table, key, change)
    return saved


def run(database: str, fn: Callable, change: tuple[str, str] | list[tuple[str, str]] | Callable | None = None):
    """Run fn(cursor) in ONE transaction (commit when it returns, roll back when it raises), then note `change` (one (kind, ref) or a list)
    as update() does (a callable gets fn's result and returns them). For writes whose new value depends on the locked row, which update() cannot express. Returns fn's result."""
    if database not in _POOLS:
        raise ValueError(f"writes.run does not support db {database!r}")
    conn = _POOLS[database]()
    try:
        with conn, conn.cursor() as cur:
            result = fn(cur)
    finally:
        conn.close()
    change = change(result) if callable(change) else change
    for c in ([change] if isinstance(change, tuple) else change or []):
        try:
            record_change(*c)
        except Exception:   # the write is saved: an error now would invite a second, duplicate write
            _log.exception("write on %s saved, but noting change %s failed; other workers catch up at their next full read", database, c)
    return result


def insert(database: str, table: str, row: dict, *, returning: tuple[str, ...], logs: list[Callable],
           change: tuple[str, str] | None = None) -> dict:
    """INSERT one row, then the logs, in one transaction (a failing log rolls the row back), then note `change` as update() does.
    Every log is called as log(cur, saved), as in update(); saved = the `returning` columns of the new row (a log needs its id)."""
    if database not in _POOLS:
        raise ValueError(f"writes.insert does not support db {database!r}")
    if not row or not returning:
        raise ValueError("row and returning must not be empty")
    cols = sql.SQL(", ").join(sql.Identifier(c) for c in row)
    back = sql.SQL(", ").join(sql.Identifier(c) for c in returning)
    conn = _POOLS[database]()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING {}").format(
                sql.Identifier(table), cols, sql.SQL(", ").join([sql.Placeholder()] * len(row)), back),
                [Json(v) if isinstance(v, dict) else v for v in row.values()])
            saved = dict(cur.fetchone())
            for log in logs:
                log(cur, saved)
    finally:
        conn.close()
    if change:
        try:
            record_change(*change)
        except Exception:   # the row is saved: an error now would invite a second, duplicate insert
            _log.exception("insert into %s saved, but noting change %s failed; other workers catch up at their next full read", table, change)
    return saved
