"""Form 3: what a submit writes, who is refused, and the token mail (once, to whom, what is saved after it). Gmail, Google and Vision are fakes."""
from . import throwaway

throwaway.use()
throwaway.no_http()

import os
import re
from base64 import urlsafe_b64decode
from email import message_from_bytes, policy
from pathlib import Path
from types import SimpleNamespace

import requests

from backend import config
from backend.app import app
from backend.forms import google, kycstore, mail, pdf, store, token_request

from .throwaway import bearer, one, reset, rows, seed

web = app.test_client()
API = "/api/forms/token-request"
CHEQUE = "https://files.example/cheque.jpg"
FORM = {"uid": "OHND1", "deal_model": "Existing", "token_requested_by": "Asha", "deal_token_amount": "100000", "cheque_image_url": CHEQUE, "cheque_bank_name": "HDFC Bank Ltd",
        "cheque_account_number": "123456789", "cheque_ifsc": "HDFC0000001", "registry_status": "Registered", "occupancy_status": "Vacant", "key_handover_date": "2027-01-10",
        "guaranteed_sale_price": "142.5", "total_deposit": 400000, "performance_guarantee": 300000, "refundable_deposit": 0, "initial_period": "90", "grace_period": "30",
        "rent_payable_initial_period": "N/A", "rent_payable_grace_period": "25000", "documents_available": '["  Builder Buyer Agreement"]', "owner_email": "owner@example.com",
        "has_loan": "No", "brokerage_ama_signed": "1", "brokerage_ama_signed_amount": 142500, "is_draft": False}
gmail = []          # every call: (method, url, json / params)
answer = {}


def _http(method):
    def call(url, headers=None, timeout=None, json=None, params=None, data=None):
        ok = lambda body, status=200: SimpleNamespace(ok=status < 400, status_code=status, json=lambda: body, content=b"jpg", headers={"content-type": "image/jpeg"}, raise_for_status=lambda: None)
        if url == CHEQUE:
            return ok({})
        gmail.append((method, url, json or params))
        if url.endswith("/send"):
            hook = answer.get("send")
            return hook(ok) if hook else ok({"id": "g1", "threadId": "t1"})
        if url.endswith("/messages"):
            return ok({"messages": answer.get("found", [])})
        return ok({"payload": {"headers": [{"name": "Message-Id", "value": "<real@mail.gmail.com>"}]}})
    return call


def base():
    reset()
    config.FORMS_OPEN = True
    gmail.clear(), answer.clear()
    os.environ.update(SEND_GMAIL="1")
    os.environ.pop("TEST_GMAIL_TO", None)
    requests.post, requests.get = _http("post"), _http("get")
    google.access_token = lambda user_id: "tok"
    pdf.render, store.later, mail.WAIT = (lambda html: b"%PDF-fake"), (lambda fn, *a, **k: None), 0
    seed("props", "users", email="asha.rao@openhouse.in", name="Asha", is_active=True, allowed_forms=["token-request"])
    seed("props", "users", email="zed@openhouse.in", name="Zed", is_active=True, allowed_forms=["token-request"])
    seed("props", "users", email="admin@openhouse.in", name="Ad Min", is_active=True, is_admin=True)
    seed("props", "properties", uid="OHND1", city="Noida", source="CP", assigned_by="Asha", society_name="Ajnara", tower_no="B", unit_no="1203", floor="Top", area_sqft=1250,
         demand_price=150, owner_broker_name="Ravi Kumar", contact_no="9999999999", visit_submitted_at="2026-12-01")


def post(path, body, who="asha.rao"):
    r = web.post(API + path, json=body, headers=bearer(f"{who}@openhouse.in"))
    return r.status_code, r.get_json()


def flat(cols):
    return one("props", f"SELECT {cols} FROM properties WHERE uid = 'OHND1'")


def logs(action):
    return rows("props", "SELECT * FROM activity_logs WHERE action = %s ORDER BY id", (action,))


