"""properties.visit_date_history, the visit's date trail ({scheduled_date, reschedules: [{old_date, new_date, on}], cancelled_on}; the live date
stays in schedule_date), and the two locks on cancelling (Forms utils/visit-history.js, ama-lock.js, no-uncancel.js)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

# Signed for Transaction Management (the document or its date) or for supply (Form 6 or any later stage): a cancel from here would then
# close a live deal over there.
AMA_COLS = ("signed_ama_url", "ama_date", "pending_request_submitted_at", "cp_bill_submitted_at", "listing_submitted_at", "final_submitted_at")
AMA_LOCK_MSG = ("The AMA is signed — this property can no longer be cancelled from the supply forms. "
                "Record a post-AMA cancellation in the Transaction Management Dashboard instead.")
UNCANCEL_LOCK_MSG = ("A cancelled property cannot be un-cancelled. To bring it back, ask an admin to "
                     "replicate it into a new OH ID (Admin → Replicate).")


def ama_signed(row: dict) -> bool:
    """`row` needs AMA_COLS."""
    return bool((row["signed_ama_url"] or "").strip() or any(row[c] for c in AMA_COLS[1:]))


def today() -> str:
    return datetime.now(IST).date().isoformat()


def date_str(v) -> str | None:
    if not v:
        return None
    return v.strftime("%Y-%m-%d") if isinstance(v, date) else str(v).split("T")[0]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def initial(schedule_date) -> dict:
    return {"scheduled_date": date_str(schedule_date), "reschedules": []}


def rescheduled(history, old_date, new_date) -> dict:
    h = dict(history) if isinstance(history, dict) else {}
    h["scheduled_date"] = h.get("scheduled_date") or date_str(old_date)
    before = h.get("reschedules")
    h["reschedules"] = [*(before if isinstance(before, list) else []), {"old_date": date_str(old_date), "new_date": date_str(new_date), "on": _now()}]
    return h


def cancelled(history, schedule_date) -> dict:
    h = dict(history) if isinstance(history, dict) else {}
    if not h.get("scheduled_date") and schedule_date:
        h["scheduled_date"] = date_str(schedule_date)
    h["cancelled_on"] = _now()
    return h
