"""The one way Supply CRM writes to the old apps' tables.

update() locks the row (exactly one must match), lets `guard` refuse on the locked row (it sees key + changed + guard_cols
columns only), updates ONLY the given columns, runs the app's own logs (callables taking the cursor) in the same
transaction, and commits once. Refusal, missing row or a failing log rolls everything back.
With `change` = (kind, ref) of the merged flats' record (services/units.py), that record is noted in supplycrm_changes once the
commit is done, so every worker re-reads it (api/units.py). Its ref must be exactly as the portal stores it (units.patch matches exact case).
"CP" writes are not built yet (they need their own write pool).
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

_POOLS = {"props": lambda: db.get_props_write_conn(), "direct": lambda: db.get_conn()}


class Refused(Exception):
    """The guard said no; the message is for the person who clicked."""


def props_log(uid, action, category, actor_email, actor_name, details, dashboard="Supply CRM"):
    """Properties activity_logs row, as a callable(cur). created_at stays the column default (naive IST)."""
    def run(cur):
        cur.execute("INSERT INTO activity_logs (uid, action, category, actor_email, actor_name, details, dashboard) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (uid, action, category, actor_email, actor_name, Json(details), dashboard))
    return run


def direct_log(entity_id, action, actor_user_id, actor_email, metadata, entity_type="inventory"):
    """Direct's activity_log row, as a callable(cur), through services.activity.log."""
    return lambda cur: activity.log(cur, actor_user_id=actor_user_id, actor_email=actor_email, entity_type=entity_type,
                                    entity_id=entity_id, action=action, metadata=metadata)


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
            sets = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in changes)
            cur.execute(sql.SQL("UPDATE {} SET {} WHERE {} RETURNING {}").format(sql.Identifier(table), sets, where, back),
                        [*(Json(v) if isinstance(v, dict) else v for v in changes.values()), *key.values()])
            saved = dict(cur.fetchone())
            for log in logs:
                log(cur)
    finally:
        conn.close()
    if change:
        try:
            record_change(*change)
        except Exception:   # the write is saved: an error now would invite a second, duplicate write
            _log.exception("write to %s %s saved, but noting change %s failed; other workers catch up at their next full read", table, key, change)
    return saved
