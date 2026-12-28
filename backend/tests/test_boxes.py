"""Self-check for the Mails and Seller App boxes (api/boxes.py, services/gmail_thread.py, services/tmd_supply.py) on the throwaway DB.
No network: Gmail, the Google token exchange and TMD are patched. Run: python -m backend.tests.test_boxes"""
import base64
import hashlib
import hmac
import json
import time

from backend import config
from backend.api import auth, units as api_units
from backend.app import create_app
from backend.services import gmail_thread, tmd_supply
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user
from backend.tests.test_tracker import flat_with
from backend.tests.test_units import rec
from backend.tests.throwaway import one, seed

throwaway.use()
config.MEMBERS_READ_ONLY = ""    # the rules under the view-only switch (that one: test_access)
app = create_app()
client = app.test_client()
KEY = "test-key"
# made by the Tracker's own api/_tmd.js uploadTicket("test-key", {ohid:"F1", slot:"sale_deed", by:"asha@openhouse.in", name:'Āsha K/"x"'})
# with Date.now() = 1767000000123 (node, 23 Dec 2026)
TRACKER_TICKET = ("eyJvaGlkIjoiRjEiLCJzbG90Ijoic2FsZV9kZWVkIiwiYnkiOiJhc2hhQG9wZW5ob3VzZS5pbiIsIm5hbWUiOiLEgHNoYSBLL1wieFwiIiwiZXhwIjoxNzY3MDAwNjAwfQ"
                  ".7b89aab760158e060b62dd7137720c1616d1b85265b70e41672c3f6e6b6ccfdc")


def H(email):
    return {"Authorization": "Bearer " + auth._issue_jwt({"email": email, "name": "x"})}


class Resp:
    def __init__(self, status, data):
        self.status_code, self._data = status, data
        self.ok = 200 <= status < 300

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


def setup():
    throwaway.use(); throwaway.reset()
    config.TMD_API_URL, config.TMD_SUPPLY_KEY = "https://tmd.test/", KEY
    config.GOOGLE_SERVICE_ACCOUNT_JSON = '{"client_email": "sa@x.iam", "private_key": "k"}'
    gmail_thread._tokens.clear()
    for e, n, role in (("asha@openhouse.in", "Asha K", "commenter"), ("view@openhouse.in", "View V", "viewer"), ("lead@openhouse.in", "Lead L", "manager")):
        seed_forms_user(e, name=n)
        seed("props", "dashboard_users", email=e, name=n, role=role)
    seed_forms_user("Token.Req@openhouse.in", name="Tok R")
    seed_forms_user("gone@openhouse.in", name="Gone G", active=False)
    flats = []
    seed_direct_user("dm@openhouse.in", role="manager", cities=["Gurgaon"])          # sees F1 through its Direct lead only
    for uid, owner, legacy in (("F1", "Asha K", False), ("F2", "Someone Else", False), ("F3", "View V", False), ("LEGACY-1", "Asha K", True)):
        seed("props", "properties", uid=uid, assigned_by=owner, city="Gurgaon")
        recs = [rec("F", uid, "Negotiation", tower=uid, owner=owner, field_exec=None, legacy=legacy, status="Negotiation", cancelled_on=None)]
        if uid == "F1":
            recs.append(rec("D", "OH1", "Qualified", tower=uid, owner="Somebody", assigned_rm_ids=[]))
        flats.append(flat_with(*recs))
    data = {"by_ref": {r["ref"].upper(): f for f in flats for r in f["records"]}}
    api_units._data = lambda: data


def logs(uid="F1"):
    conn = throwaway._connect("props")
    with conn, conn.cursor() as cur:
        cur.execute("SELECT action, category, actor_email, actor_name, dashboard, details FROM activity_logs WHERE uid = %s AND category = 'seller_app' ORDER BY id", (uid,))
        out = cur.fetchall()
    conn.close()
    return out


