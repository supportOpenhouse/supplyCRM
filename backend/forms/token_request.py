"""Form 3, Token Request (Forms routes/token-request.js, routes/ocr.js): the deal terms, then "Send for approval" = the mail to support@ with the
deal terms PDF and the papers.

Transaction Management makes a deal from token_submitted_at + token_request_email_sent, dates the token from the email_token_request log rows
(exactly one per mail that went out) and answers into txn_mgmt_thread_id / txn_mgmt_message_id. Nothing here writes city or source."""
from __future__ import annotations

import json
import logging
import re
from base64 import b64encode

import requests
from flask import Blueprint, Response, jsonify, request

from .. import config, db, writes
from ..api.auth import require_page
from . import auth, kycstore, mail, pdf, store, whatsapp

log = logging.getLogger(__name__)
bp = Blueprint("forms_token_request", __name__, url_prefix="/api/forms/token-request")
store.answers(bp)

CHEQUE = ("cheque_image_url", "cheque_bank_name", "cheque_account_number", "cheque_ifsc")
# saved as sent: a blank clears them
TEXT = ("token_requested_by", "registry_status", "occupancy_status", "rent_payable_initial_period", "rent_payable_grace_period", "token_remarks",
        "token_remarks_printed", "co_owner", "co_owner_number", "owner_pan_url", "owner_aadhaar_front_url", "owner_aadhaar_back_url", "owner_property_doc_url",
        "ama_pg_non_forfeitable", "ama_maint_alignment", "ama_elec_alignment", "ama_special_terms", "ama_payment_structure", "has_loan", "agreed_brokerage",
        "total_brokerage_amount", "brokerage_ama_signed", "brokerage_ama_signed_amount", "brokerage_registry", "brokerage_registry_amount", "to_be_released_now",
        "incentive_visit", "incentive_owner_meeting", "total_cp_amount", "additional_brokerage")
AMOUNTS = ("deal_token_amount", "performance_guarantee", "total_deposit", "refundable_deposit", "ama_beta_max_pct", "ama_beta_min_pct")      # 0 is a value
EMAILS = ("owner_email", "co_owner_email", "third_owner_email", "broker_email")
CO_OWNER = ("co_owner_aadhaar_front_url", "co_owner_aadhaar_back_url", "co_owner_pan_url", "co_owner_cheque_url")      # Form 5 takes them
UNIT = ("unit_no", "tower_no", "floor")
FIELDS = (*CHEQUE, *TEXT, *AMOUNTS, *EMAILS, *CO_OWNER, *UNIT, "area_sqft", "demand_price", "guaranteed_sale_price", "initial_period", "grace_period",
          "key_handover_date", "owner_will_vacate", "documents_available", "token_is_draft", "deal_model", "seller_brokerage_pct", "seller_brokerage_gst_inclusive")
SHOWN = (*FIELDS, "source", "city", "locality", "society_name", "first_name", "last_name", "owner_broker_name", "contact_no", "cp_name", "cp_phone", "lead_id",
         "configuration", "extra_area", "token_submitted_at", "token_request_email_sent", "final_submitted_at", "schedule_date", "schedule_time",
         "schedule_submitted_at", "visit_submitted_at", "bathrooms", "balconies", "balcony_details", "gas_pipeline", "parking", "furnishing", "furnishing_details",
         "total_lifts", "total_floors_tower", "total_flats_floor", "exit_facing", "exit_compass_image", "video_link", "additional_images")
MAILED = (*pdf.RECEIPT_COLS, "source", "token_remarks", "token_remarks_printed", "agreed_brokerage", "total_brokerage_amount", "brokerage_ama_signed",
          "brokerage_ama_signed_amount", "brokerage_registry", "brokerage_registry_amount", "cheque_image_url", "owner_pan_url", "owner_aadhaar_front_url",
          "owner_aadhaar_back_url", "owner_property_doc_url", *CO_OWNER, "token_submitted_at", "token_request_email_sent", "token_approval", "token_approval_by",
          "token_approval_at", "token_deal_submitted_at")