def test_submit():
    base()
    assert post("/submit", FORM, "zed") == (404, {"error": "UID not found"})
    for change, text in (({"key_handover_date": ""}, "Tentative Key Handover Date is required"), ({"owner_email": " "}, "Owner email is required"),
                         ({"occupancy_status": "Owner Staying"}, "Select whether the owner will vacate the property"),
                         ({"deal_model": "Brokerage", "seller_brokerage_pct": "0"}, "Enter the Brokerage %")):
        assert post("/submit", {**FORM, **change}) == (400, {"error": text}), text
    assert flat("token_submitted_at, owner_email") == {"token_submitted_at": None, "owner_email": None} and not rows("props", "SELECT 1 FROM activity_logs")
    assert post("/submit", {**FORM, "floor": "", "tower_no": None}) == (200, {"success": True, "uid": "OHND1", "draft": False})
    p = flat("floor, tower_no, deal_token_amount::float a, guaranteed_sale_price::float g, key_handover_date::text k, token_is_draft, token_submitted_at IS NOT NULL t, city, source,"
             " demand_price, brokerage_ama_signed_amount b, initial_period, token_request_email_sent")
    assert p == {"floor": "Top", "tower_no": "B", "a": 100000, "g": 142.5, "k": "2027-01-10", "token_is_draft": False, "t": True, "city": "Noida", "source": "CP",
                 "demand_price": 150, "b": "142500", "initial_period": 90, "token_request_email_sent": p["token_request_email_sent"]} and not p["token_request_email_sent"]
    assert [(x["details"], x["dashboard"], x["category"]) for x in logs("token_request_submitted")] == [({"form_number": 3, "is_draft": False}, "Forms", "form")]

    assert post("/submit", FORM)[0] == 409
    assert post("/submit", {**FORM, "deal_token_amount": 50000, "for_approval": True, "owner_email": ""})[0] == 200
    again = logs("token_request_resubmitted")[0]["details"]
    assert again["changes"] == {"deal_token_amount": {"old": 100000, "new": 50000}} and again["resubmitted"] and flat("owner_email")["owner_email"] == "owner@example.com"

    store.run("OHND1", lambda cur: cur.execute("UPDATE properties SET final_submitted_at = now(), key_handover_date = '2026-12-20'"))
    assert post("/submit", {**FORM, "deal_model": "Brokerage", "seller_brokerage_pct": "1.5", "seller_brokerage_gst_inclusive": True, "cheque_account_number": None}, "admin")[0] == 200
    assert flat("key_handover_date::text k, deal_token_amount::float a, total_deposit::float t, cheque_account_number c, seller_brokerage_pct::float p, seller_brokerage_gst_inclusive g") == {
        "k": "2026-12-20", "a": 0, "t": 0, "c": "123456789", "p": 1.5, "g": True}


