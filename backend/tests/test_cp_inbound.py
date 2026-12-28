"""Self-check for CP's inbound addresses, copied as CP has them: the sales relay (/relay/submissions/on-behalf, needs
RELAY_API_KEY) and the Google Sheet syncs (/sync/*, need SYNC_SECRET_TOKEN). With the key unset (a fresh deploy) they
refuse and write nothing; with a wrong or missing key they refuse; with the right one they write what CP writes, on the
throwaway DB. They are not the partners' app, so the partner switch does not touch them. CP's /sync/collated-data has
been a no-op in CP since 2026-07-08 (it answers before its token check and writes nothing): kept as CP has it. CP's
relay-as-partner path, with the relay key unset, falls through to the token check (fails closed). Our staff's /me works
next to all of this. Run: python -m backend.tests.test_cp_inbound"""
import smtplib
from datetime import datetime, timezone
from unittest.mock import patch

from backend.app import create_app
from backend.cp import on_behalf_submission
from backend.cp.config import Config
from backend.tests import throwaway
from backend.tests.test_people import seed_rm
from backend.tests.throwaway import bearer, one, rows, seed, snapshot

throwaway.use()
throwaway.no_http()
smtplib.SMTP = smtplib.SMTP_SSL = throwaway._refuse_http  # CP's alert mails go by Gmail SMTP: never in a test
app = create_app()
RELAY_KEY, SYNC_TOKEN = "relay-test-key", "sync-test-token"
RELAY = "/api/cp/relay/submissions/on-behalf"
# CP's sync routes that check the token (routes/sync.py); POST /collated-data is CP's no-op and answers before it.
SYNC = [("POST", "channel-partners"), ("POST", "channel-partners/update"), ("POST", "acquisition-prices"), ("GET", "submissions"),
        ("GET", "collated-data/stats")]
NOOP = {"ok": True, "inserted": 0, "skipped": 0, "total": 0, "note": "inventory sync disabled"}


def graph():
    """CP staff (a Noida manager and RM), a partner, an inactive partner, an admin channel_partner, one submission, the
    Noida city row, one acquisition price, one Direct `inventory` listing."""
    throwaway.reset()
    g = {"mgr": seed_rm("mgr@openhouse.in", name="Mgr", phone="+91 9000000001", is_manager=True, city="Noida")}
    g["rm"] = seed_rm("rm@openhouse.in", name="Rm One", phone="+91 9000000002", manager_ids=[g["mgr"]["id"]], city="Noida")
    g["admin"] = seed("cp", "channel_partners", cp_code="ADMIN", name="Admin", phone="9000000004", email="admin@openhouse.in",
                      role="admin", is_admin=True, city="Noida")
    g["cp"] = seed("cp", "channel_partners", cp_code="CP0001", name="Partner", phone="9000000005", role="cp", rm_id=g["rm"]["id"],
                   city="Noida")
    g["gone"] = seed("cp", "channel_partners", cp_code="CP0002", name="Gone", phone="9000000007", role="cp", is_active=False)
    g["sub"] = seed("cp", "submissions", cp_id=g["cp"]["id"], society_name="Palm Grove", status="Submitted", public_id="OHLNC0001",
                    city="Noida", tower="A", unit_no="101")
    g["city"] = seed("cp", "cities", name="Noida")
    seed("cp", "acquisition_prices", society_name="Old Society", city="Noida", acq_price_lakhs=99)
    seed("direct", "oh_id_counter", city_code="N", counter=0, suffix="")  # Direct's OH ID trigger needs it
    seed("direct", "inventory", city="Noida", listing_link="https://example.test/listing/1", last_synced_at=datetime.now(timezone.utc))
    return g


def relay_headers(**kw):
    h = {"X-API-Key": RELAY_KEY, "X-Broker-Id": "+91 90000 00005", "X-Sales-Id": "98765 43210", "X-Sales-Name": "Sales Person"}
    h.update(kw)
    return {k: v for k, v in h.items() if v is not None}


def answer(r):
    return r.status_code, r.get_json()


