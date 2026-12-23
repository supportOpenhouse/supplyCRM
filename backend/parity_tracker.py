"""Read-only parity check before the Tracker swap: for every live Forms flat, does Supply CRM's status / POC / follow-up-pending
equal the Tracker's own rules (spec 5d getStatus, 1e pending)? Prints counts and up to 20 uids, nothing personal.
Run: python -m backend.parity_tracker"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from .db import get_props_conn
from .services import units

IST = timezone(timedelta(hours=5, minutes=30))
SAMPLE = 20

# helpers.js STAGE_RANK / TERMINAL_STATUSES, verbatim (no "Price High": it ranks 0 in the Tracker)
STAGE_RANK = {"—": 0, "Visit Scheduled": 1, "Visit Completed": 2, "Followup": 3, "Future Prospect": 3, "Negotiation": 4, "Token Requested": 5,
              "Token Transferred": 6, "AMA Req": 7, "AMA Signed": 9, "Key Handover": 10, "Listed": 11}
TERMINAL = {"Dead - Legal", "Dead - Sold", "Dead - Not Interested", "Cancelled Post Token", "Duplicacy", "OH Rejected", "Seller Rejected"}
STAGES = (("is_token_refunded", "Cancelled Post Token"), ("listing_submitted_at", "Listed"), ("final_submitted_at", "Key Handover"),
          ("cp_bill_submitted_at", "AMA Signed"), ("pending_request_submitted_at", "AMA Signed"), ("ama_submitted_at", "AMA Req"),
          ("token_deal_submitted_at", "Token Transferred"), ("token_submitted_at", "Token Requested"), ("visit_submitted_at", "Visit Completed"),
          ("schedule_submitted_at", "Visit Scheduled"))
COLUMNS = ["uid", "assigned_by", "followup_dates", "poc_comments_at", "status_override", "status_override_at", "visit_date_history", "is_dead"] + [c for c, _ in STAGES]


def js_date(v, local) -> datetime | None:
    """`new Date(v)`: a string with its own offset keeps it, a date-only string is UTC, a naive date-time is the browser's local time.
    A naive datetime from the DB is read as that string would be. None = NaN."""
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=local)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc if len(str(v)) <= 10 else local)


def get_stage(p) -> str:
    return next((name for col, name in STAGES if p[col]), "—")


def is_visit_cancelled(p, local) -> bool:
    if not p["is_dead"]:
        return False
    if not p["status_override"] or not p["status_override_at"]:
        return True
    vh = p["visit_date_history"]
    cancelled = js_date(vh.get("cancelled_on"), local) if isinstance(vh, dict) and vh.get("cancelled_on") else None
    overridden = js_date(p["status_override_at"], local)
    if overridden is None:
        return True
    if cancelled is None:
        return False
    return overridden <= cancelled


def get_status(p, local=IST) -> str:
    """helpers.js getStatus. `local` = the zone the browser reads the naive status_override_at in."""
    if is_visit_cancelled(p, local):
        return "Visit Cancelled"
    auto, manual = get_stage(p), p["status_override"] or ""
    if auto == "Cancelled Post Token" or manual == "Cancelled Post Token":
        return "Cancelled Post Token"
    if not manual:
        return auto
    if manual in TERMINAL:
        return manual
    return manual if STAGE_RANK.get(manual, 0) >= STAGE_RANK.get(auto, 0) else auto


def pending(history, commented, today: date) -> bool:
    """Spec 1e: latest follow-up date <= today (IST) and no POC comment on or after that day."""
    last = history[-1].get("date") if isinstance(history, list) and history else None
    try:
        follow = date.fromisoformat(str(last)[:10]) if last else None
    except ValueError:
        return False
    if not follow or follow > today:
        return False
    if commented is None:
        return True
    return js_date(commented, timezone.utc).astimezone(IST).date() < follow


def compare(rows: list[dict], ours: dict[str, dict], today: date) -> dict:
    out = {"rows": 0, "skipped": 0, "status": [], "status_if_utc": 0, "pending": [], "poc": []}
    for p in rows:
        o = ours.get(p["uid"])
        if o is None:
            out["skipped"] += 1         # a test record: the merged list drops those
            continue
        out["rows"] += 1
        theirs = get_status(p)
        if (o["status"] or "—") != theirs:
            out["status"].append((p["uid"], o["status"] or "—", theirs))
        out["status_if_utc"] += (o["status"] or "—") != get_status(p, timezone.utc)
        mine, want = bool(o["follow_up"] and o["follow_up"] <= today), pending(p["followup_dates"], p["poc_comments_at"], today)
        if mine != want:
            out["pending"].append((p["uid"], mine, want))
        if (o["owner"] or "") != (p["assigned_by"] or ""):
            out["poc"].append((p["uid"], o["owner"], p["assigned_by"]))
    return out


def main() -> None:
    conn = get_props_conn()             # read-only session
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {', '.join(COLUMNS)} FROM properties WHERE replicated IS NOT TRUE")
            rows = cur.fetchall()
    finally:
        conn.close()
    ours = {r["ref"]: r for r in units.fetch()["records"] if r["kind"] == "F" and not r["legacy"]}
    r = compare(rows, ours, datetime.now(IST).date())
    print(f"rows compared {r['rows']} (test records skipped {r['skipped']})")
    print(f"status mismatches {len(r['status'])} (if status_override_at were read as UTC: {r['status_if_utc']})")
    print(f"pending mismatches {len(r['pending'])}")
    print(f"POC mismatches {len(r['poc'])}")
    for label, diffs in (("status (ours, theirs)", r["status"]), ("pending (ours, theirs)", r["pending"]), ("POC (uid only)", [(u,) for u, *_ in r["poc"]])):
        for d in diffs[:SAMPLE]:
            print(f"  {label}: {d}")


if __name__ == "__main__":
    main()