APPROVAL = ("token_approval", "token_approval_by", "token_approval_at")


def _body() -> dict:
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


def _float(v) -> float | None:
    """JavaScript's parseFloat: the number a text starts with."""
    m = re.match(r"\s*[+-]?(\d+\.?\d*|\.\d+)", str(v)) if v is not None else None
    return float(m[0]) if m else None


def _int(v) -> int | None:
    return int(n) if (n := _float(v)) else None


# ---------------------------------------------------------------- the form

@bp.get("/uids")
@require_page("forms_token_request")
def uids():
    clause, params = auth.visible_sql(auth.me())
    return jsonify(store.query("SELECT uid, city, society_name, unit_no, tower_no, owner_broker_name, contact_no FROM properties WHERE visit_submitted_at IS NOT NULL"
                               f" AND is_dead IS NOT TRUE AND is_token_refunded IS NOT TRUE AND replicated IS NOT TRUE{clause} ORDER BY created_at DESC", params))


@bp.get("/prefill/<uid>")
@require_page("forms_token_request")
def prefill(uid):
    p = store.read(uid, (*SHOWN, *APPROVAL), auth.me())
    for col in ("assigned_by", "token_requested_by"):
        found = store.query("SELECT email FROM users WHERE lower(name) = lower(%s) AND is_active LIMIT 1", (p[col],))
        p[f"{col}_email"] = found[0]["email"] if found else None
    if p["token_approval"] == "not_approved":
        said = store.query("SELECT note FROM property_notes WHERE uid = %s AND starts_with(note, 'Token not approved:') AND deleted_at IS NULL"
                           " ORDER BY created_at DESC, id DESC LIMIT 1", (uid,))
        p["token_not_approved_reason"] = said[0]["note"] if said else None
    return jsonify(kycstore.to_show(p))


@bp.post("/submit")
@require_page("forms_token_request")
def submit():
    user, d = auth.me(), kycstore.to_store(_body())
    uid, draft = d.get("uid"), d.get("is_draft") in (True, "true")

    def write(cur):
        old = store.lock(cur, uid, (*FIELDS, "token_submitted_at", "final_submitted_at"), user)
        store.save(cur, uid, {**_changes(d, old, draft, user), **({} if draft else {"token_submitted_at": writes.NOW}), "updated_at": writes.NOW})
        again = old["token_submitted_at"] is not None
        store.note_submit(cur, uid, "token_request_submitted", 3, user, old=old if again else None,
                          new=store.lock(cur, uid, FIELDS, None) if again else None, draft=draft)
    store.run(uid, write)
    return jsonify({"success": True, "uid": uid, "draft": draft})


