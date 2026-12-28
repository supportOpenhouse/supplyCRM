"""Form 5 (co-owner & loan) and Form 9 (key handover): what opens them, the exact columns and log rows, one mail per send."""
from . import throwaway

throwaway.use()
throwaway.no_http()

import os
from datetime import date, datetime, timezone
from types import SimpleNamespace

from psycopg2.extras import Json

from backend import config
from backend.app import app
from backend.forms import google, kycstore, mail, store, token_request, whatsapp

from .throwaway import bearer, one, reset, rows, seed

web = app.test_client()
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
sent, wa = [], []


def fake_send(user, **m):
    sent.append(m)
    return {"gmail_id": f"g{len(sent)}", "thread_id": "T9", "message_id": "<m9>", "to": m["to"], "cc": m["cc"], "subject": m["subject"]}


mail.send = fake_send
google.access_token = lambda user_id: "tok"
whatsapp.key_handover = lambda p, submitter, actor: wa.append((p["uid"], submitter, actor["email"]))
store.later = lambda fn, *a, **k: fn(*a, **k)


def base():
    reset()
    sent.clear(), wa.clear()
    config.FORMS_OPEN = True
    os.environ["SEND_GMAIL"] = "1"
    seed("props", "users", email="asha@openhouse.in", name="Asha", is_active=True, allowed_forms=["ama-details", "final"])
    seed("props", "users", email="zed@openhouse.in", name="Zed", is_active=True, allowed_forms=["*"])
    seed("props", "users", email="mina@openhouse.in", name="Mina", is_active=True, allowed_forms=["*"], is_manager=True, managed_team=Json(["Asha"]))


def flat(uid="OHND1", **cols):
    return seed("props", "properties", **{"uid": uid, "city": "Noida", "assigned_by": "Asha", "tower_no": "A", "unit_no": "101", "society_name": "Ajnara", **cols})


def call(method, path, body=None, who="asha"):
    r = getattr(web, method)(f"/api/forms/{path}", headers=bearer(f"{who}@openhouse.in"), **({"json": body} if body is not None else {}))
    return r.status_code, r.get_json(silent=True)


def prop(cols, uid="OHND1"):
    return one("props", f"SELECT {cols} FROM properties WHERE uid = %s", (uid,))


def logs():
    return rows("props", "SELECT action, category, actor_email, dashboard, details FROM activity_logs ORDER BY id")


def test_co_owner_rules():
    base()
    flat("OHND0")
    flat(co_owner="Ravi", has_loan="Yes", deal_model="Brokerage", deal_bank_name="Kept Bank", co_owner_pan_url="https://res.cloudinary.com/pan.jpg", token_deal_submitted_at=NOW)
    flat("OHND2", token_deal_submitted_at=NOW)
    assert call("get", "ama-details/prefill/OHND0") == (400, {"error": "Deal Terms has not been sent from the CRM yet"})
    assert call("post", "ama-details/submit", {"uid": "OHND0"})[0] == 400
    assert call("get", "ama-details/prefill/OHND1", who="zed") == call("post", "ama-details/submit", {"uid": "OHND1"}, who="zed") == (404, {"error": "UID not found"})
    assert call("get", "ama-details/uids", who="zed") == (200, [])
    assert {r["uid"]: bool(r["filled"]) for r in call("get", "ama-details/uids")[1]} == {"OHND1": False, "OHND2": False}
    assert call("post", "ama-details/submit", {"uid": "OHND2"})[1]["error"].startswith("This property has no co-owner and no loan")
    assert call("post", "ama-details/submit", {"uid": "OHND1", "cheque_ifsc": "SBIN0000001"})[1]["error"].startswith("Enter the bank A/C number")
    assert logs() == []

    ref = f"gs://{config.SELLER_KYC_BUCKET}/supply-kyc/OHND1/co_owner/x/1.jpg"
    body = {"uid": "OHND1", "co_owner_aadhaar_front_url": f"https://{kycstore.HOST}/{config.SELLER_KYC_BUCKET}/supply-kyc/OHND1/co_owner/x/1.jpg?X-Goog-Signature=z", "co_owner_pan_url": None,
            "loan_applicant_name": "Sita", "loan_co_applicant_name": "", "bank_name_loan": "Axis Bank Ltd.", "loan_account_number": "LN1", "outstanding_loan": 500000, "loan_pay_willingness": "Yes",
            "cheque_image_url": "https://res.cloudinary.com/c.jpg", "cheque_account_number": " 123456789 ", "cheque_bank_name": "HDFC Bank Ltd", "cheque_ifsc": "HDFC0000001"}
    assert call("post", "ama-details/submit", body) == (200, {"success": True, "uid": "OHND1"})
    assert prop("co_owner_aadhaar_front_url f, co_owner_pan_url p, loan_co_applicant_name c, outstanding_loan::int o, loan_account_number l, cheque_account_number a, cheque_image_url i") == {
        "f": ref, "p": "https://res.cloudinary.com/pan.jpg", "c": None, "o": 500000, "l": "LN1", "a": "123456789", "i": "https://res.cloudinary.com/c.jpg"}
    assert prop("deal_bank_name b, deal_bank_account_number a, deal_ifsc_code i, ama_submitted_at s") == {"b": "Kept Bank", "a": "123456789", "i": "HDFC0000001", "s": None}
    log = logs()[-1]
    assert (log["action"], log["category"], log["dashboard"], log["details"]["form_number"]) == ("co_owner_loan_resubmitted", "form", "Forms", 5)     # its PAN was on file
    assert "co_owner_pan_url" not in log["details"]["changes"] and log["details"]["changes"]["deal_ifsc_code"] == {"old": None, "new": "HDFC0000001"}


