"""Reading and writing one flat's `properties` row for the forms. Columns are always named, never SELECT *: the row holds bank, KYC and loan
values, and only the form that needs one may ask for it (user, Dec 28: shown only inside Form 3 / Form 5, to people who see that flat)."""
from __future__ import annotations

import logging
import threading
from datetime import date, datetime
from decimal import Decimal

from psycopg2 import sql
from psycopg2.extras import Json

from .. import writes
from ..db import get_props_conn
from . import auth

log = logging.getLogger(__name__)


class Stop(Exception):
    """Refuse with this answer; inside run() everything written so far is rolled back. Stop("text", 409) or Stop({...}, 409)."""

    def __init__(self, body, status: int = 400):
        self.body, self.status = body if isinstance(body, dict) else {"error": body}, status
        super().__init__(self.body.get("error"))


def query(q: str, params=()) -> list[dict]:
    conn = get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(q, params)
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def _select(cur, uid: str, cols, lock: bool) -> dict | None:
    cur.execute(sql.SQL("SELECT {} FROM properties WHERE uid = %s" + (" FOR UPDATE" if lock else "")).format(
        sql.SQL(", ").join(map(sql.Identifier, dict.fromkeys(("uid", *auth.OWNERS, *cols))))), (uid,))
    r = cur.fetchone()
    return dict(r) if r else None


def _checked(row: dict | None, user: dict | None) -> dict:
    """An unknown flat and one that isn't theirs get the same answer. user None = a machine (the external API): no flat check."""
    if row is None or (user is not None and not auth.sees(user, row)):
        raise Stop("UID not found", 404)
    return row


def read(uid: str, cols, user: dict | None) -> dict:
    """The flat's `cols` (+ uid and the three owner columns), or Stop 404."""
    conn = get_props_conn()
    try:
        with conn.cursor() as cur:
            return _checked(_select(cur, uid, cols, False), user)
    finally:
        conn.close()


def lock(cur, uid: str, cols, user: dict | None) -> dict:
    """read(), inside run(), with the row locked: every rule is checked on this, never on what the page was showing."""
    return _checked(_select(cur, uid, cols, True), user)


def run(uid: str, fn):
    """fn(cur) in one transaction; then every worker is told to re-read the flat. Raise Stop to refuse and roll back."""
    return writes.run("props", fn, change=("F", uid))


def save(cur, uid: str, changes: dict) -> None:
    """UPDATE exactly these columns. writes.NOW = the database's NOW() (as Forms' stamps)."""
    sets = sql.SQL(", ").join(sql.SQL("{} = NOW()" if v is writes.NOW else "{} = %s").format(sql.Identifier(c)) for c, v in changes.items())
    cur.execute(sql.SQL("UPDATE properties SET {} WHERE uid = %s").format(sets),
                [*(Json(v) if isinstance(v, dict) else v for v in changes.values() if v is not writes.NOW), uid])


def note(cur, uid, action: str, category: str, user: dict | None, details: dict) -> int:
    """One activity_logs row as Forms wrote it (dashboard 'Forms', created_at = the column's IST default); returns its id."""
    cur.execute("INSERT INTO activity_logs (uid, action, category, actor_email, actor_name, dashboard, details) VALUES (%s, %s, %s, %s, %s, 'Forms', %s) RETURNING id",
                (uid, action, category, (user or {}).get("email"), (user or {}).get("name"), Json(details, dumps=_dumps)))
    return cur.fetchone()["id"]


def _dumps(o):
    import json
    return json.dumps(o, default=_plain, ensure_ascii=False)


def _plain(o):
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    raise TypeError(type(o))


def diff(old: dict, new: dict) -> dict:
    """{column: {old, new}} as Forms' logger.diffRows: skips created_at / updated_at / *_submitted_at; 5 and "5.0" are equal, so are None and None."""
    def number(v):
        try:
            return float(v) if not isinstance(v, (bool, dict, list)) and v not in (None, "") else None
        except (TypeError, ValueError):
            return None
    out = {}
    for k in dict.fromkeys([*old, *new]):
        if k in ("created_at", "updated_at") or k.endswith("_submitted_at"):
            continue
        o, n = old.get(k), new.get(k)
        if o == n or (number(o) is not None and number(o) == number(n)):
            continue
        out[k] = {"old": o, "new": n}
    return out


def note_submit(cur, uid, action: str, form_number: int, user, *, old: dict | None = None, new: dict | None = None, draft: bool = False) -> int:
    """Forms' logFormSubmit: first time <form>_submitted; `old` given = it was submitted before: <form>_resubmitted with the changes."""
    if old is None:
        return note(cur, uid, action, "form", user, {"form_number": form_number, "is_draft": draft})
    changes = diff(old, new)
    return note(cur, uid, action.replace("_submitted", "_resubmitted"), "form", user,
                {"form_number": form_number, "is_draft": draft, "resubmitted": True, "changed_fields": list(changes), "changes": changes})


def later(fn, *args, **kwargs) -> None:
    """WhatsApp and Calendar after the save: the person doesn't wait for them, and their failure never undoes the save (as Forms)."""
    def go():
        try:
            fn(*args, **kwargs)
        except Exception:
            log.exception("after-save step %s failed", fn.__name__)
    threading.Thread(target=go, daemon=True).start()


def answers(bp) -> None:
    """Every blueprint of this package: Stop becomes its JSON answer."""
    from flask import jsonify
    bp.register_error_handler(Stop, lambda e: (jsonify(e.body), e.status))
