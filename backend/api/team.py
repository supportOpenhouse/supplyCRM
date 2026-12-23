"""The Tracker's Team page: who is on each manager's team (spec docs/phase1-tracker-spec.md §4). Admins only.

Reads and writes the Forms `users.managed_team` (jsonb), which decides which flats a manager sees and who gets CCs and WhatsApps in Forms,
Transaction Management and the Acquired-property dashboard. Nothing caches it: people.who reads it per request.
The new list is computed from the LOCKED row (the Tracker read it unlocked) and the change is logged (the Tracker logged nothing).
"""
from __future__ import annotations

import json

from flask import Blueprint, g, jsonify, request

from .. import db, writes
from ..services import tracker
from .auth import require_page

bp = Blueprint("team", __name__, url_prefix="/api/team")


@bp.errorhandler(LookupError)
def _missing(e):
    return jsonify({"error": str(e)}), 404


class Invalid(Exception):
    pass


@bp.errorhandler(Invalid)
def _invalid(e):
    return jsonify({"error": str(e)}), 400


def parse_team(v) -> list[str]:
    """The Tracker's parseTeam: a list, or a JSON string of one; names trimmed, empty ones dropped."""
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            v = []
    return [n.strip() for n in v if isinstance(n, str) and n.strip()] if isinstance(v, list) else []


@bp.get("")
@require_page("team")
def listing():
    conn = db.get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT u.name, u.email, u.managed_team FROM users u JOIN dashboard_users du ON LOWER(du.email) = LOWER(u.email)
                           WHERE du.role = 'manager'""")
            managers = cur.fetchall()
            cur.execute("""SELECT DISTINCT u.name FROM users u LEFT JOIN dashboard_users du ON LOWER(du.email) = LOWER(u.email)
                           WHERE u.name IS NOT NULL AND btrim(u.name) <> '' AND (du.role IS NULL OR du.role NOT IN ('manager', 'admin')) ORDER BY u.name""")
            candidates = [r["name"] for r in cur.fetchall()]
    finally:
        conn.close()
    out = sorted(({"name": m["name"], "email": m["email"], "employees": parse_team(m["managed_team"])} for m in managers if (m["name"] or "").strip()),
                 key=lambda m: m["name"].casefold())
    return jsonify({"managers": out, "candidates": candidates})


@bp.patch("")
@require_page("team")
def change():
    b = request.get_json(silent=True) or {}
    target, employee, action = (str(b.get(k) or "").strip() for k in ("managerEmail", "employee", "action"))
    if not target or not employee or not action:
        raise Invalid("managerEmail, employee and action are required")
    if action not in ("add", "remove"):
        raise Invalid("action must be add or remove")
    target = target.lower()
    p = g.user["person"]

    def write(cur):
        cur.execute("SELECT role FROM dashboard_users WHERE LOWER(email) = %s LIMIT 1", (target,))
        r = cur.fetchone()
        if not r or r["role"] != "manager":
            raise Invalid("Target user is not a manager")
        cur.execute("SELECT managed_team FROM users WHERE LOWER(email) = %s FOR UPDATE", (target,))      # lock, then compute from this value
        row = cur.fetchone()
        if not row:
            raise LookupError("Manager not found")
        team, low = parse_team(row["managed_team"]), employee.lower()
        new = team + [employee] if action == "add" and low not in {n.lower() for n in team} else [n for n in team if n.lower() != low] if action == "remove" else team
        if new == team:
            return new                                                  # a duplicate add / a name that is not there: nothing to write or log
        cur.execute("UPDATE users SET managed_team = %s WHERE LOWER(email) = %s", (json.dumps(new), target))      # JSON string param, as the Tracker's driver sends it
        tracker.log(target, "team_changed", "admin", {"manager": target, "employee": employee, "action": action}, p)(cur)
        return new

    return jsonify({"employees": writes.run("props", write)})
