"""Combined activity logs of the three supply databases, newest first. Read-only.

Times: Direct activity_log and CP activity_log / submission_events are timestamptz (converted to IST);
Properties activity_logs.created_at is naive IST (Forms writes NOW() AT TIME ZONE 'Asia/Kolkata').
Row = {at, app, action, actor, ref, details}; app = Direct | CP | Properties.
"""
from __future__ import annotations

import re
from datetime import datetime, tzinfo

from ..db import get_conn, get_cp_conn, get_props_conn
from .units import IST

MAX_LIMIT = 200
SENSITIVE = re.compile(r"bank|account|ifsc|pan|aadhaar|aadhar|kyc|loan|cheque|upi", re.I)   # never show bank / KYC / loan values


def hide(v):
    """`v` with the value of every sensitive key replaced by "hidden" (the key stays, so the field name still shows)."""
    if isinstance(v, dict):
        return {k: "hidden" if SENSITIVE.search(k) else hide(x) for k, x in v.items()}
    if isinstance(v, list):
        return [hide(x) for x in v]
    return v


def ist(at: datetime, naive_in: tzinfo | None = None) -> datetime:
    """An aware IST datetime. A naive value must say which zone it was stored in."""
    if at.tzinfo is None:
        at = at.replace(tzinfo=naive_in)
    return at.astimezone(IST)


def merge(lists: list[list[dict]], limit: int) -> list[dict]:
    return sorted((r for rows in lists for r in rows), key=lambda r: r["at"], reverse=True)[:limit]


def _query(get, sql: str, where: list[str], params: list, limit: int) -> list[dict]:
    conn = get()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql.format(where=(" WHERE " + " AND ".join(where)) if where else ""), [*params, limit])
            return cur.fetchall()
    finally:
        conn.close()


def _where(f: dict, before, cols: dict, naive_in: tzinfo | None = None) -> tuple[list[str], list]:
    """cols: filter name -> SQL expression (omit = that filter can't match this table)."""
    where, params = [], []
    if before is not None:
        where.append(f"{cols['at']} < %s")
        params.append(before.astimezone(naive_in).replace(tzinfo=None) if naive_in else before)
    for k in ("action", "actor"):
        if f.get(k):
            where.append(f"{cols[k]} = %s")
            params.append(f[k])
    return where, params


def _direct(before, limit, f):
    where, params = _where(f, before, {"at": "created_at", "action": "action", "actor": "actor_email"})
    secret = lambda r: bool(r["field"] and SENSITIVE.search(r["field"]))
    return [{"at": ist(r["created_at"]), "app": "Direct", "action": r["action"], "actor": r["actor_email"], "ref": r["entity_id"],
             "details": hide({k: v for k, v in (("entity_type", r["entity_type"]), ("field", r["field"]),
                                                ("before", "hidden" if secret(r) and r["before_value"] is not None else r["before_value"]),
                                                ("after", "hidden" if secret(r) and r["after_value"] is not None else r["after_value"]),
                                                ("metadata", r["metadata"])) if v is not None})}
            for r in _query(get_conn, "SELECT created_at, actor_email, entity_type, entity_id, action, field, before_value, after_value, metadata "
                                      "FROM activity_log{where} ORDER BY created_at DESC LIMIT %s", where, params, limit)]


def _cp(before, limit, f):
    who = "actor_type || ':' || COALESCE(actor_id::text, '')"
    where, params = _where(f, before, {"at": "created_at", "action": "action", "actor": who})
    rows = [{"at": ist(r["created_at"]), "app": "CP", "action": r["action"], "actor": r["actor"], "ref": r["entity_uid"], "details": hide(r["details"])}
            for r in _query(get_cp_conn, f"SELECT created_at, action, {who} AS actor, entity_uid, details FROM activity_log{{where}} ORDER BY created_at DESC LIMIT %s",
                            where, params, limit)]
    who = "CASE WHEN actor_rm_id IS NOT NULL THEN 'rm:' || actor_rm_id WHEN actor_cp_id IS NOT NULL THEN 'cp:' || actor_cp_id END"
    where, params = _where(f, before, {"at": "created_at", "action": "kind", "actor": who})
    rows += [{"at": ist(r["created_at"]), "app": "CP", "action": r["kind"], "actor": r["actor"], "ref": str(r["submission_id"]),
              "details": {k: v for k, v in (("from_status", r["from_status"]), ("to_status", r["to_status"]), ("text", r["text"])) if v is not None}}
             for r in _query(get_cp_conn, f"SELECT created_at, kind, {who} AS actor, submission_id, from_status, to_status, text FROM submission_events"
                                          "{where} ORDER BY created_at DESC LIMIT %s", where, params, limit)]
    return rows


def _props(before, limit, f):
    where, params = _where(f, before, {"at": "created_at", "action": "action", "actor": "actor_email"}, naive_in=IST)
    if f.get("dashboard"):
        where.append("dashboard = %s")
        params.append(f["dashboard"])
    return [{"at": ist(r["created_at"], IST), "app": "Properties", "action": r["action"], "actor": r["actor_email"], "ref": r["uid"], "details": hide(r["details"])}
            for r in _query(get_props_conn, "SELECT created_at, action, actor_email, uid, details FROM activity_logs{where} "
                                            "ORDER BY created_at DESC LIMIT %s", where, params, limit)]


SOURCES = {"Direct": _direct, "CP": _cp, "Properties": _props}


def page(before: datetime | None, limit: int, filters: dict) -> list[dict]:
    """The newest `limit` rows older than `before` (aware), across the sources the `app` filter allows."""
    limit = max(1, min(limit, MAX_LIMIT))
    return merge([fn(before, limit, filters) for app, fn in SOURCES.items() if not filters.get("app") or filters["app"] == app], limit)