def _changes(d: dict, old: dict, draft: bool, user: dict) -> dict:
    """Every rule of a submit, on the locked row; returns the columns to save."""
    if not draft and old["token_submitted_at"] and not old["token_is_draft"] and not d.get("for_approval") and not user["is_admin"]:
        raise store.Stop("Already submitted. Change the details, then Send for approval: it saves them and sends the mail.", 409)
    staying = d.get("occupancy_status") == "Owner Staying"
    vacate = d.get("owner_will_vacate") if staying and d.get("owner_will_vacate") in ("Yes", "No") else None
    if not draft and staying and not vacate:
        raise store.Stop("Select whether the owner will vacate the property")
    if not draft and d.get("occupancy_status") and vacate != "No" and not d.get("key_handover_date"):
        raise store.Stop("Tentative Key Handover Date is required")
    emails = {c: str(d.get(c) or "").strip() or old[c] for c in EMAILS}
    if not draft and not emails["owner_email"]:
        raise store.Stop("Owner email is required")

    model = d["deal_model"] if d.get("deal_model") in ("Brokerage", "Existing") else old["deal_model"]
    brokerage = model == "Brokerage"
    pct = gst = None
    if brokerage:       # no token, no deposits, no rent in the Initial Period: ₹0, as every other app reads such a deal
        pct = _float(d["seller_brokerage_pct"]) if "seller_brokerage_pct" in d else old["seller_brokerage_pct"]
        gst = d["seller_brokerage_gst_inclusive"] in (True, "true") if "seller_brokerage_gst_inclusive" in d else old["seller_brokerage_gst_inclusive"]
        if not draft and not (pct and 0 < pct <= 100):
            raise store.Stop("Enter the Brokerage %")
        d = {**d, "deal_token_amount": 0, "total_deposit": 0, "performance_guarantee": 0, "refundable_deposit": 0, "rent_payable_initial_period": "N/A",
             "ama_pg_non_forfeitable": None}
    documents = d.get("documents_available") or "[]"
    return {
        **{c: d.get(c) or None for c in TEXT},
        **{c: _float(d.get(c)) for c in AMOUNTS},
        **emails,
        **{c: d.get(c) or old[c] for c in CO_OWNER},
        **{c: d[c] if str(d.get(c) if d.get(c) is not None else "").strip() else old[c] for c in UNIT},     # floor is text: 'Top', 'Ground'
        **({} if brokerage else {c: d.get(c) or None for c in CHEQUE}),         # a Brokerage deal's cheque comes on Form 5: never wiped here
        "area_sqft": _float(d.get("area_sqft")) or old["area_sqft"], "demand_price": _float(d.get("demand_price")) or old["demand_price"],
        "guaranteed_sale_price": _float(d.get("guaranteed_sale_price")) or None,
        "initial_period": _int(d.get("initial_period")), "grace_period": _int(d.get("grace_period")),
        # after Form 9 the column holds the real handover date, no longer this form's plan
        "key_handover_date": old["key_handover_date"] if old["final_submitted_at"] else d.get("key_handover_date") or None,
        "owner_will_vacate": (vacate or old["owner_will_vacate"]) if staying else None,
        "documents_available": documents if isinstance(documents, str) else json.dumps(documents, ensure_ascii=False),
        "token_is_draft": draft, "deal_model": model, "seller_brokerage_pct": pct, "seller_brokerage_gst_inclusive": gst,
    }


# ---------------------------------------------------------------- the "Confirm Owner Name" popup before the mail

@bp.post("/update-owner/<uid>")
@require_page("forms_token_request")
def update_owner(uid):
    user, d = auth.me(), _body()
    name = d.get("owner_broker_name")
    if not name:
        raise store.Stop("Name required")

    def write(cur):
        old = store.lock(cur, uid, ("owner_broker_name", "contact_no", "cp_name", "cp_phone"), user)
        sent = {c: d[c] for c in ("contact_no", "cp_name", "cp_phone") if d.get(c)}
        store.save(cur, uid, {"first_name": d.get("first_name") or None, "last_name": d.get("last_name") or None, "owner_broker_name": name, **sent, "updated_at": writes.NOW})
        sent.pop("cp_phone", None)      # Forms never logged it
        _note(cur, uid, "broker/cp change", user, old, {"owner_broker_name": name, **sent})
    store.run(uid, write)
    return jsonify({"success": True})


@bp.post("/update-co-owner/<uid>")
@require_page("forms_token_request")
def update_co_owner(uid):
    user, d = auth.me(), _body()
    name, phone = str(d.get("co_owner") or "").strip(), str(d.get("co_owner_number") or "").strip()
    if not name:
        raise store.Stop("Co-owner name required")

    def write(cur):
        old = store.lock(cur, uid, ("co_owner", "co_owner_number"), user)
        new = {"co_owner": name, **({"co_owner_number": phone} if phone else {})}
        store.save(cur, uid, {**new, "updated_at": writes.NOW})
        _note(cur, uid, "co-owner change", user, old, new)
    store.run(uid, write)
    return jsonify({"success": True})


