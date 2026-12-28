"""The Users page (docs/users-access-design.md): Forms' own people table, Properties DB `users`, read whole and saved one person at a time.

The same rows drive Forms (which forms, its admin screens), the Tracker (a manager's team) and Transaction Management (who is copied on
mails). So a save leaves alone what the page can't show: names in a team that match nobody, forms that are closed now, and a second role
flag unless the role itself changes. The table also holds people's mail tokens: read COLS, never every column.
Nobody has a "my managers" column: someone's managers are the people whose managed_team holds their name (trimmed, any case).
"""
from __future__ import annotations

import json
import re
from collections import defaultdict

from psycopg2.extras import Json

from .. import config, db, writes
from . import access, tracker

# Forms' own list and labels (openhouse-forms public/admin.html, FORM_KEYS / FORM_LABELS). '*' = all of them. Other keys still stored on
# people are forms that are closed now: the page has no box for them.
FORMS = {"visit": "Audit", "token-request": "Token Req", "ama-details": "Co-owner & Loan", "final": "Key Handover"}
ROLES = {"admin": "is_admin", "top_manager": "is_top_manager", "manager": "is_manager", "rm": None}       # role -> its flag, highest first
FLAGS = ("is_super", "is_active", "can_assign", "can_visit")
FIELDS = ("name", "phone", "role", "allowed_forms", "managers", "team", "access", *FLAGS)       # what a save may hold
# the columns behind them: the ones Forms logs (routes/auth.js USER_TRACKED_FIELDS), and ours
EDITED = ("name", "phone", "allowed_forms", "is_admin", "is_manager", "is_top_manager", "can_assign", "can_visit", "is_super", "is_active", "supplycrm_access")
COLS = ", ".join(("id", "email", "managed_team", *EDITED))
CHANGED = "Someone has just changed this person. Reload to see it"


class Refused(Exception):
    """A save that isn't done: the HTTP status, and the text for the person who clicked."""

    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status = status


# ── reading ──────────────────────────────────────────────────────────

def parse_team(v) -> list[str]:
    """The Tracker's parseTeam: a list, or a JSON string of one; names trimmed, empty ones dropped."""
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            v = []
    return [n.strip() for n in v if isinstance(n, str) and n.strip()] if isinstance(v, list) else []


def role(r: dict) -> str:
    """The one role the page shows. Three people are an admin and a manager at once; a super user is an admin (people.is_admin)."""
    return "admin" if r["is_super"] else next(k for k, flag in ROLES.items() if not flag or r[flag])


def can_lead(r: dict) -> bool:
    """May be picked as someone's manager: an active manager, or an active admin who has a team already. The same people whose team
    counts in access.forms_team."""
    return bool(r["is_active"] and (r["is_manager"] or r["is_top_manager"] or role(r) == "admin" and parse_team(r["managed_team"])))


def _fold(name: str | None) -> str:
    """How every app matches a name in a team."""
    return (name or "").strip().lower()


def _one_spaced(name: str | None) -> str:
    return " ".join((name or "").split())


def _shape(rows) -> list[dict]:
    """The rows as the page gets them (listing adds what needs the other apps' rows)."""
    leads = defaultdict(list)                       # a name -> ids of the people whose team holds it
    for r in rows:
        for n in {_fold(n) for n in parse_team(r["managed_team"])}:
            leads[n].append(r["id"])
    out = []
    for r in rows:
        out.append({"id": r["id"], "name": (r["name"] or "").strip(), "email": r["email"], "phone": r["phone"] or "", "role": role(r),
                    "allowed_forms": r["allowed_forms"] or [], **{f: bool(r[f]) for f in FLAGS},
                    "managers": [i for i in leads.get(_fold(r["name"]), []) if i != r["id"]],
                    "team": list(dict.fromkeys(parse_team(r["managed_team"]))), "can_lead": can_lead(r),        # a name stored twice shows once
                    "access": r["supplycrm_access"]})
    return out


def _rows(get, sql: str) -> list[dict]:
    conn = get()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()
    finally:
        conn.close()


def defaults(rows: dict = {}) -> dict[str, dict]:
    """{role: access.defaults of someone in it}: what the editor shows while access was never set. `rows` = their row per section."""
    return {k: access.defaults({"direct": None, "cp": None, **rows, "forms": _forms(k)}) for k in ROLES if k != "admin"}