def test_reads_and_owner():
    base()
    get = lambda path, who="asha.rao": web.get(API + path, headers=bearer(f"{who}@openhouse.in"))
    assert [r["uid"] for r in get("/uids").get_json()] == ["OHND1"] and get("/uids", "zed").get_json() == [] and get("/prefill/OHND1", "zed").status_code == 404
    p = get("/prefill/OHND1").get_json()
    assert p["assigned_by_email"] == "asha.rao@openhouse.in" and not {"loan_account_number", "outstanding_loan", "deal_bank_account_number"} & set(p)
    assert p["token_approval"] is None and "token_not_approved_reason" not in p
    store.run("OHND1", lambda cur: cur.execute("UPDATE properties SET token_approval = 'not_approved', token_approval_by = 'Rahool'"))
    for note in ("Token not approved: old", "Token not approved: PAN missing", "Called the owner"):
        seed("props", "property_notes", uid="OHND1", note=note, author_name="Rahool")
    p = get("/prefill/OHND1").get_json()
    assert (p["token_approval"], p["token_approval_by"], p["token_not_approved_reason"]) == ("not_approved", "Rahool", "Token not approved: PAN missing")
    assert b"Ravi Kumar" in get("/pdf/OHND1").data and get("/pdf/OHND1", "zed").status_code == 404
    assert post("/update-owner/OHND1", {"first_name": "Sita", "last_name": "Rao", "owner_broker_name": "Sita Rao", "contact_no": "8888888888", "cp_name": "Ravi Kumar", "cp_phone": "9999999999"})[0] == 200
    assert flat("owner_broker_name o, contact_no c, cp_name n, cp_phone p") == {"o": "Sita Rao", "c": "8888888888", "n": "Ravi Kumar", "p": "9999999999"}
    assert logs("broker/cp change")[0]["details"]["changes"] == {"owner_broker_name": {"old": "Ravi Kumar", "new": "Sita Rao"}, "contact_no": {"old": "9999999999", "new": "8888888888"},
                                                                 "cp_name": {"old": None, "new": "Ravi Kumar"}}
    for _ in range(2):      # nothing changed the second time: no second log row
        assert post("/update-co-owner/OHND1", {"co_owner": " Mohan ", "co_owner_number": ""})[0] == 200
    assert flat("co_owner")["co_owner"] == "Mohan" and len(logs("co-owner change")) == 1


def test_mail():
    base()
    del os.environ["SEND_GMAIL"]
    assert post("/send-email/OHND1", {})[0] == 503
    os.environ["SEND_GMAIL"] = "1"

    def none(user_id):
        raise google.NotConnected("sign in again")
    google.access_token = none
    assert post("/send-email/OHND1", {}) == (400, {"error": "sign in again"})
    google.access_token = lambda user_id: "tok"
    assert post("/send-email/OHND1", {}, "zed")[0] == 404 and post("/send-email/OHND1", {})[1]["error"] == "Token request must be submitted first"
    post("/submit", {**FORM, "cheque_image_url": ""})
    assert post("/send-email/OHND1", {})[1]["error"] == "Upload the cancelled cheque before sending this email."
    assert not gmail and not logs("email_token_request")

    post("/submit", {**FORM, "for_approval": True})
    store.run("OHND1", lambda cur: cur.execute("UPDATE properties SET token_approval = 'not_approved', token_approval_by = 'Rahool', token_approval_at = now()"))
    with mail.one_at_a_time("OHND1"):
        assert post("/send-email/OHND1", {"force": True}) == (409, {"error": mail.HOLD}) and not gmail
    assert post("/send-email/OHND1", {}) == (200, {"success": True, "messageId": "g1"})
    m = message_from_bytes(urlsafe_b64decode(gmail[0][2]["raw"] + "=="), policy=policy.default)
    assert (m["To"], m["Cc"], m["From"], m["Subject"]) == ("support@openhouse.in", None, "asha.rao@openhouse.in", "OHND1 - Token Request | B 1203 - Ajnara | Ravi Kumar")
    assert [a.get_filename() for a in m.iter_attachments()] == ["Token_Request_OHND1.pdf", "OHND1_Cancelled_Cheque.jpg"] and "threadId" not in gmail[0][2]
    body = m.get_body().get_content()
    assert all(t in body for t in ("token payment of <strong>₹ 1,00,000</strong> for <strong>B -1203 Ajnara</strong>", "1% (₹1,42,500)", "Attached (OHND1_Cancelled_Cheque.jpg)", "<strong>Asha Rao</strong>")), body
    assert flat("token_request_email_sent s, txn_mgmt_thread_id t, txn_mgmt_message_id m, token_approval a, token_approval_by b") == {"s": True, "t": "t1", "m": "<real@mail.gmail.com>", "a": None, "b": None}
    sent = logs("email_token_request")
    assert [(x["details"], x["actor_email"], x["actor_name"], x["category"], x["dashboard"]) for x in sent] == [
        ({"to": ["support@openhouse.in"], "cc": [], "gmail_id": "g1", "subject": m["Subject"]}, "asha.rao@openhouse.in", None, "email", "Forms")]
    assert logs("token_approval_reopened")[0]["details"]["rejected_by"] == "Rahool"
    assert post("/send-email/OHND1", {}) == (409, {"error": "Email Sent Already", "alreadySent": True})
    # paid: a "not approved" stays
    store.run("OHND1", lambda cur: cur.execute("UPDATE properties SET token_approval = 'not_approved', deal_neft_reference = 'N1'"))
    assert post("/send-email/OHND1", {"force": True})[0] == 200 and flat("token_approval")["token_approval"] == "not_approved" and len(logs("email_token_request")) == 2