def _note(cur, uid, action, user, old, new):
    changes = writes.changes_shape(old, new)
    if changes:
        store.note(cur, uid, action, "pre-email change", user, {"changes": changes})


# ---------------------------------------------------------------- the PDF's page, and the mail

@bp.get("/pdf/<uid>")
@require_page("forms_token_request")
def receipt(uid):
    return Response(pdf.receipt_html(store.read(uid, pdf.RECEIPT_COLS, auth.me())), mimetype="text/html", headers={"Cache-Control": "no-store, no-cache, must-revalidate"})


@bp.post("/send-email/<uid>")
@require_page("forms_token_request")
def send_email(uid):
    user, force = auth.me(), bool(_body().get("force"))
    store.read(uid, (), user)       # not theirs: 404 before anything about mails
    mail.ready(user["id"], uid)
    with mail.one_at_a_time(uid):
        p = store.read(uid, MAILED, user)
        if not p["token_submitted_at"]:
            raise store.Stop("Token request must be submitted first")
        zero = p["deal_token_amount"] == 0 or p["deal_model"] == "Brokerage"
        if not zero and not (p["cheque_image_url"] or "").strip():
            raise store.Stop("Upload the cancelled cheque before sending this email.")
        if p["token_request_email_sent"] and not force:
            raise store.Stop({"error": "Email Sent Already", "alreadySent": True}, 409)
        try:
            paper = pdf.render(pdf.receipt_html(p))
        except Exception:
            log.exception("deal terms PDF of %s", uid)
            raise store.Stop("The deal terms PDF could not be made. Nothing was sent.", 500)
        docs = _papers(p)
        files, attached = mail.collect_docs(uid, docs)
        sent = mail.send(user, uid=uid, to="support@openhouse.in", cc=None, subject=_subject(p), html=_html(p, user, docs, attached),
                         pdfs=[(f"Token_Request_{uid}.pdf", paper)], attachments=files)
        mail.log_sent(uid, "email_token_request", user, sent)
        try:
            _sent(uid, p, user, sent)
        except Exception:
            log.exception("token request mail of %s WAS SENT (gmail id %s, thread %s, message %s) but the flat was not marked: Transaction Management won't make "
                          "the deal until token_request_email_sent is true", uid, sent["gmail_id"], sent["thread_id"], sent["message_id"])
            raise store.Stop("The mail was sent, but saving that on the flat failed. Don't send it again: tell the admin.", 500)
    store.later(whatsapp.token_request, p, user)
    return jsonify({"success": True, "messageId": sent["gmail_id"]})


def _sent(uid: str, p: dict, user: dict, sent: dict) -> None:
    """The flag, the mail's ids (the newest mail is the live thread), and a "not approved" token back to Pending, unless it is paid."""
    reopen = p["token_approval"] == "not_approved" and not _token_paid(p)
    ids = {"txn_mgmt_thread_id": sent["thread_id"], "txn_mgmt_message_id": sent["message_id"]}

    def write(cur):
        now = store.lock(cur, uid, APPROVAL, None)
        again = reopen and all(now[c] == p[c] for c in APPROVAL)        # decided anew while the mail went out: that stands
        store.save(cur, uid, {"token_request_email_sent": True, **{k: v for k, v in ids.items() if v}, **(dict.fromkeys(APPROVAL) if again else {}), "updated_at": writes.NOW})
        if again:
            store.note(cur, uid, "token_approval_reopened", "token_approval", user,
                       {"field": "token_approval", "old": "not_approved", "new": "", "why": "Sent for approval again", "rejected_by": p["token_approval_by"],
                        "rejected_at": p["token_approval_at"]})
    store.run(uid, write)