def test_relay_refuses_without_its_key():
    """RELAY_API_KEY unset, empty or blank: CP's own 503, whatever the caller sends, and nothing written."""
    graph()
    client = app.test_client()
    before = snapshot()
    for key in (None, "", "   "):
        with patch.object(Config, "RELAY_API_KEY", key):
            for headers in (relay_headers(), relay_headers(**{"X-API-Key": key or ""}), {}, bearer("admin@openhouse.in")):
                r = client.post(RELAY, json={"society": "Lake View", "city": "Noida"}, headers=headers)
                assert answer(r) == (503, {"error": "Relay is not configured"}), (key, headers, answer(r))
    assert snapshot() == before


def test_relay_as_partner_without_key_fails_closed():
    """CP's _relay_user_or_none answers (None, None) when the key is unset: require_auth then falls through to the token
    check, so relay headers alone get CP's 401, and our staff token still works next to them. Switch on and off."""
    graph()
    client = app.test_client()
    for on in (False, True):
        with patch.multiple(Config, RELAY_API_KEY=None, CP_PARTNER_API=on):
            for path in ("/api/cp/me", "/api/cp/societies"):
                r = client.get(path, headers=relay_headers())
                assert answer(r) == (401, {"error": "Missing authentication credentials"}), (on, path, answer(r))
            r = client.get("/api/cp/me", headers={**relay_headers(), **bearer("rm@openhouse.in")})
            assert r.status_code == 200 and r.get_json()["user"]["name"] == "Rm One", r.get_json()


def test_relay_checks_as_cp():
    """Key set: CP's refusals, in CP's order, and nothing written."""
    g = graph()
    client = app.test_client()
    before = snapshot()
    with patch.object(Config, "RELAY_API_KEY", RELAY_KEY):
        cases = [(relay_headers(**{"X-API-Key": None}), (401, {"error": "Invalid relay API key"})),
                 (relay_headers(**{"X-API-Key": "wrong"}), (401, {"error": "Invalid relay API key"})),
                 (relay_headers(**{"X-Broker-Id": None}),
                  (400, {"error": "X-Broker-Id header with a valid phone is required for relay on-behalf requests"})),
                 (relay_headers(**{"X-Sales-Id": None}), (400, {"error": "X-Sales-Id header with sales phone is required"})),
                 (relay_headers(**{"X-Broker-Id": "9111111111"}), (404, {"error": "Broker not found for the provided phone"})),
                 (relay_headers(**{"X-Broker-Id": g["gone"]["phone"]}), (400, {"error": "Target CP is inactive"})),
                 (relay_headers(**{"X-Broker-Id": g["admin"]["phone"]}), (400, {"error": "Target is an admin account, not a CP"})),
                 (bearer("admin@openhouse.in"), (401, {"error": "Invalid relay API key"}))]  # our staff token is no relay key
        for headers, want in cases:
            r = client.post(RELAY, json={"society": "Lake View", "city": "Noida"}, headers=headers)
            assert answer(r) == want, (headers, answer(r))
    assert snapshot() == before


def test_relay_writes_as_cp():
    """The right key: a submission for the broker, written as CP writes it (partner switch off: not the partners' app)."""
    g = graph()
    partner, client, alerts = g["cp"], app.test_client(), []
    with patch.object(Config, "RELAY_API_KEY", RELAY_KEY), \
            patch.object(on_behalf_submission, "send_new_submission_alert_async", alerts.append):
        r = client.post(RELAY, json={"society": "Lake View", "city": "Noida", "tower": "B", "unit_no": "202", "bhk": "3", "floor": "2",
                                     "sqft": 1500, "asking_price": 15000000}, headers=relay_headers())
        assert r.status_code == 201, r.get_json()
        sid = r.get_json()["submission_id"]
        assert r.get_json() == {"success": True, "submission_id": sid, "public_id": "OHLNC0002", "status": "Submitted", "unit_less": False,
                                "message": "Unit submitted for evaluation", "submitted_by_name": "Sales Person", "target_cp_name": "Partner",
                                "show_contact_rm_page": False, "duplicate": None}
        row = one("cp", "SELECT cp_id, society_name, city, tower, unit_no, bhk::text AS bhk, sqft, asking_price, status, submitted_by_name, listing_rm_id "
                        "FROM submissions WHERE id = %s", (sid,))
        assert row == {"cp_id": partner["id"], "society_name": "Lake View", "city": "Noida", "tower": "B", "unit_no": "202", "bhk": "3.0",
                       "sqft": 1500, "asking_price": 15000000, "status": "Submitted", "submitted_by_name": "Sales Person",
                       "listing_rm_id": g["mgr"]["id"]}, row
        assert rows("cp", "SELECT actor_cp_id, actor_rm_id, kind, to_status, text FROM submission_events WHERE submission_id = %s", (sid,)) == [
            {"actor_cp_id": partner["id"], "actor_rm_id": None, "kind": "system", "to_status": "Submitted",
             "text": "Unit submitted (submitted by Sales Person on behalf of CP Partner)"}]
        assert rows("cp", "SELECT actor_id, actor_type, action, category, dashboard, entity_uid, entity_id, details FROM activity_log") == [
            {"actor_id": None, "actor_type": "system", "action": "submission_created_relay_sales", "category": "submission",
             "dashboard": "CP Inventory", "entity_uid": "OHLNC0002", "entity_id": sid,
             "details": {"target_cp_id": partner["id"], "target_cp_name": "Partner", "initial_status": "Submitted",
                         "submitted_by_name": "Sales Person"}}]
        assert alerts == [sid]
        # no X-Sales-Name: CP stamps the sales phone
        r = client.post(RELAY, json={"society": "Lake View", "city": "Noida", "skip_unit_details": True},
                        headers=relay_headers(**{"X-Sales-Name": None}))
        assert r.status_code == 201 and r.get_json()["submitted_by_name"] == "9876543210", r.get_json()