def test_gmail_trouble():
    base()
    post("/submit", FORM)
    sends = lambda: sum(u.endswith("/send") for _, u, _ in gmail)

    def dropped(ok):
        raise requests.ConnectionError("closed")
    answer.update(send=dropped, found=[{"id": "g9", "threadId": "t9"}])         # it did leave: found, not sent again
    assert post("/send-email/OHND1", {})[1]["messageId"] == "g9" and sends() == 1 and len(logs("email_token_request")) == 1
    gmail.clear(), answer.update(found=[])
    assert post("/send-email/OHND1", {"force": True})[0] == 500 and sends() == 3 and len(logs("email_token_request")) == 1
    gmail.clear(), answer.update(send=lambda ok: ok({"error": {"message": "Bad"}}, 400))
    assert post("/send-email/OHND1", {"force": True}) == (500, {"error": "Bad"}) and sends() == 1
    answer.clear()

    was = token_request._sent
    token_request._sent = lambda *a: 1 / 0         # the save after the mail fails: said so, and the log row is there
    status, said = post("/send-email/OHND1", {"force": True})
    token_request._sent = was
    assert status == 500 and "was sent" in said["error"] and len(logs("email_token_request")) == 2


def test_test_flat():
    base()
    seed("props", "properties", uid="OHGC1001", city="Gurgaon", source="CP", assigned_by="Asha", token_submitted_at="2026-12-01", deal_token_amount=0)
    assert post("/send-email/OHGC1001", {})[0] == 503 and not gmail
    os.environ["TEST_GMAIL_TO"] = "a@openhouse.in,b@openhouse.in"
    assert post("/send-email/OHGC1001", {})[0] == 200
    m = message_from_bytes(urlsafe_b64decode(gmail[0][2]["raw"] + "=="), policy=policy.default)
    assert m["To"] == "a@openhouse.in, b@openhouse.in" and m["Cc"] is None and logs("email_token_request")[0]["details"]["to"] == ["a@openhouse.in", "b@openhouse.in"]
    real = mail.send({"id": 1, "email": "x@openhouse.in"}, uid="OHGC1001", to="owner@example.com", cc="supply@openhouse.in", subject="s", html="h")
    assert (real["to"], real["cc"]) == ("a@openhouse.in, b@openhouse.in", "")


def test_addresses():
    base()
    from psycopg2.extras import Json
    seed("props", "users", email="mina@openhouse.in", name="Mina", is_active=True, is_manager=True, managed_team=Json(["asha"]))
    assert mail.addresses("a@x.com b@x.com;A@X.com, junk") == "a@x.com, b@x.com"
    assert mail.city_cc("supply@openhouse.in", "Ghaziabad") == "supply@openhouse.in, animesh.singh@openhouse.in"
    assert mail.managers_cc("owner@x.com", "supply@openhouse.in", "asha.rao@openhouse.in") == "supply@openhouse.in, mina@openhouse.in"
    assert mail.staff_cc("asha.rao@openhouse.in", "c@x.com", {"assigned_by": "Asha", "token_requested_by": "Zed "}) == "c@x.com, zed@openhouse.in"


