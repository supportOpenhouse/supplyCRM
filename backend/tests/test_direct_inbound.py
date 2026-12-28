"""Self-check for Direct's telephony, AI-call and inbound sync APIs on the throwaway DB. No request leaves the machine.
Run: python -m backend.tests.test_direct_inbound"""
import os
from contextlib import contextmanager
from unittest.mock import patch

import requests

from backend.app import create_app
from backend.direct import config as direct_config
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user
from backend.tests.throwaway import bearer, one, seed

throwaway.use()
throwaway.no_http()
app = create_app()
client = app.test_client()

ADMIN, RM = "ad@openhouse.in", "a@openhouse.in"
CALL = {"callID": "c1", "Leg": "A", "callType": "1", "SourceNumber": "9000000001", "callBackParams": {"lead_id": "OHLND0001"}}


def sign_up(email, **row):
    """A Direct user with Direct Inventory = Full on the Users page: Direct's own rules decide what they may do."""
    seed_direct_user(email, **row)
    seed_forms_user(email, supplycrm_access={"direct": "full"})


def calls() -> int:
    return one("direct", "SELECT COUNT(*) AS n FROM call_logs")["n"]


def test_webhook_refused_without_secret():
    throwaway.reset()
    with patch.object(direct_config, "BONVOICE_WEBHOOK_SECRET", ""):
        for url in ("/api/direct/bonvoice/webhook", "/api/direct/bonvoice/webhook?token="):
            r = client.post(url, json=CALL)
            assert r.status_code == 403, (r.status_code, r.data)     # Direct's answer to a bad token
            assert client.get(url).status_code == 403
    assert calls() == 0


def test_webhook_accepts_with_secret():
    throwaway.reset()
    with patch.object(direct_config, "BONVOICE_WEBHOOK_SECRET", "hook"):
        assert client.post("/api/direct/bonvoice/webhook?token=wrong", json=CALL).status_code == 403 and calls() == 0
        for body in (CALL, {**CALL, "callType": "2", "Status": "ANSWERED"}):     # two events of one leg
            r = client.post("/api/direct/bonvoice/webhook?token=hook", json=body)
            assert r.status_code == 200, (r.status_code, r.data)
    row = one("direct", "SELECT call_id, oh_id, answered, status FROM call_logs")
    assert calls() == 1 and row == {"call_id": "c1", "oh_id": "OHLND0001", "answered": True, "status": "ANSWERED"}, row


def test_ingest_off_without_token():
    throwaway.reset()
    count = lambda: one("direct", "SELECT COUNT(*) AS n FROM ai_calls")["n"]
    with patch.object(direct_config, "AI_CALLS_TOKEN", ""):
        assert client.post("/api/direct/ai-calls/ingest", json={"call_id": "x1"}).status_code == 503 and count() == 0
    with patch.object(direct_config, "AI_CALLS_TOKEN", "ai"):
        assert client.post("/api/direct/ai-calls/ingest", json={"call_id": "x1"}, headers={"X-AI-Calls-Token": "no"}).status_code == 401
        assert count() == 0
        H = {"X-AI-Calls-Token": "ai"}
        r = client.post("/api/direct/ai-calls/ingest", headers=H, json={"call_id": "x1", "outcome": "connected"})
        assert r.status_code == 200 and r.get_json()["created"] is True, (r.status_code, r.get_json())
        r = client.post("/api/direct/ai-calls/ingest", headers=H, json=[{"call_id": "x1", "call_tag": "want_to_sell"}, {"call_id": "x2"}])
        assert r.status_code == 200 and [i["created"] for i in r.get_json()["results"]] == [False, True], r.get_json()
    row = one("direct", "SELECT outcome, call_tag, converted_oh_id FROM ai_calls WHERE call_id = 'x1'")
    assert count() == 2 and row == {"outcome": "connected", "call_tag": "want_to_sell", "converted_oh_id": None}, row


def test_convert_is_live():
    """A person's action: not behind the AI-push job's switch."""
    throwaway.reset()
    sign_up(ADMIN, role="admin", name="Ad")
    seed("direct", "oh_id_counter", city_code="N", counter=0, suffix="")
    seed("direct", "ai_calls", call_id="x1", phone="+919810043058", city="Noida", society="Palm Grove", raw={})
    with patch.dict(os.environ):
        os.environ.pop("JOB_DIRECT_AI_CALL_PUSH", None)
        r = client.post("/api/direct/ai-calls/convert", headers=bearer(ADMIN), json={"ids": [1]})
    assert r.status_code == 200 and r.get_json() == {"added": [{"id": 1, "oh_id": "OHLND0001"}], "skipped": []}, r.get_json()


