"""Form 5, Co-owner & Loan Details (Forms routes/ama-details.js), whichever applies: the co-owner's papers, the loan (both entered in Form 3),
the cancelled cheque of a Brokerage-model deal. It was the AMA request once, hence the address. ama_submitted_at ("AMA Req" in every app) is
Transaction Management's to set: nothing here may touch it, nor the loan's papers and the mutation, which are uploaded there."""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from .. import writes
from ..api.auth import require_page
from . import auth, kycstore, store, token_request

bp = Blueprint("forms_co_owner", __name__, url_prefix="/api/forms/ama-details")
store.answers(bp)

CO_DOCS = ("co_owner_aadhaar_front_url", "co_owner_aadhaar_back_url", "co_owner_pan_url", "co_owner_cheque_url")
LOAN = ("loan_applicant_name", "loan_co_applicant_name", "bank_name_loan", "loan_account_number", "outstanding_loan", "loan_pay_willingness")
CHEQUE = ("cheque_bank_name", "cheque_account_number", "cheque_ifsc")
# The payee columns Transaction Management's rent and bank statements read. Its Deal Terms copied the then empty cheque into them, so an empty
# one is filled from here; one already set (Accounts may have corrected it) stays.
PAYEE = {"deal_bank_name": "cheque_bank_name", "deal_bank_account_number": "cheque_account_number", "deal_ifsc_code": "cheque_ifsc"}
COLS = (*CO_DOCS, *LOAN, *CHEQUE, "cheque_image_url", "co_owner", "has_loan", "deal_model", "token_deal_submitted_at")
SHOWN = (*COLS, "city", "society_name", "tower_no", "unit_no", "source", "cp_name", "cp_phone", "owner_broker_name", "contact_no", "co_owner_number", "core_home_id")
LIST = f"""SELECT uid, city, society_name, unit_no, tower_no, owner_broker_name, token_deal_submitted_at,
    ((COALESCE(TRIM(co_owner), '') <> '' OR has_loan = 'Yes' OR deal_model = 'Brokerage')
     AND (COALESCE(TRIM(co_owner), '') = '' OR num_nonnulls({", ".join(CO_DOCS)}) = {len(CO_DOCS)})
     AND (has_loan IS DISTINCT FROM 'Yes' OR loan_account_number IS NOT NULL)
     AND (deal_model IS DISTINCT FROM 'Brokerage' OR COALESCE(TRIM(cheque_account_number), '') <> '')) AS filled
  FROM properties WHERE token_deal_submitted_at IS NOT NULL AND is_dead IS NOT TRUE AND is_token_refunded IS NOT TRUE AND replicated IS NOT TRUE"""


def _text(v) -> str:
    return str(v if v is not None else "").strip()


def _open(p: dict) -> dict:
    if not p["token_deal_submitted_at"]:
        raise store.Stop("Deal Terms has not been sent from the CRM yet")
    return p


@bp.get("/uids")
@require_page("forms_co_owner")
def uids():
    clause, params = auth.visible_sql(auth.me())
    return jsonify(store.query(f"{LIST}{clause} ORDER BY updated_at DESC", params))


@bp.get("/prefill/<uid>")
@require_page("forms_co_owner")
def prefill(uid):
    return jsonify(kycstore.to_show(_open(store.read(uid, SHOWN, auth.me()))))


@bp.post("/submit")
@require_page("forms_co_owner")
def submit():
    user, d = auth.me(), kycstore.to_store(request.get_json(silent=True) or {})
    uid = _text(d.get("uid"))

    def write(cur):
        old = _open(store.lock(cur, uid, (*COLS, *PAYEE), user))
        co_owner, loan, brokerage = bool(_text(old["co_owner"])), old["has_loan"] == "Yes", old["deal_model"] == "Brokerage"
        if not (co_owner or loan or brokerage):
            raise store.Stop("This property has no co-owner and no loan, so there is nothing to save")
        cheque = {c: _text(d.get(c)) for c in CHEQUE} if brokerage else {}
        if any(cheque.values()) and not all(cheque.values()):
            raise store.Stop("Enter the bank A/C number, bank name and IFSC from the cancelled cheque")
        # The page requires the loan's account number: without one it was opened before the loan was entered in Form 3 and says nothing about it.
        loan = loan and d.get("loan_account_number")
        if not (co_owner or loan or any(cheque.values())):
            raise store.Stop("The loan was added after this page was opened. Load the property again", 409)
        new = {}
        if co_owner:                                    # a blank never removes a paper already on file (as Form 3)
            new.update({c: d[c] for c in CO_DOCS if d.get(c)})
        if loan:
            new.update({c: d.get(c) or None for c in LOAN})
            new["outstanding_loan"] = _amount(d.get("outstanding_loan"))
        if any(cheque.values()):
            new.update(cheque)
            if d.get("cheque_image_url"):
                new["cheque_image_url"] = d["cheque_image_url"]
            new.update({payee: cheque[c] for payee, c in PAYEE.items() if old[payee] is None})
        before = any(old[c] not in (None, "") for c in (*CO_DOCS, *LOAN, *(CHEQUE if brokerage else ())))
        store.save(cur, uid, {**new, "updated_at": writes.NOW})
        store.note_submit(cur, uid, "co_owner_loan_submitted", 5, user, old=old if before else None, new={**old, **new})
    store.run(uid, write)
    return jsonify({"success": True, "uid": uid})


def _amount(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        raise store.Stop("Outstanding Loan must be a number")


@bp.post("/cheque-ocr")
@require_page("forms_co_owner")
def cheque_ocr():
    d = request.get_json(silent=True) or {}
    return jsonify(token_request.read_cheque({"uid": _text(d.get("uid")), "imageUrl": d.get("imageUrl")}))