def test_sync_refuses_without_its_token():
    """SYNC_SECRET_TOKEN unset or empty: CP's 503 on every checked sync route; set: 401 for a missing or wrong token.
    POST /collated-data is CP's no-op either way. Nothing is written."""
    graph()
    client = app.test_client()
    before = snapshot()
    for token, headers, want in [(None, {"X-Sync-Token": SYNC_TOKEN}, (503, {"error": "Sync endpoint not configured"})),
                                 ("", {"X-Sync-Token": ""}, (503, {"error": "Sync endpoint not configured"})),
                                 (SYNC_TOKEN, {}, (401, {"error": "Unauthorized"})),
                                 (SYNC_TOKEN, {"X-Sync-Token": "wrong"}, (401, {"error": "Unauthorized"})),
                                 (SYNC_TOKEN, bearer("admin@openhouse.in"), (401, {"error": "Unauthorized"}))]:
        with patch.object(Config, "SYNC_SECRET_TOKEN", token):
            for method, path in SYNC:
                r = client.open(f"/api/cp/sync/{path}", method=method, json={"rows": [{"name": "X", "phone_number": "9123456780"}]},
                                headers=headers)
                assert answer(r) == want, (token, path, answer(r))
            r = client.post("/api/cp/sync/collated-data", json={"rows": [{"city": "Noida", "listing_link": "https://example.test/2"}]},
                            headers=headers)
            assert answer(r) == (200, NOOP), answer(r)
    assert snapshot() == before


