"""The activity logs of every supply app as one list. Read-only.

Direct and CP keep their own tables; every other app (Forms, the Supply Tracker, Transaction Management, Supply CRM, …) writes to
activity_logs in the Properties database and names itself in `dashboard`. One row = {id, app, at (IST), uid, actor, email, action,
category, details}: `details` is the app's own record of the change, in its own shape (frontend components/LogDetails.jsx reads it),
with every bank / KYC / loan value replaced by "hidden". A search never finds a row by such a value either.

CP writes most things twice in one transaction: an activity_log row and a submission_event. The event is left out then, except
"Unit flagged …", which only the event tells.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from ..db import get_conn, get_cp_conn, get_props_conn
from .units import IST

PAGE_SIZE = 100
MAX_ROWS = 10_000       # how far back the pages go; further back = narrower filters
MAX_CSV = 50_000
SORTS = ("at", "app", "uid", "actor", "action", "category")

# Names of bank / KYC / loan fields, for Python and for Postgres. The short ones only as whole words, or occu-pan-cy would match
# (LAN = loan account number, SOA = statement of account, LOD = the bank's list of documents).
_SECRET = r"(bank|account|ifsc|aadhaa?r|kyc|loan|cheque|sanction|neft|(?<![a-z])(pan|upi|lan|emi|soa|lod)(?![a-z]))"
SENSITIVE = re.compile(_SECRET, re.I)
_SECRET_JSON = rf'("[^"]*{_SECRET}[^"]*": |"field": "[^"]*{_SECRET}[^"]*")'      # the same two cases as hide(), in a jsonb's text

_STAFF = "a.actor_type IN ('rm', 'manager')"
_CP = {"app": "'CP'", "name": "COALESCE(rm.name, cp.name)", "email": "COALESCE(NULLIF(rm.email, ''), NULLIF(cp.email, ''), cp.cp_code)"}
_MAIL = "lower(NULLIF(rm.email, '')), lower(NULLIF(cp.email, ''))"

# Each table in the same words. `a` = its rows; who = one key per person in every app (the email, else CP's own id), or per machine.
SOURCES: dict[str, dict] = {
    "direct": {
        "get": get_conn, "at": "a.created_at", "app": "'Direct'", "uid": "a.entity_id", "action": "a.action", "category": "a.entity_type",
        "table": "activity_log a LEFT JOIN (SELECT lower(email) AS email, max(name) AS name FROM users GROUP BY 1) u ON u.email = lower(a.actor_email)",
        "name": "u.name", "email": "a.actor_email",
        # one machine writes under a new name for every batch: apps-script:direct-inventory:batch-5/77
        "who": "CASE WHEN a.actor_email ~ '^(apps-script|claude-code):' THEN split_part(a.actor_email, ':', 1) ELSE lower(a.actor_email) END",
        "text": "concat_ws(' ', a.field, a.before_value, a.after_value, a.metadata::text)",
        "details": "jsonb_build_object('field', a.field, 'before_value', a.before_value, 'after_value', a.after_value, 'metadata', a.metadata)"},
    "cp": {
        **_CP, "get": get_cp_conn, "at": "a.created_at", "uid": "a.entity_uid", "action": "a.action", "category": "a.category",
        "table": f"activity_log a LEFT JOIN rms rm ON {_STAFF} AND rm.id = a.actor_id LEFT JOIN channel_partners cp ON a.actor_type IN ('admin', 'cp') AND cp.id = a.actor_id",
        "who": f"COALESCE({_MAIL}, CASE WHEN {_STAFF} THEN 'rm:' ELSE 'cp:' END || a.actor_id, a.actor_type)",
        "text": "a.details::text", "details": "a.details"},
    "cp_event": {
        **_CP, "get": get_cp_conn, "at": "a.created_at", "uid": "s.public_id", "action": "a.kind", "category": "'submission'",
        "table": "submission_events a JOIN submissions s ON s.id = a.submission_id LEFT JOIN rms rm ON rm.id = a.actor_rm_id LEFT JOIN channel_partners cp ON cp.id = a.actor_cp_id",
        "only": "(a.text LIKE 'Unit flagged%%' OR NOT EXISTS (SELECT 1 FROM activity_log l WHERE l.entity_type = 'submission' AND l.entity_id = a.submission_id AND l.created_at = a.created_at))",
        "who": f"COALESCE({_MAIL}, 'rm:' || a.actor_rm_id, 'cp:' || a.actor_cp_id, 'system')",
        "text": "concat_ws(' ', a.from_status, a.to_status, a.text)",
        "details": "jsonb_strip_nulls(jsonb_build_object('from', a.from_status, 'to', a.to_status, 'text', a.text))"},
    "props": {      # created_at is naive IST
        "get": get_props_conn, "at": "a.created_at AT TIME ZONE 'Asia/Kolkata'", "app": "COALESCE(NULLIF(a.dashboard, ''), 'Unnamed app')", "uid": "a.uid", "action": "a.action",
        "category": "a.category", "table": "activity_logs a", "name": "NULLIF(a.actor_name, '')", "email": "NULLIF(a.actor_email, '')",
        "who": "COALESCE(NULLIF(lower(a.actor_email), ''), NULLIF(a.actor_name, ''), 'system')", "text": "a.details::text", "details": "a.details"},
}


def hide(v):
    """`v` with every bank / KYC / loan value replaced by "hidden": the value under a key that names one, and everything beside a
    "field" that names one ({"field": "Loan Bank", "value": …}). The names stay."""
    if isinstance(v, dict):
        about = isinstance(v.get("field"), str) and SENSITIVE.search(v["field"])
        return {k: "hidden" if x is not None and k != "field" and (about or SENSITIVE.search(k)) else hide(x) for k, x in v.items()}
    if isinstance(v, list):
        return [hide(x) for x in v]
    return v


def _ask(query) -> dict[str, list[dict]]:
    """{table: rows} for query(name, SOURCES[name]) = (sql, params), or None to leave that table out. The three databases side by side,
    CP's two tables one after the other: a second connection takes longer to open than their query."""
    def one(names):
        asked = {n: q for n in names if (q := query(n, SOURCES[n]))}
        if not asked:
            return {}
        conn = SOURCES[names[0]]["get"]()
        try:
            with conn, conn.cursor() as cur:
                out = {}
                for n, (sql, params) in asked.items():
                    cur.execute(sql, params)
                    out[n] = cur.fetchall()
                return out
        finally:
            conn.close()
    with ThreadPoolExecutor(3) as pool:
        return {n: rows for part in pool.map(one, (("direct",), ("cp", "cp_event"), ("props",))) for n, rows in part.items()}