def _token_paid(p: dict) -> bool:
    """The flat's own record first, then a payment Transaction Management knows of. Its database unset or down: the flat's record decides."""
    if p["deal_transfer_date"] or (p["deal_neft_reference"] or "").strip() or p["token_deal_submitted_at"]:
        return True
    try:
        conn = db.get_tmd_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM finance_entries f JOIN deals d ON d.id = f.deal_id JOIN units u ON u.id = d.unit_id WHERE u.property_uid = %s"
                            " AND d.status <> 'cancelled' AND f.kind = 'token_amount' AND f.booking_id IS NULL LIMIT 1", (p["uid"],))
                return cur.fetchone() is not None
        finally:
            conn.close()
    except Exception as e:
        log.error("token paid check (Transaction Management): %s", type(e).__name__)
        return False


def _subject(p: dict) -> str:
    return " ".join(f"{p['uid']} - Token Request | {p['tower_no'] or ''} {p['unit_no'] or ''} - {p['society_name'] or 'Property'} | {pdf.owner_name(p, 'Owner')}".split())


def _papers(p: dict) -> list[dict]:
    named = [("cheque", "Cancelled Cheque", "cheque_image_url"), ("pan", "PAN Card", "owner_pan_url"), ("aadhaar_front", "Aadhaar Card Front", "owner_aadhaar_front_url"),
             ("aadhaar_back", "Aadhaar Card Back", "owner_aadhaar_back_url"), ("property_doc", "Property Ownership Document", "owner_property_doc_url")]
    if (p["co_owner"] or "").strip():
        named += [("co_cheque", "Co Owner Cancelled Cheque", "co_owner_cheque_url"), ("co_pan", "Co Owner PAN Card", "co_owner_pan_url"),
                  ("co_aadhaar_front", "Co Owner Aadhaar Card Front", "co_owner_aadhaar_front_url"), ("co_aadhaar_back", "Co Owner Aadhaar Card Back", "co_owner_aadhaar_back_url")]
    return [{"key": k, "label": label, "url": p[col]} for k, label, col in named]


def _share(pct, amount) -> str:
    """2% (₹12,34,000)"""
    n = pdf.number(str(amount).replace(",", "")) if amount not in (None, "") else None
    return (f"{pct}%" if pct not in (None, "") else "") + (f" (₹{pdf.inr(n)})" if n and n > 0 else "") or "—"


def _html(p: dict, user: dict, docs: list[dict], attached: dict) -> str:
    tower, unit = p["tower_no"] or "", p["unit_no"] or ""
    flat = f"{tower}{' -' if tower and unit else ''}{unit} {p['society_name'] or 'Property'}"
    if p["deal_model"] == "Brokerage":
        pct = pdf.plain(p["seller_brokerage_pct"], 6) if p["seller_brokerage_pct"] is not None else "—"
        ask = (f"<p>This is a <strong>Brokerage model</strong> deal for <strong>{flat}</strong>: no token is payable. Brokerage: <strong>{pct}%</strong>"
               f" ({'inclusive of GST' if p['seller_brokerage_gst_inclusive'] is True else 'plus GST'}). PFA the deal terms.</p>")
    else:
        amount = f"₹ {pdf.inr(p['deal_token_amount'])}" if p["deal_token_amount"] is not None else ""
        ask = f"<p>Kindly process the token payment of <strong>{amount}</strong> for <strong>{flat}</strong>. PFA the deal terms.</p>"
    lines = ["<p>Greetings of the day!</p>", "<p>Dear Accounts Team,</p>", ask]
    if p["token_remarks"]:
        lines.append(f"<p><strong>Internal Team Remarks:</strong> {p['token_remarks']}</p>")
    if (p["source"] or "").strip().lower() != "direct" and (p["brokerage_ama_signed"] or p["brokerage_registry"]):
        rows = "".join(f'<tr><td style="padding:1px 16px 1px 0">{label}:</td><td>{_share(p[a], p[b])}</td></tr>\n' for label, a, b in (
            ("Agreed Brokerage", "agreed_brokerage", "total_brokerage_amount"), ("Brokerage (AMA signed)", "brokerage_ama_signed", "brokerage_ama_signed_amount"),
            ("Brokerage (Registry)", "brokerage_registry", "brokerage_registry_amount")))
        lines.append('<p style="margin-top:16px"><strong>Brokerage:</strong></p>\n'
                     f'<table style="font-size:13px;border-collapse:collapse;margin:2px 0 8px">\n{rows}</table>')
    if (p["token_remarks_printed"] or "").strip():
        printed = p["token_remarks_printed"].strip().replace("<", "&lt;").replace("\n", "<br>")
        lines.append(f'<p style="font-style:italic;margin-top:16px"><strong>Remarks:</strong><br>{printed}</p>')
    lines.append("<p>Rahool Sureka, please approve the same.</p>")
    papers = "\n".join(mail.doc_line(d, attached) for d in docs)
    lines.append((f'<div style="margin-top:16px">{papers}</div>' if papers.strip() else "") + "<br>")
    sender = re.sub(r"\b\w", lambda m: m[0].upper(), user["email"].split("@")[0].replace(".", " "))
    lines.append(f"<p>Regards,<br><strong>{sender}</strong></p>")
    body = "\n".join(lines)
    return f'<html><body style="font-family:Arial,sans-serif;font-size:14px;color:#333;line-height:1.8">\n{body}\n</body></html>'


