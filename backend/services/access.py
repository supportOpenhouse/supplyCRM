"""What a person may open and change (level) and which flats they see (sees). Reads people.who's dict; the only query is the CP team.

A page's level is None (hidden), "read" or "full" (may also save, through that page's own rules). Admins have everything. Everyone
else has what their Forms row's supplycrm_access gives them per SETTING, set by an admin; never set = defaults(). Direct's and CP's
pages also need the person's own row in that section, because the copied code there runs as that row.

A flat is seen when ANY of the person's sections finds one of its records (an admin sees everything):
  Direct  their Direct id is in the lead's assigned_rm_ids, or they are a Direct manager of the lead's city
          ('Noida' also covers Greater Noida, not the reverse): Direct's own _scope_clause.
  CP      CP admin: every flat with a submission. Viewer: submissions in their city. RM / manager: the submission's RM
          (listing RM, else the partner's RM) is them or anyone below them in rms.manager_ids: CP's _scoped_city_filter.
  Forms   the record's assigned_by EQUALS their Forms name or a name in their managed_team (trimmed, case as stored),
          or its field_exec does (the Tracker counted only the team's visits; a field exec's own are theirs to move here since
          My Properties went into the Supply Tracker, user, Dec 28).
          Only a manager (or an admin) has a team: forms_team.
          Someone in the Tracker without a Forms row is matched on their name.
"""
from __future__ import annotations

from .. import config
from ..db import get_cp_conn
from . import people

# Direct's screens and the Direct roles that open each, as in Direct. None = any Direct row.
DIRECT: dict[str, set[str] | None] = {
    **{f"direct_{p}": None for p in ("home", "leads", "qualified", "follow_ups", "visits", "pipeline", "rejected", "my_report")},
    "direct_call_log": {"rm", "manager", "admin"},
    "direct_report": {"manager", "admin"},
    **{f"direct_{p}": {"admin"} for p in ("track_tasks", "users", "ai_calls")},
}

# Supply Forms (backend/forms/): page -> its key in the person's Forms allowed_forms ("Forms they can fill" on the Users page). The setting
# "forms" opens the section, this says which forms are in it. '*' = all of them.
FORMS: dict[str, str] = {"forms_visit": "visit", "forms_token_request": "token-request",
                                "forms_co_owner": "ama-details", "forms_final": "final"}


def _setting(label: str, *pages: str, max: str = "full") -> dict:
    return {"label": label, "pages": pages, "max": max}


# What an admin sets per person, in the Users page's order. max = the most that can be given: a match decision merges
# flats for everyone (user, Dec 28). The Users page and its teams are never a setting: admins only.
SETTINGS: dict[str, dict] = {
    "tracker": _setting("Supply Tracker", "units", "visits", "price_checks", "performance"),
    "direct": _setting("Direct Inventory", *DIRECT),
    "cp": _setting("CP Inventory", "cp_submissions"),
    "forms": _setting("Supply Forms", *FORMS),
    "match_review": _setting("Match review", "match_review", max="read"),
    "approvals": _setting("Approvals", "approvals"),
    "payouts": _setting("CP payouts", "payouts"),
    "partners": _setting("Channel partners", "partners"),
    "analytics": _setting("Analytics", "analytics"),
    "logs": _setting("Logs", "logs"),
}
_SETTING_OF = {page: key for key, s in SETTINGS.items() for page in s["pages"]}
PAGES = ("home", *_SETTING_OF, "users")        # home: everyone; users: admins. Neither is a setting.

TEAM_SQL = """WITH RECURSIVE team(id) AS (SELECT id FROM rms WHERE id = %s
              UNION SELECT r.id FROM rms r JOIN team t ON t.id = ANY(r.manager_ids)) SELECT id FROM team"""


def is_manager(p: dict) -> bool:
    """A manager in Forms. A manager's role in Direct, CP or the Tracker doesn't count: the team comes from Forms' managed_team."""
    f = p["forms"]
    return bool(f and (f["is_manager"] or f["is_top_manager"]))


def defaults(p: dict) -> dict[str, str]:
    """What someone has whose access was never set: Full on each dashboard they are an RM of, by that app's own role (user, Dec 28;
    Forms' for the Supply Tracker). Else Read on the Supply Tracker and CP Inventory, and no Direct Inventory."""
    rm_of = {"tracker": p["forms"] and not is_manager(p), **{k: p[k] and p[k]["role"] == "rm" for k in ("direct", "cp")}}
    return {"tracker": "read", "cp": "read", **{k: "full" for k, rm in rm_of.items() if rm}}


def granted(p: dict, setting: str) -> str | None:
    """None, "read" or "full" on a setting, before the row a section needs (level). Supply Forms came after people's access was first
    saved: never set there = Full, and Hidden is stored as ''."""
    if people.is_admin(p):
        return "full"
    f = p["forms"]
    given = defaults(p) if f is None or f["access"] is None else f["access"]
    return {"read": "read", "full": SETTINGS[setting]["max"]}.get(given.get(setting, "full" if setting == "forms" else None))      # anything else stored = hidden


