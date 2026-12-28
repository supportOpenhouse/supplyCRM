"""One person from the four user tables (Direct users, Forms users, Tracker dashboard_users, CP rms / CP admins).
who(email) is the single place that knows which table says what; token, access and scope code read this dict.
"""
from concurrent.futures import ThreadPoolExecutor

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
    Two rows with one email: the active one with the lowest id. A Forms row and none of them active = None, whatever the other
    tables say: turning someone off in Forms ends all their access here (is_active NULL = inactive, as in Forms)."""
    email = email.strip().lower()
    with ThreadPoolExecutor(3) as at_once:      # every request asks this: wait for the slowest database, not for all three in turn
        d, tf, c = at_once.submit(direct_user, email), at_once.submit(_rows, get_props_conn, [
            "SELECT name, role FROM dashboard_users WHERE lower(email) = %s ORDER BY id LIMIT 1",
            "SELECT id, name, is_active, is_admin, is_super, is_manager, is_top_manager, managed_team, supplycrm_access, allowed_forms FROM users "
            "WHERE lower(email) = %s ORDER BY is_active IS TRUE DESC, id LIMIT 1"], email), at_once.submit(cp_user, email)
    d, (t, f), c = d.result(), tf.result(), c.result()
    if f and not f["is_active"]:
        return None
    if not (d or t or f or c):
        return None
    cp = c and {"kind": c["kind"], "id": c["id"], "role": c["role"], **({"city": c["city"]} if c["kind"] == "rm" else {})}
    return {
        "email": email,
        "name": next(r["name"] for r in (d, f, t, c) if r and r["name"]) if any(r and r["name"] for r in (d, f, t, c)) else email,
        "direct": {"id": d["id"], "role": d["role"], "cities": d["cities"]} if d else None,
        "tracker": {"role": t["role"]} if t else None,
        "forms": {"id": f["id"], "name": f["name"], "is_admin": bool(f["is_admin"] or f["is_super"]), "is_super": bool(f["is_super"]), "is_manager": bool(f["is_manager"]),
                  "is_top_manager": bool(f["is_top_manager"]), "managed_team": f["managed_team"], "access": f["supplycrm_access"], "allowed_forms": f["allowed_forms"] or []} if f else None,
        "cp": cp,
    }


def everyone() -> list[dict]:
    """Every active person (who()'s rules per table), for a super admin's "view as" list: [{email, name, apps}] by name.
    Name = the first one found in who()'s order (Direct, Forms, Tracker, CP); apps = e.g. ["Direct admin", "CP rm"]."""
    out: dict[str, dict] = {}
    for getter, app, q in [
        (get_conn, "Direct", "SELECT email, name, role FROM users WHERE is_active AND email <> ''"),
        (get_props_conn, "Forms", "SELECT email, name, CASE WHEN is_admin OR is_super THEN 'admin' WHEN is_top_manager THEN 'top manager' "
                                  "WHEN is_manager THEN 'manager' END AS role FROM users WHERE is_active AND email <> ''"),
        (get_props_conn, "Tracker", "SELECT email, name, role FROM dashboard_users WHERE email <> ''"),
        (get_cp_conn, "CP", "SELECT email, name, CASE WHEN COALESCE(is_viewer, FALSE) THEN 'viewer' WHEN is_manager THEN 'manager' "
                            "ELSE 'rm' END AS role FROM rms WHERE COALESCE(is_active, TRUE) AND email <> ''"),
        (get_cp_conn, "CP", "SELECT email, name, 'admin' AS role FROM channel_partners WHERE role = 'admin' AND is_active = TRUE AND email <> ''"),
        # last: a Forms row and none active = nobody, as in who()
        (get_props_conn, None, "SELECT lower(email) AS email FROM users GROUP BY 1 HAVING NOT bool_or(COALESCE(is_active, FALSE))"),
    ]:
        conn = getter()
        try:
            with conn.cursor() as cur:
                cur.execute(q)
                for r in cur.fetchall():
                    if app is None:
                        out.pop(r["email"], None)
                        continue
                    p = out.setdefault(r["email"].strip().lower(), {"email": r["email"].strip().lower(), "name": "", "apps": []})
                    p["name"] = p["name"] or (r["name"] or "").strip()
                    p["apps"].append(f"{app} {r['role']}" if r["role"] else app)
        finally:
            conn.close()
    return sorted(out.values(), key=lambda p: (p["name"] or p["email"]).casefold())


def is_admin(p: dict) -> bool:
    """Forms admins and super users (who() folds the two into is_admin) (user, Dec 28). Direct, Tracker and CP admins without
    that flag are members here."""
    return bool(p["forms"] and p["forms"]["is_admin"])