def test_co_owner_loan_only():
    base()
    flat(has_loan="Yes", token_deal_submitted_at=NOW, cheque_account_number="9")
    assert call("post", "ama-details/submit", {"uid": "OHND1", "cheque_account_number": "1"}) == (409, {"error": "The loan was added after this page was opened. Load the property again"})
    assert call("post", "ama-details/submit", {"uid": "OHND1", "loan_account_number": "L", "outstanding_loan": "5", "cheque_account_number": "1", "co_owner_pan_url": "x"})[0] == 200
    assert prop("cheque_account_number a, co_owner_pan_url p, outstanding_loan::int o") == {"a": "9", "p": None, "o": 5}
    assert (logs()[0]["action"], logs()[0]["details"]) == ("co_owner_loan_submitted", {"form_number": 5, "is_draft": False})


def test_cheque_reading():
    base()
    own, other = (f"gs://{config.SELLER_KYC_BUCKET}/supply-kyc/{u}/owner/cheque/1.jpg" for u in ("OHND1", "OHND11"))
    flat(deal_model="Brokerage", token_deal_submitted_at=NOW)
    config.GOOGLE_VISION_API_KEY = "k"
    fetched = []
    kycstore.read = lambda name: fetched.append(name) or (b"x", "image/jpeg")
    for image, who in ((other, "asha"), (own, "zed")):
        assert call("post", "ama-details/cheque-ocr", {"uid": "OHND1", "imageUrl": image}, who=who) == (404, {"error": "UID not found"})
    assert fetched == []
    token_request.requests.post = lambda *a, **k: SimpleNamespace(json=lambda: {"responses": [{"fullTextAnnotation": {"text": "HDFC Bank\nHDFC0000001\n123456789012"}}]})
    status, got = call("post", "ama-details/cheque-ocr", {"uid": "OHND1", "imageUrl": own})
    throwaway.no_http()
    assert (status, got["account_number"], got["ifsc_code"], len(fetched)) == (200, "123456789012", "HDFC0000001", 1)