def _forms(role: str, given: dict | None = None) -> dict:
    """What access reads of someone's Forms row."""
    return {"is_admin": role == "admin", "is_manager": role == "manager", "is_top_manager": role == "top_manager", "access": given}


def listing() -> list[dict]:
    """Everyone, inactive people too, by name. no_row = the sections they have no active account in, levels = what they have now per
    setting. The Direct and CP rows are the ones people.direct_user and people.cp_user sign them in with."""
    roles = {"direct": _rows(db.get_conn, "SELECT DISTINCT ON (lower(email)) lower(email) AS email, role FROM users WHERE is_active ORDER BY 1, id"),
             "cp": _rows(db.get_cp_conn, """SELECT DISTINCT ON (email) email, role FROM (
                 SELECT 1 AS nth, id, lower(email) AS email, CASE WHEN is_viewer THEN 'viewer' WHEN is_manager THEN 'manager' ELSE 'rm' END AS role
                   FROM rms WHERE COALESCE(is_active, TRUE)
                 UNION ALL SELECT 2, id, lower(email), 'admin' FROM channel_partners WHERE role = 'admin' AND is_active = TRUE) staff ORDER BY email, nth, id""")}
    of = {k: {r["email"]: {"role": r["role"]} for r in found} for k, found in roles.items()}
    people = _shape(_rows(db.get_props_conn, f"SELECT {COLS} FROM users"))
    for p in people:
        rows = {k: found.get(p["email"].lower()) for k, found in of.items()}
        who = {**rows, "forms": _forms(p["role"], p["access"])}
        p |= {"no_row": [k for k, row in rows.items() if not row], "defaults": defaults(rows),
              "levels": {k: at for k in access.SETTINGS if (at := access.granted(who, k))}}
    return sorted(people, key=lambda p: ((p["name"] or p["email"]).casefold(), p["id"]))


# ── saving ───────────────────────────────────────────────────────────

def _check(field: str, v, seen=None):
    """`v` as it will be stored, or a 400. `seen` = what the editor was shown."""
    if field == "name":
        if isinstance(v, str) and _one_spaced(v):
            return _one_spaced(v)
        raise Refused(400, "Name is required")
    if field == "phone" and (v is None or isinstance(v, str)):          # Forms' normalizePhone, which cuts a longer number off; we refuse it
        digits = re.sub("[^0-9]", "", v or "")
        digits = digits[2:] if len(digits) == 12 and digits.startswith("91") else digits[1:] if len(digits) == 11 and digits.startswith("0") else digits
        if len(digits) == 10 or not (v or "").strip():
            return digits or None
        raise Refused(400, "Phone must be 10 digits")
    if field == "role" and v in list(ROLES) or field in FLAGS and isinstance(v, bool):
        return v
    if field == "managers" and isinstance(v, list) and all(type(i) is int for i in v):
        return v
    if field == "team" and isinstance(v, list) and all(isinstance(n, str) for n in v):
        return parse_team(v)
    if field == "allowed_forms" and isinstance(v, list) and all(isinstance(k, str) for k in v):
        shown = seen if isinstance(seen, list) else []                  # a closed form comes back as it was shown; _write keeps the stored ones
        if unknown := [k for k in v if k != "*" and k not in FORMS and k not in shown]:
            raise Refused(400, f"Unknown form: {unknown[0]}")
        return ["*"] if "*" in v else [k for k in dict.fromkeys(v) if k in FORMS]
    if field == "access" and isinstance(v, dict):
        for k, at in v.items():
            if k not in access.SETTINGS or at not in ("read", "full") and (k, at) != ("forms", ""):      # '' = Hidden (access.granted)
                raise Refused(400, f"Invalid access: {k} = {at}")
            if at == "full" and access.SETTINGS[k]["max"] != "full":
                raise Refused(400, f"{access.SETTINGS[k]['label']} can only be given Read")
        return v
    raise Refused(400, f"Invalid {field}")


def _plain(field: str, v):
    """A value as far as the page can tell values apart: a list as a set, nothing / blank / off alike, and only the forms it has a box for.
    Access stays as it is: never set (null) and nothing given ({}) are two things there."""
    if field in ("managers", "allowed_forms", "team"):
        items = {_fold(str(x)) for x in v} if isinstance(v, list) else set()
        return items & {"*", *FORMS} if field == "allowed_forms" else items
    return v if field == "access" else v or ""