def b64u(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def receipt(payload: dict, key=KEY) -> str:
    """TMD's receipt, by hand: base64url(JSON) "." hex HMAC-SHA256(key, "tmd-supply-receipt." + part 1)."""
    body = b64u(json.dumps(payload, separators=(",", ":")))
    return body + "." + hmac.new(key.encode(), ("tmd-supply-receipt." + body).encode(), hashlib.sha256).hexdigest()


# ---------- TMD: ticket and receipt ----------

def test_ticket_equals_trackers():
    assert tmd_supply.ticket(KEY, "F1", "sale_deed", "asha@openhouse.in", 'Āsha K/"x"', now=1767000000.123) == TRACKER_TICKET


def test_receipt_verify():
    now = time.time()
    good = {"ohid": "F1", "slot": "sale_deed", "by": "asha@openhouse.in", "file_id": 7, "file_name": "a.pdf", "size": 10, "verified": True, "at": int(now)}
    assert tmd_supply.verify_receipt(KEY, receipt(good))["file_id"] == 7
    assert tmd_supply.verify_receipt(KEY, receipt(good, key="other")) is None                       # bad sig
    assert tmd_supply.verify_receipt(KEY, receipt({**good, "at": int(now) - 16 * 60})) is None      # old
    assert tmd_supply.verify_receipt(KEY, receipt({**good, "at": int(now) + 16 * 60})) is None      # future
    assert tmd_supply.verify_receipt(KEY, receipt({**good, "at": str(int(now))})) is None           # at must be a number
    body, sig = receipt(good).split(".")
    assert tmd_supply.verify_receipt(KEY, body + "." + sig.upper()) is None                         # 64 lower-case hex only
    assert tmd_supply.verify_receipt(KEY, body) is None and tmd_supply.verify_receipt(KEY, "") is None
    assert tmd_supply.verify_receipt(KEY, receipt(good) + ".extra")["slot"] == "sale_deed"          # JS split(".") keeps the first two parts


def test_receipt_route():
    setup()
    now = int(time.time())
    good = {"ohid": "F1", "slot": "sale_deed", "by": "ASHA@openhouse.in", "file_id": 7, "file_name": "a.pdf", "size": 10, "verified": 1, "at": now}
    for bad in ({**good, "by": "lead@openhouse.in"}, {**good, "ohid": "F2"}, {**good, "at": now - 3600}):
        r = client.post("/api/boxes/F1/seller-app/receipt", json={"receipt": receipt(bad)}, headers=H("asha@openhouse.in"))
        assert r.status_code == 400 and r.get_json()["error"] == "Not a valid upload receipt", r.get_json()
    r = client.post("/api/boxes/F1/seller-app/receipt", json={"receipt": receipt(good, key="x")}, headers=H("asha@openhouse.in"))
    assert r.status_code == 400
    assert logs() == []
    from backend.services import tracker
    handed, real = [], tracker.log
    tracker.log = lambda uid, action, category, details, p, **k: (handed.append(list(details)), real(uid, action, category, details, p, **k))[1]
    try:
        r = client.post("/api/boxes/F1/seller-app/receipt", json={"receipt": receipt(good)}, headers=H("asha@openhouse.in"))
    finally:
        tracker.log = real
    assert r.status_code == 200 and r.get_json() == {"ok": True}, r.get_json()
    # the Tracker's key order; tracker.log appends source and timestamp_ist after these
    assert handed == [["stage", "field", "slot", "paper", "file_name", "file_size", "file_id", "verified", "uploaded_at", "ohid"]], handed
    [l] = logs()
    d = l["details"]
    assert l["action"] == "seller_app_paper_uploaded" and l["dashboard"] == "Supply CRM" and l["actor_email"] == "asha@openhouse.in" and l["actor_name"] == "Asha K"
    assert d["stage"] == "uploaded" and d["paper"] == "Sale deed" and d["file_size"] == 10 and d["verified"] is True and d["ohid"] == "F1" and d["source"] == "supply_crm"
    assert d["uploaded_at"].endswith("Z") and len(d["uploaded_at"]) == 24


def test_upload_start_and_failed():
    setup()
    r = client.post("/api/boxes/F1/seller-app/upload", json={"slot": "nope", "file_name": "a.pdf", "file_size": 5}, headers=H("asha@openhouse.in"))
    assert r.status_code == 400 and r.get_json()["error"] == "Unknown paper"
    r = client.post("/api/boxes/F1/seller-app/upload", json={"slot": "sale_deed", "file_name": "x" * 300, "file_size": "12"}, headers=H("asha@openhouse.in"))
    out = r.get_json()
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store", out
    assert out["upload_url"] == "https://tmd.test/api/supply/seller-app/papers/sale_deed/files?ohid=F1" and out["expires_in_minutes"] == 10
    assert KEY not in json.dumps(out)
    body, sig = out["ticket"].split(".")
    assert hmac.new(KEY.encode(), ("tmd-supply-upload." + body).encode(), hashlib.sha256).hexdigest() == sig
    t = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    assert list(t) == ["ohid", "slot", "by", "name", "exp"] and t["by"] == "asha@openhouse.in" and t["name"] == "Asha K"
    assert abs(t["exp"] - (time.time() + 600)) < 5
    [l] = logs()
    assert l["action"] == "seller_app_upload_started" and l["category"] == "seller_app"
    assert l["details"]["file_name"] == "x" * 200 and l["details"]["file_size"] == 12 and l["details"]["paper"] == "Sale deed" and l["details"]["stage"] == "started"
    r = client.post("/api/boxes/F1/seller-app/failed", json={"slot": "property_tax", "file_name": "b.pdf", "file_size": None, "failed": "E" * 400},
                    headers=H("asha@openhouse.in"))
    assert r.status_code == 200 and r.get_json() == {"ok": True}
    l = logs()[-1]
    assert l["action"] == "seller_app_upload_failed" and l["details"]["error"] == "E" * 300 and l["details"]["file_size"] is None and l["details"]["paper"] == "Property tax"


def test_started_log_failure_means_no_ticket():
    setup()
    from backend.services import tracker
    real = tracker.log
    tracker.log = lambda *a, **k: (lambda cur, saved=None: (_ for _ in ()).throw(RuntimeError("db down")))
    try:
        r = client.post("/api/boxes/F1/seller-app/upload", json={"slot": "sale_deed", "file_name": "a.pdf"}, headers=H("asha@openhouse.in"))
        assert r.status_code == 503 and r.get_json() == {"error": "Couldn't record the upload in Logs, so it wasn't started. Try again."}, r.get_json()
        r = client.post("/api/boxes/F1/seller-app/failed", json={"slot": "sale_deed", "file_name": "a.pdf", "failed": "x"}, headers=H("asha@openhouse.in"))
        assert r.status_code == 200 and r.get_json() == {"ok": True}                                # swallowed
        now = int(time.time())
        good = {"ohid": "F1", "slot": "sale_deed", "by": "asha@openhouse.in", "file_id": 7, "file_name": "a.pdf", "size": 10, "verified": True, "at": now}
        r = client.post("/api/boxes/F1/seller-app/receipt", json={"receipt": receipt(good)}, headers=H("asha@openhouse.in"))
        assert r.status_code == 500 and r.get_json() == {"error": "The upload went through, but the tracker couldn't record it in Logs"}
    finally:
        tracker.log = real
    assert logs() == []


def test_who_may_upload():
    setup()
    r = client.post("/api/boxes/F3/seller-app/upload", json={"slot": "sale_deed", "file_name": "a.pdf"}, headers=H("view@openhouse.in"))
    assert r.status_code == 403 and r.get_json()["error"] == "Viewers cannot make edits", r.get_json()
    r = client.post("/api/boxes/F2/seller-app/upload", json={"slot": "sale_deed", "file_name": "a.pdf"}, headers=H("asha@openhouse.in"))
    assert r.status_code == 403
    assert logs("F3") == [] and logs("F2") == []
    config.TMD_SUPPLY_KEY = ""
    r = client.post("/api/boxes/F1/seller-app/upload", json={"slot": "sale_deed"}, headers=H("asha@openhouse.in"))
    assert r.status_code == 503 and r.get_json()["error"] == "Seller App view isn't set up (TMD_API_URL / TMD_SUPPLY_KEY)"


def test_seller_app_get_and_kyc():
    setup()
    calls = []

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append((url, params, headers, timeout))
        if params.get("ohid") == "F3":
            return Resp(404, {"error": "No deal"})
        if params.get("id") == "9":
            return Resp(500, None)
        return Resp(200, {"summary": "ok", "url": "https://k"} if "id" in params else {"summary": "ok"})

    real = tmd_supply.requests.get
    tmd_supply.requests.get = fake_get
    try:
        r = client.get("/api/boxes/F3/seller-app", headers=H("view@openhouse.in"))                 # viewers may read
        assert r.status_code == 404 and r.get_json() == {"error": "No deal"}
        r = client.get("/api/boxes/F1/seller-app", headers=H("asha@openhouse.in"))
        assert r.status_code == 200 and r.get_json() == {"summary": "ok", "can_upload": True} and r.headers["Cache-Control"] == "no-store"
        assert calls[-1] == ("https://tmd.test/api/supply/seller-app", {"ohid": "F1"}, {"X-Supply-Key": KEY, "Accept": "application/json"}, 20)
        r = client.get("/api/boxes/F1/seller-app/kyc/3", headers=H("asha@openhouse.in"))
        assert r.status_code == 200 and r.get_json()["url"] == "https://k"
        assert calls[-1][0] == "https://tmd.test/api/supply/seller-app/kyc-file" and calls[-1][1] == {"ohid": "F1", "id": "3", "viewer": "asha@openhouse.in"}
        r = client.get("/api/boxes/F1/seller-app/kyc/9", headers=H("asha@openhouse.in"))
        assert r.status_code == 502 and r.get_json() == {"error": "TMD answered 500"}
        n = len(calls)
        assert client.get("/api/boxes/F2/seller-app", headers=H("asha@openhouse.in")).status_code == 403
        assert client.get("/api/boxes/F2/seller-app/kyc/3", headers=H("asha@openhouse.in")).status_code == 403
        assert client.get("/api/boxes/LEGACY-1/seller-app", headers=H("asha@openhouse.in")).status_code == 404
        assert len(calls) == n
        # the Tracker's per-record rule: a Direct manager who sees F1 only through its Direct lead gets 403, the POC 200
        for path in ("/api/boxes/F1/seller-app", "/api/boxes/F1/seller-app/kyc/3", "/api/boxes/F1/mails"):
            assert client.get(path, headers=H("dm@openhouse.in")).status_code == 403, path
        assert len(calls) == n
        assert client.get("/api/boxes/F1/seller-app/kyc/0", headers=H("asha@openhouse.in")).status_code == 404 and len(calls) == n
        tmd_supply.requests.get = lambda *a, **k: Resp(200, {"summary": "ok"})
        assert client.get("/api/boxes/F3/seller-app", headers=H("view@openhouse.in")).get_json()["can_upload"] is False
    finally:
        tmd_supply.requests.get = real
    assert logs() == []                                                                               # a KYC open writes nothing


# ---------- Gmail ----------

def part(mime, text, **kw):
    return {"mimeType": mime, "body": {"data": base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")}, **kw}


def msg(ms, body, subject="S", **kw):
    return {"internalDate": str(ms), "payload": {"mimeType": "multipart/alternative", "headers": [{"name": "From", "value": "a@x"}, {"name": "Subject", "value": subject}],
                                                  "parts": [part("text/plain", body)] + kw.get("extra", [])}, "snippet": "snip"}


def test_body_cleanup():
    assert gmail_thread.strip_quoted("Yes, approved.\n\nOn Mon, 1 Dec 2026 at 10:00, Asha K <asha@openhouse.in>\nwrote:\n> old\n> older") == "Yes, approved."
    assert gmail_thread.strip_quoted("Fine\n> a\n> b\nsig") == "Fine"
    assert gmail_thread.strip_quoted("Only one\n> line") == "Only one\n> line"
    assert gmail_thread.html_to_text("<style>x</style><p>Hi&nbsp;there</p><br>&#8377;5 &amp; more") == "Hi there\n\n₹5 & more"
    first = gmail_thread.shape(msg(1767000000000, "x" * 9000), True)
    assert first["body"] == "x" * 8000 + "\n…" and first["date"] == "2025-12-29T09:20:00.000Z" and first["subject"] == "S" and first["from"] == "a@x"
    reply = gmail_thread.shape(msg(1, "ok\r\nOn Tue, 2 Dec 2026, B wrote:\n> q", extra=[{"mimeType": "application/pdf", "filename": "deal.pdf", "body": {}}]), False)
    assert reply["body"] == "ok" and reply["attachments"] == ["deal.pdf"] and reply["cc"] == "" and reply["to"] == ""
    html_only = {"internalDate": "1", "payload": {"mimeType": "text/html", "body": {"data": part("", "<b>Hi</b>")["body"]["data"]}}}
    assert gmail_thread.shape(html_only, True)["body"] == "Hi"
    assert gmail_thread.shape({"internalDate": "1", "payload": {"mimeType": "text/plain", "body": {}}, "snippet": "sn"}, True)["body"] == "sn"


def test_mails_route():
    setup()
    seed("props", "activity_logs", uid="F1", action="email_token_request", category="x", actor_email="", dashboard="Forms")
    seed("props", "activity_logs", uid="F1", action="email_token_request", category="x", actor_email="Sender@openhouse.in", dashboard="Forms")
    one("props", "UPDATE properties SET txn_mgmt_thread_id = 'T1', email_thread_id = 'D1', token_requested_by = 'Tok R ' WHERE uid = 'F1' RETURNING uid")
    asked = []
    tokens = []

    def fake_token(mailbox):
        tokens.append(mailbox)
        return "tok-" + mailbox

    def fake_get(url, headers=None, params=None, timeout=None):
        mailbox = headers["Authorization"].split("tok-")[1]
        asked.append((url.rsplit("/", 1)[1], mailbox, params))
        if url.endswith("/T1") and mailbox == "asha@openhouse.in":
            return Resp(200, {"messages": [msg(2000, "token request"), msg(4000, "Approved\nOn Mon wrote somebody wrote:\n> token request")]})
        if url.endswith("/D1") and mailbox == "token.req@openhouse.in":
            return Resp(200, {"messages": [msg(3000, "deal terms")]})
        return Resp(404, {})

    real_t, real_g = gmail_thread._access_token, gmail_thread.requests.get
    gmail_thread._access_token, gmail_thread.requests.get = fake_token, fake_get
    try:
        r = client.get("/api/boxes/F1/mails", headers=H("view@openhouse.in"))          # F1 is not the viewer's
        assert r.status_code == 403 and asked == []
        r = client.get("/api/boxes/F1/mails", headers=H("asha@openhouse.in"))
        out = r.get_json()
        assert r.status_code == 200, out
        # sender of that thread's latest log (none for Deal Terms here), then the POC's Forms email, then the token requester's; lower-cased
        assert [(t, m) for t, m, _ in asked] == [("T1", "sender@openhouse.in"), ("T1", "asha@openhouse.in"),
                                                 ("D1", "asha@openhouse.in"), ("D1", "token.req@openhouse.in")], asked
        assert asked[0][2] == {"format": "full"}
        assert out["threads"] == [{"kind": "token", "label": "Token request", "found": True, "mailbox": "asha@openhouse.in"},
                                  {"kind": "deal", "label": "Deal Terms", "found": True, "mailbox": "token.req@openhouse.in"}]
        assert [m["body"] for m in out["messages"]] == ["token request", "deal terms", "Approved"]
        assert [m["thread"] for m in out["messages"]] == ["token", "deal", "token"] and out["messages"][1]["threadLabel"] == "Deal Terms"

        one("props", "UPDATE properties SET txn_mgmt_thread_id = 'GONE', email_thread_id = NULL WHERE uid = 'F1' RETURNING uid")
        out = client.get("/api/boxes/F1/mails", headers=H("asha@openhouse.in")).get_json()
        assert out.pop("has_mail_thread") is True
        assert out == {"messages": [], "threads": [
            {"kind": "token", "label": "Token request", "found": False, "reason": "Not found in the sender's mailbox (it may have been deleted)"},
            {"kind": "deal", "label": "Deal Terms", "found": False, "reason": "Not sent yet"}]}, out

        one("props", "UPDATE properties SET txn_mgmt_thread_id = NULL WHERE uid = 'F2' RETURNING uid")
        assert client.get("/api/boxes/F3/mails", headers=H("view@openhouse.in")).get_json()["has_mail_thread"] is False

        gmail_thread.requests.get = lambda *a, **k: Resp(500, {})
        r = client.get("/api/boxes/F1/mails", headers=H("asha@openhouse.in"))
        assert r.status_code == 502 and r.get_json()["error"] == "Couldn't load the mails: Gmail 500"
        assert client.get("/api/boxes/LEGACY-1/mails", headers=H("asha@openhouse.in")).get_json() == {"error": "No mails for legacy rows"}
    finally:
        gmail_thread._access_token, gmail_thread.requests.get = real_t, real_g


def test_access_token_cache_and_failure():
    from datetime import datetime, timedelta, timezone
    made = []

    class Creds:
        def __init__(self, subject, fail):
            self.subject, self.fail, self.token, self.expiry = subject, fail, None, None

        def refresh(self, request):
            if self.fail:
                raise gmail_thread.RefreshError("unauthorized_client")
            self.token, self.expiry = "tok-" + self.subject, datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=self.ttl)

    def make(info, scopes, subject):
        assert scopes == ["https://www.googleapis.com/auth/gmail.readonly"] and info["client_email"] == "sa@x.iam"
        c = Creds(subject, subject == "bad@x")
        c.ttl = 30 if subject == "short@x" else 3600
        made.append(subject)
        return c

    real = gmail_thread.service_account.Credentials.from_service_account_info
    gmail_thread.service_account.Credentials.from_service_account_info = make
    config.GOOGLE_SERVICE_ACCOUNT_JSON = '{"client_email": "sa@x.iam", "private_key": "k"}'
    gmail_thread._tokens.clear()
    try:
        assert gmail_thread._access_token("a@x") == "tok-a@x" == gmail_thread._access_token("a@x") and made == ["a@x"]
        gmail_thread._access_token("short@x"); gmail_thread._access_token("short@x")              # under 60 s left: fetched again
        assert made == ["a@x", "short@x", "short@x"]
        try:
            gmail_thread._access_token("bad@x")
        except RuntimeError as e:
            assert "bad@x" in str(e)
        else:
            raise AssertionError("a failed token exchange must raise")
        config.GOOGLE_SERVICE_ACCOUNT_JSON = ""
        gmail_thread._tokens.clear()
        try:
            gmail_thread._access_token("a@x")
        except RuntimeError as e:
            assert str(e) == "GOOGLE_SERVICE_ACCOUNT_JSON is not set"
        else:
            raise AssertionError("no service account must raise")
    finally:
        gmail_thread.service_account.Credentials.from_service_account_info = real


if __name__ == "__main__":
    test_ticket_equals_trackers()
    test_receipt_verify()
    test_receipt_route()
    test_upload_start_and_failed()
    test_started_log_failure_means_no_ticket()
    test_who_may_upload()
    test_seller_app_get_and_kyc()
    test_body_cleanup()
    test_mails_route()
    test_access_token_cache_and_failure()
    print("ok")