def test_handover_dates():
    base()
    flat("OHND0")
    flat(pending_request_submitted_at=NOW, key_handover_date=date(2026, 12, 5))
    flat("OHND2", pending_request_submitted_at=NOW, occupancy_status="Owner Staying", owner_will_vacate="No")
    assert call("get", "final/prefill/OHND0") == call("post", "final/submit", {"uid": "OHND0", "key_handover_date": "2026-12-10"}) == (
        400, {"error": "The Pending Amount Request has not been sent from the CRM yet"})
    status, p = call("get", "final/prefill/OHND1")
    assert status == 200 and p["key_handover_date"] == "2026-12-05" and p["assigned_by_email"] == "asha@openhouse.in"
    assert not [c for c in p if "bank" in c or "cheque" in c or "aadhaar" in c or "loan" in c]
    assert call("post", "final/submit", {"uid": "OHND1"}) == (400, {"error": "Actual Key Handover Date required"})
    assert call("post", "final/submit", {"uid": "OHND2"}) == (400, {"error": "Date of AMA missing — submit Form 6 first"})
    assert call("get", "final/pdf/OHND1") == (400, {"error": "Submit form first"})
    seen = lambda: prop("key_handover_date d, final_submitted_at IS NOT NULL s")
    assert call("post", "final/submit", {"uid": "OHND1", "key_handover_date": "2026-12-10"})[0] == 200 and seen() == {"d": date(2026, 12, 10), "s": True}
    assert call("post", "final/submit", {"uid": "OHND1", "key_handover_date": "2026-12-11"})[0] == 200
    assert [(r["action"], r["details"].get("changes")) for r in logs()] == [
        ("key_handover_submitted", None), ("key_handover_resubmitted", {"key_handover_date": {"old": "2026-12-10", "new": "2026-12-11"}})]
    seed("props", "properties", uid="OHND3", assigned_by="Asha", pending_request_submitted_at=NOW, occupancy_status="Owner Staying", owner_will_vacate="No", ama_date=date(2026, 11, 2))
    assert call("post", "final/submit", {"uid": "OHND3", "key_handover_date": "2026-12-10"})[0] == 200
    assert prop("key_handover_date d", "OHND3") == {"d": date(2026, 11, 2)}


def test_receipt_has_no_bank_values():
    base()
    flat(pending_request_submitted_at=NOW, final_submitted_at=NOW, deal_token_amount=100000, deal_bank_account_number="55566677788", deal_neft_reference="NEFTREF1")
    r = web.get("/api/forms/final/pdf/OHND1", headers=bearer("asha@openhouse.in"))
    page = r.get_data(as_text=True)
    assert r.status_code == 200 and "1,00,000" in page and "55566677788" not in page and "NEFTREF1" not in page


def test_mail():
    base()
    flat(pending_request_submitted_at=NOW, owner_broker_name="A & B", co_owner_email="co@x.com", key_handover_date=date(2026, 12, 5), email_message_id="<old>")
    path = "final/send-email/OHND1"
    os.environ["SEND_GMAIL"] = "0"
    assert call("post", path, {})[0] == 503
    os.environ["SEND_GMAIL"] = "1"
    assert call("post", path, {}, who="zed")[0] == 404
    assert call("post", path, {}) == (400, {"error": "Form must be submitted first"})
    one("props", "UPDATE properties SET final_submitted_at = now() RETURNING uid")
    assert call("post", path, {}) == (400, {"error": "Owner email not found. Set it in Deal Terms form."})
    one("props", "UPDATE properties SET owner_email = 'own@x.com' RETURNING uid")
    with mail.one_at_a_time("OHND1"):
        assert call("post", path, {"force": True}) == (409, {"error": mail.HOLD})
    assert sent == [] and logs() == [] and wa == []

    assert call("post", path, {}) == (200, {"success": True, "messageId": "g1"})
    m = sent[0]
    assert (m["to"], m["subject"]) == ("own@x.com, co@x.com", "OHND1 - Openhouse Offer | A 101 - Ajnara | A & B"), m
    assert m["cc"] == "supply@openhouse.in, bookings@openhouse.in, accounts@openhouse.in, abhishek.rathore@openhouse.in, mina@openhouse.in, asha@openhouse.in", m["cc"]
    assert "A &amp; B" in m["html"] and "05 Dec 2026" in m["html"] and (m["thread_id"], m["references"]) == (None, "<old>")
    assert prop("final_email_sent s, email_thread_id t, email_message_id m") == {"s": True, "t": "T9", "m": "<m9>"}
    assert [(r["action"], r["category"], r["actor_email"], r["details"]["gmail_id"]) for r in logs()] == [("email_key_handover", "email", "asha@openhouse.in", "g1")]
    assert wa == [("OHND1", "Asha", "asha@openhouse.in")]
    assert call("post", path, {}) == (409, {"error": "Email Sent Already", "alreadySent": True}) and len(sent) == 1
    one("props", "UPDATE properties SET email_thread_id = 'TMD' RETURNING uid")
    assert call("post", path, {"force": True})[0] == 200 and sent[1]["thread_id"] == "TMD"
    assert prop("email_thread_id t")["t"] == "TMD" and len(logs()) == 2


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
