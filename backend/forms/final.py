"""Form 9, Key Handover Acknowledgement (Forms routes/final.js): the actual handover date, the "Total Deposit" receipt and the mail to the owner."""
from __future__ import annotations

import logging
from datetime import date
from html import escape

from flask import Blueprint, Response, jsonify, request

from .. import writes
from ..api.auth import require_page
from . import auth, mail, pdf, store, whatsapp

bp = Blueprint("forms_final", __name__, url_prefix="/api/forms/final")
store.answers(bp)
log = logging.getLogger(__name__)

DATES = ("occupancy_status", "owner_will_vacate", "ama_date", "key_handover_date", "remaining_amount", "pending_request_submitted_at", "final_submitted_at")
MAIL = ("society_name", "locality", "city", "tower_no", "unit_no", "owner_broker_name", "co_owner", "owner_email", "co_owner_email", "third_owner_email",
        "broker_email", "key_handover_date", "final_submitted_at", "final_email_sent")
WHATSAPP = ("contact_no", "co_owner_number", "cp_phone")
# Forms printed the seller's account number and NEFT reference too. Bank values are for Form 3 and Form 5 only (user, Dec 28): never read here, shown as "—".
RECEIPT = ("first_name", "last_name", "owner_broker_name", "contact_no", "unit_no", "tower_no", "society_name", "deal_token_amount", "remaining_amount",
           "deal_transfer_date", "final_submitted_at")


@bp.get("/uids")
@require_page("forms_final")
def uids():
    clause, params = auth.visible_sql(auth.me())
    return jsonify(store.query("SELECT uid, city, society_name, unit_no, tower_no, owner_broker_name, pending_request_submitted_at, final_submitted_at"
                               " FROM properties WHERE pending_request_submitted_at IS NOT NULL AND is_dead IS NOT TRUE AND is_token_refunded IS NOT TRUE"
                               f" AND replicated IS NOT TRUE{clause} ORDER BY updated_at DESC", params))


def _open(p: dict) -> dict:
    if not p["pending_request_submitted_at"]:
        raise store.Stop("The Pending Amount Request has not been sent from the CRM yet")
    return p


@bp.get("/prefill/<uid>")
@require_page("forms_final")
def prefill(uid):
    p = _open(store.read(uid, (*DATES, *MAIL), auth.me()))
    for col in ("assigned_by", "token_requested_by"):
        found = store.query("SELECT email FROM users WHERE lower(name) = lower(%s) AND is_active LIMIT 1", (p[col],))
        p[f"{col}_email"] = found[0]["email"] if found else None
    return jsonify(p)


@bp.post("/submit")
@require_page("forms_final")
def submit():
    user, d = auth.me(), request.get_json(silent=True) or {}
    uid = str(d.get("uid") or "").strip()

    def write(cur):
        old = _open(store.lock(cur, uid, DATES, user))
        if old["occupancy_status"] == "Owner Staying" and old["owner_will_vacate"] == "No":     # nothing is handed over: the date is the AMA's
            if not old["ama_date"]:
                raise store.Stop("Date of AMA missing — submit Form 6 first")
            day = old["ama_date"]
        else:
            if not d.get("key_handover_date"):
                raise store.Stop("Actual Key Handover Date required")
            try:
                day = date.fromisoformat(str(d["key_handover_date"])[:10])
            except ValueError:
                raise store.Stop("Actual Key Handover Date required")
        new = {"remaining_amount": _amount(d.get("remaining_amount")), "key_handover_date": day}
        store.save(cur, uid, {**new, "final_submitted_at": writes.NOW, "updated_at": writes.NOW})
        store.note_submit(cur, uid, "key_handover_submitted", 9, user, old=old if old["final_submitted_at"] else None, new={**old, **new})
    store.run(uid, write)
    return jsonify({"success": True, "uid": uid})


def _amount(v) -> float | None:
    try:
        return float(v or 0) or None
    except (TypeError, ValueError):
        return None


