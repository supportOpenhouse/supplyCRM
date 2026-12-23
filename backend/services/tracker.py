"""The Supply Closure Tracker's rules for the edits Supply CRM took over (docs/phase1-tracker-spec.md §0, §3, §7).

role / may   who may edit what, with the Tracker's own check order and refusal texts (api/update.js, notes.js, admin/team.js).
             Supply CRM admins (people.is_admin) are Tracker admins; no Tracker row = viewer. Rahool's scores = his email.
target       the flat's current Forms record (its uid, or LEGACY-*), after access.sees.
actor / log  the person in log rows, and the Properties activity_logs row (dashboard 'Supply CRM', source 'supply_crm').
legacy_*     the legacy_edits upsert and read, for LEGACY-* rows (NOW() = naive UTC: never change the session time zone).
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from .. import writes
from . import access, people
from .units import IST

RAHOOL = "rahool@openhouse.in"
COMMENT_FIELDS = {"status_override", "offer_price", "supply_dash_brokerage", "followup_date", "pricing_comments"}
MANAGER_FIELDS = COMMENT_FIELDS | {"assigned_by"}
ADMIN_FIELDS = {"assigned_by", "is_high_priority"}
SCORES = {"property_score", "price_score"}
CAN_POST = {"admin", "manager", "commenter"}
# the statuses a person may pick (the Tracker's MANUAL_STATUSES, public/config.js); 'Cancelled Post Token' is never one of them
MANUAL_STATUSES = ("Dead - Legal", "Dead - Not Interested", "Dead - Sold", "Duplicacy", "Followup", "Future Prospect", "Negotiation",
                   "OH Rejected", "Seller Rejected")
CPT = "Cancelled Post Token"
FIELDS = COMMENT_FIELDS | ADMIN_FIELDS | SCORES | {"notes", "team"}


def role(p: dict) -> str:
    if people.is_admin(p):
        return "admin"
    return p["tracker"]["role"] if p["tracker"] else "viewer"


def may(p: dict, field: str) -> str | None:
    """None, or the Tracker's refusal text. `notes` = adding a note, `team` = the Team page."""
    if field not in FIELDS:
        raise ValueError(f"Invalid field: {field}")
    r = role(p)
    if field == "notes":
        return None if r in CAN_POST else "Your role cannot add notes"
    if field == "team":
        return None if r == "admin" else "Access denied"
    if r == "viewer":
        return "Viewers cannot make edits"
    if field in SCORES:
        return None if p["email"].lower() == RAHOOL else "Only Rahool can edit Property Score / Price Score"
    if field == "offer_price" and r != "admin":
        return "Only admins can edit offer price"
    if r == "commenter" and field not in COMMENT_FIELDS:
        return "Commenters can only edit comments and status"
    if r == "manager" and field not in MANAGER_FIELDS:
        return "Managers can edit comments, status, and POC only"
    return None


def target(p: dict, ref: str) -> dict:
    """The current Forms record of the flat `ref` names (any of its refs), as units.merge picks it (linked['visit']).
    LookupError: no such flat, or no Forms record yet. PermissionError: the flat is outside the person's scope."""
    from ..api import units as api_units     # the per-worker cache of merged flats (api imports services: import here)
    flat = api_units._data()["by_ref"].get(ref.upper())
    if flat is None:
        raise LookupError(f"No flat {ref}")
    if not access.sees(p, flat):
        raise PermissionError(f"Not your flat: {ref}")
    if not flat["linked"]:
        raise LookupError(f"{ref} has no Forms record yet")
    r = next(r for r in flat["records"] if r["kind"] == "F" and r["ref"] == flat["linked"]["visit"])
    if not _acts_on(p, r):
        raise PermissionError(f"Not your flat: {ref}")
    return {"uid": r["ref"], "legacy": r["legacy"], "assigned_by": r["owner"], "field_exec": r["field_exec"]}


def _acts_on(p: dict, r: dict) -> bool:
    """access.sees finds a flat by ANY of its records; a Tracker edit needs THIS Forms record: admin, its POC, or a POC /
    field exec in their managed_team. Direct and CP scopes don't count."""
    if people.is_admin(p):
        return True
    team = {n.strip() for n in ((p["forms"] or {}).get("managed_team") or []) if n and n.strip()}
    return (r["owner"] or "").strip() in access.forms_names(p) or (r["field_exec"] or "").strip() in team


def actor(p: dict) -> tuple[str, str]:
    """(email, name): the Forms name when they have one (POC matching uses Forms names), else people.who's name, else the email."""
    return p["email"], (p["forms"] and (p["forms"]["name"] or "").strip()) or p["name"] or p["email"]


def stamp() -> str:
    """The Tracker's timestamp_ist: '23/12/2026, 14:05:09'."""
    return datetime.now(IST).strftime("%d/%m/%Y, %H:%M:%S")


def log(uid: str, action: str, category: str, details: dict, p: dict, source: str = "supply_crm") -> Callable:
    """activity_logs row as a callable(cur, saved=None), by person `p`; source and timestamp_ist go after the caller's keys."""
    email, name = actor(p)
    return writes.props_log(uid, action, category, email, name, {**details, "source": source, "timestamp_ist": stamp()}, dashboard="Supply CRM")


def legacy_upsert(uid: str, field: str, value) -> Callable:
    """The Tracker's legacy_edits upsert as a callable(cur, saved=None). Stored as text: value or '' (True becomes 'true')."""
    def run(cur, saved=None):
        cur.execute("""INSERT INTO legacy_edits (uid, field, value, updated_at) VALUES (%s, %s, %s, NOW())
                       ON CONFLICT (uid, field) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()""", (uid, field, value or ""))
    return run


def legacy_value(cur, uid: str, field: str, lock: bool = False) -> str | None:
    """The stored text, None when there is no row. lock=True is for a read-modify-write: it makes sure the row exists (an empty
    placeholder, rolled back with the write if that fails) and locks it, so two writers queue instead of losing an entry."""
    if lock:
        cur.execute("INSERT INTO legacy_edits (uid, field, value, updated_at) VALUES (%s, %s, '', NOW()) ON CONFLICT (uid, field) DO NOTHING", (uid, field))
    cur.execute("SELECT value FROM legacy_edits WHERE uid = %s AND field = %s" + (" FOR UPDATE" if lock else ""), (uid, field))
    row = cur.fetchone()
    return row["value"] if row else None