def _from(s: dict, f: dict) -> tuple[str, list]:
    """FROM … WHERE for the filters: app / action / category / actor = lists of exact values, from / to = IST days (both included),
    q = every word must be somewhere in the row."""
    where, params = [s.get("only", "TRUE")], []
    for k, col in (("app", "app"), ("action", "action"), ("category", "category"), ("actor", "who")):
        if f.get(k):
            where.append(f"{s[col]} = ANY(%s)")
            params.append(list(f[k]))
    if f.get("from"):
        where.append(f"{s['at']} >= %s::date::timestamp AT TIME ZONE 'Asia/Kolkata'")
        params.append(f["from"])
    if f.get("to"):
        where.append(f"{s['at']} < (%s::date + 1)::timestamp AT TIME ZONE 'Asia/Kolkata'")
        params.append(f["to"])
    for word in (f.get("q") or "").split():
        like = "%" + re.sub(r"([\\%_])", r"\\\1", word) + "%"
        head = ", ".join(s[k] for k in ("uid", "name", "email", "action", "category", "app"))
        where.append(f"(concat_ws(' ', {head}) ILIKE %s OR ({s['text']} ILIKE %s AND ({s['details']})::text !~* %s))")
        params += [like, like, _SECRET_JSON]
    return f"FROM {s['table']} WHERE {' AND '.join(where)}", params


