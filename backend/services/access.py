"""Which pages a person may open (can) and which flats they see (sees). Reads people.who's dict; the only query is the CP team.

A flat is seen when ANY of the person's sections finds one of its records (an admin sees everything):
  Direct  their Direct id is in the lead's assigned_rm_ids, or they are a Direct manager of the lead's city
          ('Noida' also covers Greater Noida, not the reverse): Direct's own _scope_clause.
  CP      CP admin: every flat with a submission. Viewer: submissions in their city. RM / manager: the submission's RM
          (listing RM, else the partner's RM) is them or anyone below them in rms.manager_ids: CP's _scoped_city_filter.
  Forms   the record's assigned_by EQUALS their Forms name or a name in their managed_team (trimmed, case as stored),
          or its field_exec equals a name in their managed_team (as in the Tracker: the team's visits, not their own).
          Someone in the Tracker without a Forms row is matched on their name.
"""
from __future__ import annotations

from .. import config
from ..db import get_cp_conn
from . import people

EVERYONE, MANAGERS, ADMINS = "everyone", "managers", "admins"
PAGES: dict[str, set[str]] = {
    **{p: {EVERYONE} for p in ("home", "units", "visits", "price_checks")},
    "performance": {MANAGERS},
    **{p: {ADMINS} for p in ("analytics", "approvals", "payouts", "partners", "match_review", "logs", "team")},
    # Direct's screens: "direct:any" = has a Direct row, "direct:<role>" = that role there. Our admins are Direct's.
    # While config.DIRECT_ADMINS_ONLY is on, only admins get any of them (can).
    **{f"direct_{p}": {"direct:any"} for p in ("home", "leads", "qualified", "follow_ups", "visits", "pipeline", "rejected", "my_report", "profile")},
    "direct_call_log": {"direct:rm", "direct:manager"},
    "direct_report": {"direct:manager"},
    **{f"direct_{p}": {ADMINS} for p in ("track_tasks", "users", "ai_calls")},
    # CP's screens: "cp:staff" = has a CP staff row (people.cp_user: rms, or an admin channel_partner). Our admins are NOT
    # CP's: CP's own rule is that only CP staff use CP.
    "cp_submissions": {"cp:staff"},
}

TEAM_SQL = """WITH RECURSIVE team(id) AS (SELECT id FROM rms WHERE id = %s
              UNION SELECT r.id FROM rms r JOIN team t ON t.id = ANY(r.manager_ids)) SELECT id FROM team"""


def is_manager(p: dict) -> bool:
    d, f, t, cp = p["direct"], p["forms"], p["tracker"], p["cp"]
    return bool(d and d["role"] == "manager" or f and (f["is_manager"] or f["is_top_manager"]) or t and t["role"] == "manager"
                or cp and cp["kind"] == "rm" and cp["role"] == "manager")


def can(p: dict, page: str) -> bool:
    who, d = PAGES[page], p["direct"]
    if config.DIRECT_ADMINS_ONLY and page.startswith("direct_"):
        return people.is_admin(p)
    if "cp:staff" in who:
        return bool(p["cp"])
    return bool(people.is_admin(p) or EVERYONE in who or MANAGERS in who and is_manager(p)
                or d and who & {"direct:any", f"direct:{d['role']}"})


def pages(p: dict) -> list[str]:
    return sorted(k for k in PAGES if can(p, k))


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
    """The names in their Forms managed_team."""
    return {n.strip() for n in ((p["forms"] or {}).get("managed_team") or []) if n and n.strip()}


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
    names, team_names = forms_names(p), forms_team(p)
    manager_of = _expand(d["cities"] or []) if d and d["role"] == "manager" else set()
    viewer_city = (cp["city"] or "").strip().lower() if cp and cp["role"] == "viewer" else None

    def rec(r) -> bool:
        if r["kind"] == "D":
            return bool(d) and (d["id"] in (r["assigned_rm_ids"] or []) or (r["city"] or "").strip() in manager_of)
        if r["kind"] == "C":
            return bool(cp) and (cp["kind"] == "admin" or r["rm_id"] in team
                                 or bool(viewer_city) and (r["city"] or "").strip().lower() == viewer_city)
        return (r["owner"] or "").strip() in names or (r["field_exec"] or "").strip() in team_names

    return lambda flat: any(rec(r) for r in flat["records"])


def visible(p: dict, flats: list[dict]) -> list[dict]:
    """The flats `p` sees; the same list object for an admin."""
    if people.is_admin(p):
        return flats
    see = _seer(p, None)
    return [u for u in flats if see(u)]
