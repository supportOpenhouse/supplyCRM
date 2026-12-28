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


def direct_user(email: str) -> dict | None:
    """The active Direct `users` row for `email` (case-insensitive, lowest id): id, email, name, role, cities, society,
    micro_market. Also Direct's own g.user (direct/api/auth.py)."""
    (d,) = _rows(get_conn, ["SELECT id, email, name, role, cities, society, micro_market FROM users "
                            "WHERE lower(email) = %s AND is_active ORDER BY id LIMIT 1"], email.strip().lower())
    return d


def cp_user(email: str) -> dict | None:
    """The CP staff row for `email` (case-insensitive, lowest id), read as CP's own login reads it (CP routes/auth_routes.py
    _fetch_active_rm, then _fetch_active_cp): an rms row with COALESCE(is_active, TRUE) first, else an admin channel_partner
    with is_active = TRUE (NULL = inactive there). {kind: "rm" | "admin", role: CP's role (viewer > manager > rm), ...the row}.
    Also CP's g.user (cp/auth.py)."""
    rm, cpa = _rows(get_cp_conn, [
        "SELECT id, name, phone, email, city, is_manager, manager_ids, COALESCE(is_viewer, FALSE) AS is_viewer FROM rms "
        "WHERE lower(email) = %s AND COALESCE(is_active, TRUE) ORDER BY id LIMIT 1",
        "SELECT id, cp_code, name, phone, company, is_admin, role, micro_markets, city FROM channel_partners "
        "WHERE lower(email) = %s AND role = 'admin' AND is_active = TRUE ORDER BY id LIMIT 1"], email.strip().lower())
    if rm:
        return {**rm, "kind": "rm", "role": "viewer" if rm["is_viewer"] else "manager" if rm["is_manager"] else "rm"}
    return {**cpa, "kind": "admin"} if cpa else None


def who(email: str) -> dict | None:
    """The person behind `email` (case-insensitive) or None when no table has an active row for it.
    Two rows with one email: the active one with the lowest id."""
    email = email.strip().lower()
    d = direct_user(email)
    t, f = _rows(get_props_conn, [
        "SELECT name, role FROM dashboard_users WHERE lower(email) = %s ORDER BY id LIMIT 1",
        "SELECT id, name, is_admin, is_super, is_manager, is_top_manager, managed_team FROM users WHERE lower(email) = %s AND is_active ORDER BY id LIMIT 1"], email)
    c = cp_user(email)
    if not (d or t or f or c):
        return None
    cp = c and {"kind": c["kind"], "id": c["id"], "role": c["role"], **({"city": c["city"]} if c["kind"] == "rm" else {})}
    return {
        "email": email,
        "name": next(r["name"] for r in (d, f, t, c) if r and r["name"]) if any(r and r["name"] for r in (d, f, t, c)) else email,
        "direct": {"id": d["id"], "role": d["role"], "cities": d["cities"]} if d else None,
        "tracker": {"role": t["role"]} if t else None,
        "forms": {"id": f["id"], "name": f["name"], "is_admin": bool(f["is_admin"] or f["is_super"]), "is_manager": bool(f["is_manager"]),
                  "is_top_manager": bool(f["is_top_manager"]), "managed_team": f["managed_team"]} if f else None,
        "cp": cp,
    }


def is_admin(p: dict) -> bool:
    """Direct Inventory admins only, until Phase 5 gives each portal its own roles (user, Dec 23).
    Tracker, Forms and CP admins are members here: a Tracker admin is not a Direct admin."""
    return bool(p["direct"] and p["direct"]["role"] == "admin")