def find(f: dict, sort: str, desc: bool, n: int) -> tuple[int, list[tuple]]:
    """How many rows match in all, and the first n as (table, id), in the asked order (newest first among equals)."""
    apps = set(f.get("app") or ())

    def query(_, s):
        own = s["app"].strip("'")
        if apps and (own not in apps if own in ("Direct", "CP") else apps <= {"Direct", "CP"}):
            return None                     # none of the picked apps writes to this table
        col = f"{s['name']}, {s['email']}" if sort == "actor" else s[sort]
        key = col if sort == "at" else f"lower(COALESCE({col}, '')) COLLATE \"C\""       # "C" = the order Python sorts text in
        where, params = _from(s, f)
        return (f"WITH m AS (SELECT a.id, {s['at']} AS at, {key} AS k {where}) SELECT id, at, k, (SELECT count(*) FROM m) AS total FROM m "
                f"ORDER BY k {'DESC' if desc else 'ASC'}, at DESC, id DESC LIMIT %s"), [*params, n]
    got = _ask(query)
    rows = sorted(((r["k"], r["at"], r["id"], name) for name, part in got.items() for r in part), key=lambda r: (r[1], r[2]), reverse=True)
    rows.sort(key=lambda r: r[0], reverse=desc)
    return sum(part[0]["total"] for part in got.values() if part), [(name, i) for _, _, i, name in rows[:n]]


def rows(keys: list[tuple]) -> list[dict]:
    """The full rows for (table, id) pairs, in the order given."""
    ids: dict[str, list] = {}
    for name, i in keys:
        ids.setdefault(name, []).append(i)
    cols = (("at", "at"), ("app", "app"), ("uid", "uid"), ("name", "actor"), ("email", "email"), ("action", "action"), ("category", "category"), ("details", "details"))
    got = _ask(lambda name, s: name in ids and (f"SELECT a.id, {', '.join(f'{s[k]} AS {out}' for k, out in cols)} FROM {s['table']} WHERE a.id = ANY(%s)", [ids[name]]))
    found = {(name, r["id"]): {**r, "id": f"{name}:{r['id']}", "at": r["at"].astimezone(IST), "details": hide(r["details"])} for name, part in got.items() for r in part}
    return [found[k] for k in keys if k in found]


def options() -> dict:
    """What the filters offer: {apps: [{app, actions, categories, actors}], people: [[who, label]]}, staff first in `people`."""
    def query(_, s):
        where, params = _from(s, {})
        return (f"SELECT {s['app']} AS app, {s['action']} AS action, {s['category']} AS category, {s['who']} AS who, {s['name']} AS name, "
                f"{s['email']} AS email, count(*) AS n {where} GROUP BY 1, 2, 3, 4, 5, 6"), params
    combos = [r for part in _ask(query).values() for r in part]
    apps: dict[str, dict[str, set]] = {}
    names: dict[str, tuple[int, str]] = {}
    for r in combos:
        a = apps.setdefault(r["app"], {"actions": set(), "categories": set(), "actors": set()})
        for k, v in (("actions", r["action"]), ("categories", r["category"]), ("actors", r["who"])):
            if v:
                a[k].add(v)
        if r["who"] and r["name"]:         # the name used most, with the email or the CP code
            tag = r["who"] if "@" in r["who"] else r["email"] if r["who"].startswith("cp:") else None
            names[r["who"]] = max(names.get(r["who"], (0, "")), (r["n"], f"{r['name']} · {tag}" if tag else r["name"]))
    label = {w: names[w][1] if w in names else {"apps-script": "Apps Script Sync", "system": "System"}.get(w, w) for a in apps.values() for w in a["actors"]}
    order = sorted(label, key=lambda w: ("@" not in w, w.startswith("cp:"), label[w].lower()))
    first = {"Direct": 0, "CP": 1}
    return {"apps": [{"app": app, **{k: sorted(v) for k, v in a.items()}} for app, a in sorted(apps.items(), key=lambda x: (first.get(x[0], 2), x[0]))],
            "people": [[w, label[w]] for w in order]}