@bp.get("/pdf/<uid>")
@require_page("forms_final")
def receipt(uid):
    p = store.read(uid, RECEIPT, auth.me())
    if not p["final_submitted_at"]:
        raise store.Stop("Submit form first")
    return Response(pdf.invoice_html(p), mimetype="text/html", headers={"Cache-Control": "no-store"})      # a page with its own Print / Save as PDF button


def _letter(p: dict, sender: str) -> tuple[str, str]:
    """(subject, html). The subject is the one every mail of this flat carries: Gmail keeps them in one thread by it."""
    seller = p["owner_broker_name"] or "Seller"
    subject = f"{p['uid']} - Openhouse Offer | {p['tower_no'] or ''} {p['unit_no'] or ''} - {p['society_name'] or 'Property'} | {seller}"
    addr = escape(", ".join(p[c] for c in ("tower_no", "unit_no", "society_name", "locality", "city") if p[c]))
    day = p["key_handover_date"].strftime("%d %b %Y") if p["key_handover_date"] else "—"
    return " ".join(subject.split()), f"""<html><body style="font-family:Arial,sans-serif;font-size:14px;color:#333;line-height:1.8">
<p>Dear <strong>{escape(seller)}</strong>,</p>
<p>This email serves as official confirmation that we collected the keys to your property <strong>{addr}</strong> on <strong>{day}</strong>. Consequently, the timeline of the agreement will commence from <strong>{day}</strong>. Please consider this message as formal notification regarding the start of our timeline.</p>

<p>Regards,<br><strong>{escape(sender)}</strong></p>
</body></html>"""


@bp.post("/send-email/<uid>")
@require_page("forms_final")
def send_email(uid):
    user, force = auth.me(), bool((request.get_json(silent=True) or {}).get("force"))
    store.read(uid, (), user)       # not theirs: 404 before anything about mails
    mail.ready(user["id"], uid)
    with mail.one_at_a_time(uid):
        p = store.read(uid, (*MAIL, *WHATSAPP, "email_thread_id", "email_message_id"), user)
        if not p["final_submitted_at"]:
            raise store.Stop("Form must be submitted first")
        if p["final_email_sent"] and not force:
            raise store.Stop({"error": "Email Sent Already", "alreadySent": True}, 409)
        if not p["owner_email"]:
            raise store.Stop("Owner email not found. Set it in Deal Terms form.")
        sender = user["name"] or user["email"].split("@")[0]
        to = ", ".join(p[c] for c in ("owner_email", "co_owner_email", "third_owner_email") if p[c])
        cc = mail.city_cc(", ".join(a for a in ("supply@openhouse.in", "bookings@openhouse.in", "accounts@openhouse.in", p["broker_email"]) if a), p["city"])
        cc = mail.staff_cc(to, mail.managers_cc(to, cc, user["email"]), p)
        subject, html = _letter(p, sender)
        sent = mail.send(user, uid=uid, to=to, cc=cc, subject=subject, html=html, thread_id=p["email_thread_id"], references=p["email_message_id"])
        mail.log_sent(uid, "email_key_handover", user, sent)
        try:
            store.run(uid, lambda cur: _mark(cur, uid, sent))
        except Exception:
            log.exception("key handover mail of %s WAS SENT (gmail id %s) but the flat was not marked", uid, sent["gmail_id"])
            raise store.Stop("The mail was sent, but saving that on the flat failed. Don't send it again: tell the admin.", 500)
    store.later(whatsapp.key_handover, p, sender, user)
    return jsonify({"success": True, "messageId": sent["gmail_id"]})


def _mark(cur, uid: str, sent: dict) -> None:
    """The thread is every app's: only the first mail of a flat writes it."""
    old = store.lock(cur, uid, ("email_thread_id",), None)
    thread = {} if old["email_thread_id"] or not sent["thread_id"] else {"email_thread_id": sent["thread_id"], **({"email_message_id": sent["message_id"]} if sent["message_id"] else {})}
    store.save(cur, uid, {**thread, "final_email_sent": True, "updated_at": writes.NOW})
