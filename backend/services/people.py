"""One person from the four user tables (Direct users, Forms users, Tracker dashboard_users, CP rms / CP admins).
who(email) is the single place that knows which table says what; token, access and scope code read this dict.
"""
from ..db import get_conn, get_cp_conn, get_props_conn


def _rows(getter, queries, email):
    """One connection, one query each; every query takes the lower-cased email and returns at most one row."""
    conn = getter()
    try:
        with conn.cursor() as cur:
            out = []
            for q in queries:
                cur.execute(q, (email,))
                out.append(cur.fetchone())
            return out
    finally:
        conn.close()


def who(email: str) -> dict | None:
    """The person behind `email` (case-insensitive) or None when no table has an active row for it.
    Two rows with one email: the active one with the lowest id."""
    email = email.strip().lower()
    (d,) = _rows(get_conn, ["SELECT id, name, role, cities FROM users WHERE lower(email) = %s AND is_active ORDER BY id LIMIT 1"], email)
    t, f = _rows(get_props_conn, [
        "SELECT name, role FROM dashboard_users WHERE lower(email) = %s ORDER BY id LIMIT 1",
        "SELECT id, name, is_admin, is_super, is_manager, is_top_manager, managed_team FROM users WHERE lower(email) = %s AND is_active ORDER BY id LIMIT 1"], email)
    rm, cpa = _rows(get_cp_conn, [
        "SELECT id, name, is_manager, is_viewer, city FROM rms WHERE lower(email) = %s AND COALESCE(is_active, TRUE) ORDER BY id LIMIT 1",
        "SELECT id, name FROM channel_partners WHERE lower(email) = %s AND role = 'admin' AND COALESCE(is_active, TRUE) ORDER BY id LIMIT 1"], email)
    if not (d or t or f or rm or cpa):
        return None
    cp = ({"kind": "rm", "id": rm["id"], "role": "manager" if rm["is_manager"] else "viewer" if rm["is_viewer"] else "rm", "city": rm["city"]} if rm
          else {"kind": "admin", "id": cpa["id"], "role": "admin"} if cpa else None)
    return {
        "email": email,
        "name": next(r["name"] for r in (d, f, t, rm, cpa) if r and r["name"]) if any(r and r["name"] for r in (d, f, t, rm, cpa)) else email,
        "direct": {"id": d["id"], "role": d["role"], "cities": d["cities"]} if d else None,
        "tracker": {"role": t["role"]} if t else None,
        "forms": {"id": f["id"], "name": f["name"], "is_admin": bool(f["is_admin"] or f["is_super"]), "is_manager": bool(f["is_manager"]),
                  "is_top_manager": bool(f["is_top_manager"]), "managed_team": f["managed_team"]} if f else None,
        "cp": cp,
    }


def is_admin(p: dict) -> bool:
    """Direct admin, Tracker admin, or Forms admin / super. A CP admin is NOT a Supply CRM admin."""
    return bool((p["direct"] and p["direct"]["role"] == "admin") or (p["tracker"] and p["tracker"]["role"] == "admin") or (p["forms"] and p["forms"]["is_admin"]))