# ---------------------------------------------------------------- a cheque's photo -> bank details

@bp.post("/cheque-ocr")
@require_page("forms_token_request")
def cheque_ocr():
    return jsonify(read_cheque(_body()))


def read_cheque(body: dict) -> dict:
    """{imageUrl} or {imageBase64} -> {extracted, raw, bank_name, account_number, ifsc_code}, read by Google Vision (Form 5 offers it too). A file of the
    private bucket needs {uid} as well: only that flat's own files, and only for someone who sees the flat."""
    if not config.GOOGLE_VISION_API_KEY:
        raise store.Stop("Google Vision API key not configured", 500)
    url, content = body.get("imageUrl"), body.get("imageBase64")
    if not url and not content:
        raise store.Stop("Image required")
    name = kycstore.name_of(url)
    if name:
        uid = str(body.get("uid") or "")
        store.read(uid, (), auth.me())
        if name.split("/")[1:2] != kycstore.object_name(uid, "", "", None).split("/")[1:2]:        # <area>/<uid>/…, whichever app uploaded it
            raise store.Stop("UID not found", 404)
    try:
        image = {"content": b64encode(kycstore.read(name)[0]).decode()} if name else {"source": {"imageUri": url}} if url else {"content": content}
        data = requests.post("https://vision.googleapis.com/v1/images:annotate", headers={"X-Goog-Api-Key": config.GOOGLE_VISION_API_KEY}, timeout=60,
                             json={"requests": [{"image": image, "features": [{"type": "TEXT_DETECTION", "maxResults": 1}]}]}).json()
    except Exception as e:
        log.error("cheque reading: %s", type(e).__name__)
        raise store.Stop("OCR failed: the photo could not be read. Please type the details.", 500)
    if data.get("error"):
        raise store.Stop(data["error"].get("message") or "OCR failed", 500)
    text = (((data.get("responses") or [{}])[0]).get("fullTextAnnotation") or {}).get("text") or ""
    if not text:
        return {"extracted": False, "raw": "", "bank_name": "", "account_number": "", "ifsc_code": ""}
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    ifsc = re.search(r"[A-Z]{4}0[A-Z0-9]{6}", text.upper())
    return {"extracted": True, "raw": text, "bank_name": next((ln for ln in lines if re.search("bank|BANK|Bank", ln)), lines[0] if lines else ""),
            "account_number": max(re.findall(r"\b[0-9]{9,18}\b", text), key=len, default=""), "ifsc_code": ifsc[0] if ifsc else ""}