def test_sync_writes_as_cp():
    """The right token: each sync does what CP's does, on the throwaway DB (partner switch off)."""
    g = graph()
    client = app.test_client()
    h = {"X-Sync-Token": SYNC_TOKEN}
    with patch.object(Config, "SYNC_SECRET_TOKEN", SYNC_TOKEN):
        # new partners from the sheet: insert-only, deduped on the phone
        r = client.post("/api/cp/sync/channel-partners", headers=h, json={"rows": [
            {"name": "New CP", "phone_number": "+91 98765 43210", "cp_code": "CPN1", "company_name": "NewCo", "city": "Noida",
             "micro_markets": "Sector 50, Sector 51"},
            {"name": "Partner again", "phone_number": "9000000005"}, {"name": "", "phone_number": "9123456780"}]})
        j = r.get_json()
        assert r.status_code == 200 and (j["inserted"], j["skipped_existing"], j["skipped_invalid"]) == (1, 1, 1), j
        new = one("cp", "SELECT cp_code, name, phone, company, city, micro_markets, is_admin, is_active, role FROM channel_partners "
                        "WHERE phone = '9876543210'")
        assert new == {"cp_code": "CPN1", "name": "New CP", "phone": "9876543210", "company": "NewCo", "city": "Noida",
                       "micro_markets": ["Sector 50", "Sector 51"], "is_admin": False, "is_active": True, "role": "cp"}, new

        # details of existing partners: a dry run writes nothing; then one update and ONE log row
        upd = {"rows": [{"phone_number": "9000000005", "name": "Partner Renamed", "email": "P@Example.com", "city": "noida"}]}
        before = snapshot()
        r = client.post("/api/cp/sync/channel-partners/update", headers=h, json={**upd, "dry_run": True})
        assert r.status_code == 200 and r.get_json()["updated"] == 1 and r.get_json()["dry_run"] is True and snapshot() == before
        r = client.post("/api/cp/sync/channel-partners/update", headers=h, json=upd)
        assert r.status_code == 200 and r.get_json()["updated"] == 1, r.get_json()
        assert one("cp", "SELECT name, email, city, city_id FROM channel_partners WHERE id = %s", (g["cp"]["id"],)) == \
            {"name": "Partner Renamed", "email": "p@example.com", "city": "Noida", "city_id": g["city"]["id"]}
        assert rows("cp", "SELECT actor_type, action, category, details FROM activity_log") == [
            {"actor_type": "system", "action": "cp_sheet_update", "category": "channel_partner",
             "details": {"updated": 1, "fields": {"name": 1, "email": 1, "city": 0, "company": 0, "micro_markets": 0}, "city_id_filled": 0,
                         "cp_codes": ["CP0001"]}}]

        # acquisition prices: the table is replaced
        r = client.post("/api/cp/sync/acquisition-prices", headers=h, json={"rows": [
            {"society_name": "Lake View", "city": "Noida", "acq_price_lakhs": "₹145L", "bhk": "3", "sqft": "1,500"},
            {"society_name": "No Price", "city": "Noida", "acq_price_lakhs": ""}]})
        assert r.status_code == 200 and (r.get_json()["inserted"], r.get_json()["skipped_invalid"]) == (1, 1), r.get_json()
        got = rows("cp", "SELECT society_name, city, bhk, sqft, acq_price_lakhs::text AS p FROM acquisition_prices")
        assert got == [{"society_name": "Lake View", "city": "Noida", "bhk": "3", "sqft": 1500, "p": "145.00"}], got

        # read-only exports
        r = client.get("/api/cp/sync/submissions?since_id=0", headers=h)
        assert r.status_code == 200 and [x["id"] for x in r.get_json()["rows"]] == [g["sub"]["id"]], r.get_json()
        r = client.get("/api/cp/sync/collated-data/stats", headers=h)  # Direct's `inventory`, read
        assert r.status_code == 200 and (r.get_json()["total"], r.get_json()["added_24h"]) == (1, 1), r.get_json()

        # CP's inventory sync: a no-op in CP (since 2026-07-08), so Direct's `inventory` is not written
        before = snapshot()
        r = client.post("/api/cp/sync/collated-data", headers=h, json={"rows": [{"city": "Noida", "listing_link": "https://example.test/2"}]})
        assert answer(r) == (200, NOOP) and snapshot() == before
        assert one("direct", "SELECT count(*) AS n FROM inventory")["n"] == 1


def test_staff_me_with_inbound_keys_set():
    """Our staff's /me (CP's answer, from the live row) with the relay key and sync token set and the partner switch off."""
    g = graph()
    with patch.multiple(Config, RELAY_API_KEY=RELAY_KEY, SYNC_SECRET_TOKEN=SYNC_TOKEN):
        r = app.test_client().get("/api/cp/me", headers=bearer("rm@openhouse.in"))
    assert r.status_code == 200 and r.get_json()["user"] == {
        "id": f"rm-{g['rm']['id']}", "rm_id": g["rm"]["id"], "cp_code": f"RM{g['rm']['id']:04d}", "name": "Rm One", "phone": "+91 9000000002",
        "company": "Openhouse", "city": "Noida", "isAdmin": False, "role": "rm", "isManager": False, "isViewer": False,
        "managerIds": [g["mgr"]["id"]], "microMarkets": []}, r.get_json()


if __name__ == "__main__":
    test_relay_refuses_without_its_key()
    test_relay_as_partner_without_key_fails_closed()
    test_relay_checks_as_cp()
    test_relay_writes_as_cp()
    test_sync_refuses_without_its_token()
    test_sync_writes_as_cp()
    test_staff_me_with_inbound_keys_set()
    print("ok")