def level(p: dict, page: str) -> str | None:
    """None = may not open the page, "read" = may open it, "full" = may also save on it."""
    admin = people.is_admin(p)
    if page == "home":
        return "read"
    if page == "users":         # admins look; saving is for Forms' super users, Forms' own rule, and config.USER_EDITORS
        if p["forms"] and p["email"].lower() in config.USER_EDITORS:
            return "full"
        return ("full" if p["forms"]["is_super"] or p["email"] in config.SUPER_ADMINS else "read") if admin else None
    if page in FORMS:           # until the forms open here, admins look at them and nobody else sees them
        if admin:
            return "full" if config.FORMS_OPEN else "read"
        given = p["forms"]["allowed_forms"] if p["forms"] else None
        if not config.FORMS_OPEN or given is None or not ("*" in given or FORMS[page] in given):
            return None
        return granted(p, "forms")
    setting = _SETTING_OF[page]
    if setting in ("direct", "cp"):
        row = p[setting]
        if admin:               # with no row there they only look: a save needs a row to be saved under
            return "full" if row else "read"
        if not row or DIRECT.get(page) and row["role"] not in DIRECT[page]:
            return None
    return granted(p, setting)


def approves_tokens(p: dict) -> bool:
    """May decide on token requests (config.TOKEN_APPROVERS). They also need Approvals = Full, which every admin has."""
    return p["email"] in config.TOKEN_APPROVERS


def can(p: dict, page: str) -> bool:
    return level(p, page) is not None


def levels(p: dict) -> dict[str, str]:
    """{page: level} for every page they may open."""
    return {k: at for k in PAGES if (at := level(p, k))}


def pages(p: dict) -> list[str]:
    return sorted(levels(p))


def cp_team(p: dict) -> set[int]:
    """rms ids whose submissions a CP RM or manager sees: themselves, and for a manager everyone below them (recursive)."""
    cp = p["cp"]
    if not cp or cp["kind"] != "rm" or cp["role"] not in ("rm", "manager"):
        return set()
    if cp["role"] == "rm":
        return {cp["id"]}
    conn = get_cp_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(TEAM_SQL, (cp["id"],))
            return {r["id"] for r in cur.fetchall()}
    finally:
        conn.close()


def forms_team(p: dict) -> set[str]:
    """The names in a Forms manager's or an admin's managed_team. Nobody else has a team: the list stays stored when a manager
    is made an RM, and must stop counting at once."""
    if not (is_manager(p) or people.is_admin(p)):
        return set()
    return {n.strip() for n in p["forms"]["managed_team"] or [] if n and n.strip()}


def forms_names(p: dict) -> set[str]:
    f = p["forms"]
    own = f["name"] if f else p["name"] if p["tracker"] else None
    return forms_team(p) | ({own.strip()} if own and own.strip() else set())


def _expand(cities: list[str]) -> set[str]:
    """Direct's _expand_cities: 'Noida' also covers 'Greater Noida' (one way only; Greater Noida does not cover Noida)."""
    out = {c.strip() for c in cities}
    return out | {"Greater Noida"} if "Noida" in out else out


def sees(p: dict, flat: dict, cp_team: set[int] | None = None) -> bool:
    """cp_team: pass access.cp_team(p) when checking many flats (it is one query); read here when left out."""
    if people.is_admin(p):
        return True
    return _seer(p, cp_team)(flat)


def _seer(p: dict, team: set[int] | None):
    d, cp = p["direct"], p["cp"]
    if team is None:
        team = cp_team(p)
    names = forms_names(p)
    manager_of = _expand(d["cities"] or []) if d and d["role"] == "manager" else set()
    viewer_city = (cp["city"] or "").strip().lower() if cp and cp["role"] == "viewer" else None

    def rec(r) -> bool:
        if r["kind"] == "D":
            return bool(d) and (d["id"] in (r["assigned_rm_ids"] or []) or (r["city"] or "").strip() in manager_of)
        if r["kind"] == "C":
            return bool(cp) and (cp["kind"] == "admin" or r["rm_id"] in team
                                 or bool(viewer_city) and (r["city"] or "").strip().lower() == viewer_city)
        return (r["owner"] or "").strip() in names or (r["field_exec"] or "").strip() in names

    return lambda flat: any(rec(r) for r in flat["records"])


def visible(p: dict, flats: list[dict]) -> list[dict]:
    """The flats `p` sees; the same list object for an admin. None without the Supply Tracker setting: Home would show them too."""
    if people.is_admin(p):
        return flats
    if not granted(p, "tracker"):
        return []
    see = _seer(p, None)
    return [u for u in flats if see(u)]