def _lock(cur) -> dict[int, dict]:
    """Every row by id, locked: names, teams and managers are checked and changed on rows nobody else can touch meanwhile (~80 rows, a few
    milliseconds). Always in id order, so two saves queue and never deadlock; NO KEY, so a price check being given to someone (a foreign
    key to this table) neither waits nor deadlocks. Read after the locks are held: a person added a moment ago is there too."""
    cur.execute("SELECT id FROM users ORDER BY id FOR NO KEY UPDATE")
    cur.execute(f"SELECT {COLS} FROM users ORDER BY id")
    return {r["id"]: dict(r) for r in cur.fetchall()}


def _shown(rows: dict[int, dict], user_id: int) -> dict:
    return next(p for p in _shape(rows.values()) if p["id"] == user_id)


def _saved(user_id: int) -> dict:
    return next(p for p in listing() if p["id"] == user_id)


def save(user_id: int, changes: dict, seen: dict, by: dict) -> dict:
    """`changes` {field: new value} onto one person, if `seen` {field: what the editor was shown} still holds. `by` = the person saving."""
    for f in changes:
        if f not in FIELDS:
            raise Refused(400, f"Unknown field: {f}")
        if f not in seen:
            raise Refused(400, f"seen needs the value shown for {f}")
    new = {f: _check(f, v, seen[f]) for f, v in changes.items()}

    def write(cur):
        rows = _lock(cur)
        if user_id not in rows:
            raise Refused(404, "No such person")
        shown = _shown(rows, user_id)
        if any(_plain(f, seen[f]) != _plain(f, shown[f]) for f in new):
            raise Refused(409, CHANGED)
        if user_id == by["forms"]["id"] and any(new.get(f, shown[f]) != shown[f] for f in ("role", "is_active", "is_super")):
            raise Refused(400, "You can't change your own role, Active or Super user. Ask another super user")
        _write(cur, rows, shown, new, by)

    writes.run("props", write)
    return _saved(user_id)


def add(body: dict, by: dict) -> dict:
    """A new person, or the inactive one with that email brought back, as Forms' own "Add user" does. What isn't given starts from nothing,
    so a former admin or super user isn't one again by accident. Kept from before, because the editor wasn't shown them: the phone when
    none is given (Forms' rule), closed forms, and the teams that still hold their name."""
    given = {f: v for f, v in body.items() if f != "email" and not (f == "access" and v is None)}       # access null = never set, as in the list
    for f in given:
        if f not in FIELDS or f == "is_active":
            raise Refused(400, f"Unknown field: {f}")
    email = str(body.get("email") or "").strip().lower()
    if not re.fullmatch(rf"[^@\s]+@{re.escape(config.ALLOWED_EMAIL_DOMAIN)}", email):
        raise Refused(400, f"The email must end in @{config.ALLOWED_EMAIL_DOMAIN}")
    new = {"phone": None, "role": "rm", "is_super": False, "can_assign": False, "can_visit": False, "allowed_forms": [], "managers": [], "access": None,
           **{f: _check(f, v) for f, v in {"name": None, **given}.items()}, "is_active": True}

    def write(cur):
        rows = _lock(cur)
        same = [r for r in rows.values() if r["email"].strip().lower() == email]
        if any(r["is_active"] for r in same):
            raise Refused(409, f"{email} is already here")
        created = not same
        if created:             # an inactive person with nothing set, then filled in like one who is brought back
            cur.execute(f"INSERT INTO users (email, name, is_active) VALUES (%s, '', FALSE) RETURNING {COLS}", (email,))
            same = [dict(cur.fetchone())]
            rows[same[0]["id"]] = same[0]
        shown = _shown(rows, same[0]["id"])
        _write(cur, rows, shown, {**new, "phone": new["phone"] or shown["phone"], "managers": [*shown["managers"], *new["managers"]],
                                 **({"team": [*shown["team"], *new["team"]]} if "team" in new else {})}, by, created)
        return shown["id"]

    return _saved(writes.run("props", write))