def test_sheet_needs_token():
    throwaway.reset()
    seed("direct", "oh_id_counter", city_code="N", counter=0, suffix="")
    count = lambda: one("direct", "SELECT COUNT(*) AS n FROM inventory")["n"]
    body = {"rows": [{"city": "Noida", "society": "Palm Grove", "listing_link": "https://x/1"}]}
    for headers in ({}, {"X-Sync-Token": ""}):
        assert client.post("/api/direct/sync/sheet", headers=headers, json=body).status_code == 401
    assert count() == 0
    with patch.object(direct_config, "SYNC_TOKEN", "sync"):
        r = client.post("/api/direct/sync/sheet", headers={"X-Sync-Token": "sync"}, json=body)
    assert r.status_code == 200 and r.get_json()["inserted"] == 1 and count() == 1, r.get_json()


def test_oh_pricing_needs_token():
    throwaway.reset()
    societies = lambda: one("direct", "SELECT string_agg(society, ',' ORDER BY society) AS s FROM oh_pricing")["s"]

    def push(society, first, token="sync"):
        row = {"society": society, "city": "Noida", "bhk": 2, "sqft": 1000, "price": 12500000}
        return client.post("/api/direct/sync/oh-pricing", headers={"X-Sync-Token": token},
                           json={"source_sheet": "Noida + GZB", "is_first_batch": first, "rows": [row]})

    with patch.object(direct_config, "SYNC_TOKEN", ""):
        assert push("A", True, "").status_code == 401 and societies() is None
    with patch.object(direct_config, "SYNC_TOKEN", "sync"):
        assert push("A", True, "wrong").status_code == 401 and societies() is None
        for society, first, want in (("A", True, "A"), ("B", False, "A,B"), ("C", True, "C")):
            r = push(society, first)
            assert r.status_code == 200 and r.get_json()["inserted"] == 1 and societies() == want, (r.get_json(), societies())


class _Answer:
    status_code = 200
    text = ""

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


@contextmanager
def _bonvoice(body):
    """Fake Bonvoice for the with block: a configured client whose every POST is recorded. Yields the list."""
    sent = []
    with patch.object(direct_config, "BONVOICE_BASE_URL", "https://bonvoice.invalid"), \
            patch.object(direct_config, "BONVOICE_TOKEN", "fake"), patch.object(direct_config, "BONVOICE_DID", "8000000000"), \
            patch.object(requests, "post", lambda url, **kw: sent.append((url, kw)) or _Answer(body)):
        yield sent


def test_click_to_call_uses_patched_http():
    throwaway.reset()
    sign_up(RM, role="rm", name="A", phone="+91 90000 00001")
    seed("direct", "inventory", oh_id="OHLND0001", city="Noida", society="Palm Grove", seller_phone="9000000002",
         listing_link="https://x/1")
    with _bonvoice({"responseType": "Success"}) as sent:
        r = client.post("/api/direct/bonvoice/call", headers=bearer(RM), json={"oh_id": "OHLND0001"})
    assert r.status_code == 200 and r.get_json()["status"] == "ringing", (r.status_code, r.get_json())
    (url, kw), = sent
    assert url.startswith("https://bonvoice.invalid/"), url
    payload = kw["json"]
    assert (payload["destination"], payload["legBDestination"], payload["legACallerID"]) == \
        ("9000000001", "9000000002", "8000000000"), payload


def test_call_pull_switched():
    """"Sync from Bonvoice" is the supply-sync job's pull: off until JOB_DIRECT_SUPPLY_SYNC=1."""
    throwaway.reset()
    sign_up(ADMIN, role="admin", name="Ad")
    post = lambda: client.post("/api/direct/bonvoice/calls/sync?from=2026-12-01&to=2026-12-02", headers=bearer(ADMIN))
    with _bonvoice({"data": [{"callID": "p1", "Customer": "9000000002", "Agent": "8000000000", "Status": "ANSWERED"}]}) as sent, \
            patch.dict(os.environ):
        for switch in (None, "0", "true"):
            os.environ.pop("JOB_DIRECT_SUPPLY_SYNC", None)
            if switch is not None:
                os.environ["JOB_DIRECT_SUPPLY_SYNC"] = switch
            r = post()
            assert r.status_code == 200 and r.get_json() == {"fetched": 0, "stored": 0, "skipped_off_did": 0, "linked": 0,
                                                            "switched_off": True}, (switch, r.get_json())
        assert sent == [] and calls() == 0
        os.environ["JOB_DIRECT_SUPPLY_SYNC"] = "1"
        r = post()
        assert r.status_code == 200 and r.get_json()["stored"] == 1 and len(sent) == 1 and calls() == 1, (r.get_json(), sent)


if __name__ == "__main__":
    test_webhook_refused_without_secret()
    test_webhook_accepts_with_secret()
    test_ingest_off_without_token()
    test_convert_is_live()
    test_sheet_needs_token()
    test_oh_pricing_needs_token()
    test_click_to_call_uses_patched_http()
    test_call_pull_switched()
    throwaway.reset()
    print("ok")