def test_ocr():
    base()
    assert post("/cheque-ocr", {"imageUrl": CHEQUE})[0] == 500      # no key
    config.GOOGLE_VISION_API_KEY = "k"
    text = "HDFC BANK\nIFSC hdfc0001234\nA/c 123456789 50100012345678"
    requests.post = lambda url, **k: SimpleNamespace(json=lambda: {"responses": [{"fullTextAnnotation": {"text": text}}]})
    assert post("/cheque-ocr", {"imageUrl": CHEQUE})[1] == {"extracted": True, "raw": text, "bank_name": "HDFC BANK", "account_number": "50100012345678", "ifsc_code": "HDFC0001234"}
    assert post("/cheque-ocr", {})[0] == 400
    seed("props", "properties", uid="OHND2", city="Noida", assigned_by="Asha")
    was, kycstore.read = kycstore.read, lambda name: (b"jpg", "image/jpeg")
    mine = kycstore.ref(kycstore.object_name("OHND1", "owner", "cheque_image", "c.jpg"))
    signed = f"https://{kycstore.HOST}/{config.SELLER_KYC_BUCKET}/{kycstore.name_of(mine)}?X-Goog-Signature=1"
    for url in (mine, signed):
        assert post("/cheque-ocr", {"imageUrl": url, "uid": "OHND1"})[0] == 200
        for body, who in (({}, "asha.rao"), ({"uid": "OHND2"}, "asha.rao"), ({"uid": "OHND1"}, "zed")):      # no flat, another flat's file, not their flat
            assert post("/cheque-ocr", {"imageUrl": url, **body}, who) == (404, {"error": "UID not found"})
    kycstore.read = was
    config.GOOGLE_VISION_API_KEY = ""


def test_papers(render=pdf.render):
    from datetime import date
    assert [pdf.inr(n) for n in (0, 999, 1000, 1234567.5, 12345678)] == ["0", "999", "1,000", "12,34,567.5", "1,23,45,678"]
    assert (pdf._lakhs(142.5), pdf._lakhs(85), pdf._short(100000), pdf._short(50000)) == ("₹ 1.425 Crores", "₹ 85 Lakhs", "₹ 1 Lakhs", "₹ 50,000")
    p = {"uid": "OHND1", "owner_broker_name": "Ravi <Kumar>", "co_owner": "Sita", "contact_no": "9999999999", "city": "Noida", "society_name": "Ajnara", "tower_no": "B", "unit_no": "1203",
         "configuration": "3 BHK", "floor": "12", "area_sqft": 1650.0, "registry_status": "Registered", "occupancy_status": "Vacant", "key_handover_date": date(2027, 1, 10),
         "guaranteed_sale_price": 142.5, "total_deposit": 400000.0, "performance_guarantee": 300000.0, "deal_token_amount": 100000.0, "initial_period": 90,
         "rent_payable_initial_period": "N/A", "grace_period": 30, "rent_payable_grace_period": "25000", "documents_available": '["  Builder Buyer Agreement"]',
         "cheque_bank_name": "Test Bank", "cheque_account_number": "000011112222", "cheque_ifsc": "TEST0000001"}
    html = pdf.receipt_html(p)
    assert "Ravi &lt;Kumar&gt; &amp; Sita" in html and "10 Jan 2027" in html and "30 days → ₹ 25,000/mo" in html and "Service Fee" in pdf.receipt_html({**p, "deal_model": "Brokerage"})
    assert "₹ 5,00,000" in pdf.invoice_html({**p, "remaining_amount": 400000}) and "A/C —" in pdf.invoice_html({"uid": "X"})
    paper = render(re.sub(r"<link [^>]+>", "", html))        # without Google's font: no outside HTTP in a test
    assert paper[:4] == b"%PDF"
    if os.environ.get("RECEIPT_TO"):
        Path(os.environ["RECEIPT_TO"]).write_bytes(paper)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