def _write(cur, rows: dict[int, dict], shown: dict, new: dict, by: dict, created: bool = False) -> None:
    """Check `new` against the locked rows, then write what really changes: the person's row, their name in the teams, and one log row in
    Forms' own shape (logUserChange). Nothing changed = nothing written."""
    me = shown["id"]
    row, after = rows[me], dict(rows[me])
    for f in ("name", "phone", "allowed_forms", *FLAGS):
        if f in new and _plain(f, new[f]) != _plain(f, shown[f]):
            after[f] = new[f]
    if after["allowed_forms"] is not row["allowed_forms"] and after["allowed_forms"] != ["*"]:
        after["allowed_forms"] = [*after["allowed_forms"], *(k for k in row["allowed_forms"] or [] if k != "*" and k not in FORMS)]
    if "role" in new and role(after) != new["role"]:
        after |= {flag: k == new["role"] for k, flag in ROLES.items() if flag and bool(row[flag]) != (k == new["role"])}
        if role(after) != new["role"]:
            raise Refused(400, "A super user is always an admin. Turn Super user off too")
    if "access" in new:
        if new["access"] is not None and role(after) == "admin":
            raise Refused(400, "An admin has everything: there is no access to set")
        after["supplycrm_access"] = new["access"]

    old, name = shown["name"], (after["name"] or "").strip()
    others = [r for r in rows.values() if r["id"] != me and r["is_active"]]
    if name != old or after["is_active"] and not row["is_active"]:
        if taken := next((r for r in others if _one_spaced(r["name"]).lower() == _one_spaced(name).lower()), None):
            raise Refused(409, f"{taken['email']} already has the name {name}. Flats and teams go by name, so it can't be used twice")

    # Their own team, as the page picks it: people by name. A stored name that matches nobody (someone long gone) stays until it's taken off.
    stored = parse_team(row["managed_team"])
    if "team" in new:
        had, wanted = {_fold(n) for n in stored}, {_fold(n): n for n in new["team"]}
        known = {_fold(r["name"]): r["name"].strip() for r in rows.values() if r["id"] != me and _fold(r["name"])}
        if wanted.keys() - had and role(after) == "rm":
            raise Refused(400, "An RM has no team. Make them a manager first")
        if nobody := next((n for k, n in wanted.items() if k not in had and k not in known), None):
            raise Refused(400, f"Nobody else here is called {nobody}")
        team = [n for n in stored if _fold(n) in wanted] + [known[k] for k in wanted if k not in had]
        if team != stored:
            cur.execute("UPDATE users SET managed_team = %s WHERE id = %s", (Json(team), me))
            row["managed_team"] = after["managed_team"] = team            # what follows (a rename, their managers) goes on from this

    # Teams hold names. When an active person has the old name too (someone who left, and a namesake), the entries stay theirs.
    shared = any(_fold(r["name"]) == _fold(old) for r in others)
    held = {i for i, r in rows.items() if _fold(old) in map(_fold, parse_team(r["managed_team"]))}
    want = set(new["managers"]) | held & {me} if "managers" in new else held          # their own name in their own team isn't a manager
    for i in want - held:           # one they already have may stay, whoever that is now
        if i == me:
            raise Refused(400, "Nobody can be their own manager")
        if i not in rows or not can_lead(rows[i]):
            raise Refused(400, f"{i in rows and rows[i]['name'] or i} isn't an active manager")
    if want != held and not name:
        raise Refused(400, "Give them a name first: teams go by name")
    if want != held and shared and name == old:
        raise Refused(409, f"Someone else active is called {name} too, and teams go by name. Change this name first")
    theirs = {_fold(name)} if shared else {_fold(old), _fold(name)}
    for i in held | want if name != old else held ^ want:
        team = parse_team(rows[i]["managed_team"])
        at = next((n for n, x in enumerate(team) if _fold(x) in theirs), len(team))      # a new name takes the old one's place
        rest = [x for x in team if _fold(x) not in theirs]
        cur.execute("UPDATE users SET managed_team = %s WHERE id = %s", (Json([*rest[:at], name, *rest[at:]] if i in want else rest), i))

    changed = writes.changes_shape(row, after)
    if changed:
        cur.execute(f"UPDATE users SET {', '.join(f'{c} = %s' for c in changed)} WHERE id = %s",
                    [*(Json(c["new"]) if isinstance(c["new"], dict) else c["new"] for c in changed.values()), me])
    if created:
        changed = {c: {"old": None, "new": after[c]} for c in EDITED}
    if want != held:
        changed["managers"] = {k: [(rows[i]["name"] or "").strip() for i in sorted(ids - {me})] for k, ids in (("old", held), ("new", want))}
    if parse_team(after["managed_team"]) != stored:
        changed["managed_team"] = {"old": stored, "new": parse_team(after["managed_team"])}
    if changed:
        writes.props_log(None, "user_created" if created else "user_updated", "user_mgmt", *tracker.actor(by),
                         {"target_email": row["email"], "target_id": me, "changes": changed})(cur)
