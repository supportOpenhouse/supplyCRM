"""Self-check for CP's copied staff APIs on the throwaway DB, as CP staff with our sign-in: a status change and the two
reassigns write what CP writes, the board load writes nothing while the sync switches are off, "View as CP" is switched
off, and two of CP's known bugs are kept as CP has them (user, 28 Dec: copy as is, fix later). No request leaves the machine.
Run: python -m backend.tests.test_cp_writes"""
import os
import smtplib
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import patch

from backend.app import create_app
from backend.cp.config import Config
from backend.cp.routes import admin
from backend.tests import throwaway
from backend.tests.cp_conftest import full
from backend.tests.test_people import seed_rm
from backend.tests.throwaway import bearer, one, seed, snapshot

throwaway.use()
throwaway.no_http()
smtplib.SMTP = smtplib.SMTP_SSL = throwaway._refuse_http  # CP's alert mails go by Gmail SMTP: never in a test
app = create_app()
client = app.test_client()
SYNCS = ("cp_visit_completed_sync", "cp_unit_details_sync", "cp_status_sync")
SYNC_FUNCS = ("_sync_visit_completed_from_properties", "_sync_unit_details_from_properties", "_sync_status_from_cp_inventory")


def graph():
    """CP staff (manager, RM under them, a second RM, a Noida viewer, an admin), one partner owned by the RM, one submission."""
    throwaway.reset()
    g = {"mgr": seed_rm("mgr@openhouse.in", name="Mgr", phone="+91 9000000001", is_manager=True, city="Noida"),
         "admin": seed("cp", "channel_partners", cp_code="ADMIN", name="Admin", phone="9000000004", email="admin@openhouse.in",
                       role="admin", is_admin=True, city="Noida"),
         "rm2": seed_rm("rm2@openhouse.in", name="Rm Two", phone="+91 9000000003", city="Noida"),
         "viewer": seed_rm("viewer@openhouse.in", name="View", phone="9000000006", is_viewer=True, city="Noida")}
    g["rm"] = seed_rm("rm@openhouse.in", name="Rm One", phone="+91 9000000002", manager_ids=[g["mgr"]["id"]], city="Noida")
    g["cp"] = seed("cp", "channel_partners", cp_code="CP0001", name="Partner", phone="9000000005", role="cp", rm_id=g["rm"]["id"],
                   city="Noida")
    g["sub"] = seed("cp", "submissions", cp_id=g["cp"]["id"], society_name="Palm Grove", status="Submitted", public_id="OHLNC0001",
                    city="Noida", tower="A", unit_no="101")
    full("mgr@openhouse.in", "admin@openhouse.in", "rm2@openhouse.in", "viewer@openhouse.in", "rm@openhouse.in")
    return g


def row(table, rid):
    return one("cp", f"SELECT * FROM {table} WHERE id = %s", (rid,))


def changed(before, after):
    return {k for k in after if after[k] != before[k]}


def events(sid):
    conn = throwaway._connect("cp")
    with conn, conn.cursor() as cur:
        cur.execute("SELECT submission_id, actor_cp_id, actor_rm_id, kind, from_status, to_status, text FROM submission_events "
                    "WHERE submission_id = %s ORDER BY id", (sid,))
        rows = cur.fetchall()
    conn.close()
    return rows


def logs():
    conn = throwaway._connect("cp")
    with conn, conn.cursor() as cur:
        cur.execute("SELECT actor_id, actor_type, actor_phone, action, category, dashboard, entity_uid, entity_type, entity_id, details "
                    "FROM activity_log ORDER BY id")
        rows = cur.fetchall()
    conn.close()
    return rows


@contextmanager
def switches(on=()):
    """The three JOB_CP_*_SYNC switches: the named ones "1", the others unset."""
    with patch.dict(os.environ):
        for name in SYNCS:
            os.environ.pop(f"JOB_{name.upper()}", None)
        for name in on:
            os.environ[f"JOB_{name.upper()}"] = "1"
        yield


@contextmanager
def recorders():
    """The three sync functions replaced by recorders; yields the list of names called, in order."""
    calls = []
    with patch.multiple(admin, **{f: (lambda f=f: calls.append(f) or 0) for f in SYNC_FUNCS}):
        yield calls


def test_status_change_writes_as_cp():
    g = graph()
    sid, rm = g["sub"]["id"], g["rm"]
    before = row("submissions", sid)
    r = client.post(f"/api/cp/admin/submissions/{sid}/status", json={"status": "Rejected", "status_reason": "Dead - Sold"},
                    headers=bearer("rm@openhouse.in"))
    assert r.status_code == 200 and r.get_json() == {"ok": True, "from": "Submitted", "to": "Rejected", "from_reason": None,
                                                     "to_reason": "Dead - Sold"}, r.get_json()
    after = row("submissions", sid)
    assert changed(before, after) == {"status", "status_reason", "updated_at"} and (after["status"], after["status_reason"]) == \
        ("Rejected", "Dead - Sold")
    assert events(sid) == [{"submission_id": sid, "actor_cp_id": None, "actor_rm_id": rm["id"], "kind": "status_change",
                            "from_status": "Submitted", "to_status": "Rejected", "text": None}]
    assert logs() == [{"actor_id": rm["id"], "actor_type": "rm", "actor_phone": "+91 9000000002", "action": "status_change",
                       "category": "submission", "dashboard": "CP Inventory", "entity_uid": "OHLNC0001", "entity_type": "submission",
                       "entity_id": sid, "details": {"from": "Submitted", "to": "Rejected", "from_reason": None, "to_reason": "Dead - Sold"}}]
    # CP's lock: a submission linked to a property (forms_uid) is moved by the sync only
    one("cp", "UPDATE submissions SET forms_uid = 'U1' WHERE id = %s RETURNING id", (sid,))
    r = client.post(f"/api/cp/admin/submissions/{sid}/status", json={"status": "Submitted"}, headers=bearer("rm@openhouse.in"))
    assert r.status_code == 400 and "linked to a property" in r.get_json()["error"], r.get_json()
    assert len(events(sid)) == 1 and len(logs()) == 1
    # another RM's listing: out of scope
    r = client.post(f"/api/cp/admin/submissions/{sid}/status", json={"status": "Submitted"}, headers=bearer("rm2@openhouse.in"))
    assert (r.status_code, r.get_json()) == (404, {"error": "Not found or out of scope"})


def test_reassigns_write_as_cp():
    g = graph()
    sid, mgr, rm2, admin_cp, cp = g["sub"]["id"], g["mgr"], g["rm2"], g["admin"], g["cp"]
    # the listing's RM (submissions.listing_rm_id), by the RM's manager
    before = row("submissions", sid)
    r = client.patch(f"/api/cp/admin/submissions/{sid}/listing-rm", json={"target_rm_id": rm2["id"]}, headers=bearer("mgr@openhouse.in"))
    assert r.status_code == 200 and r.get_json() == {"ok": True, "submission_id": sid, "listing_rm_id": rm2["id"], "listing_rm_name": "Rm Two",
                                                     "society_mapping_updated": False}, r.get_json()
    after = row("submissions", sid)
    assert changed(before, after) == {"listing_rm_id", "updated_at"} and after["listing_rm_id"] == rm2["id"]
    assert events(sid) == [{"submission_id": sid, "actor_cp_id": None, "actor_rm_id": mgr["id"], "kind": "system", "from_status": None,
                            "to_status": None, "text": "Listing RM override set to Rm Two"}]
    assert logs() == [{"actor_id": mgr["id"], "actor_type": "manager", "actor_phone": "+91 9000000001", "action": "listing_rm_set",
                       "category": "submission", "dashboard": "CP Inventory", "entity_uid": "OHLNC0001", "entity_type": "submission",
                       "entity_id": sid, "details": {"target_rm_id": rm2["id"], "target_rm_name": "Rm Two", "society_mapping_updated": False}}]
    # the partner's own RM (channel_partners.rm_id), by an admin
    before = row("channel_partners", cp["id"])
    r = client.patch(f"/api/cp/admin/channel-partners/{cp['id']}/rm", json={"rm_id": rm2["id"]}, headers=bearer("admin@openhouse.in"))
    assert r.status_code == 200 and r.get_json() == {"ok": True, "rm_id": rm2["id"]}, r.get_json()
    after = row("channel_partners", cp["id"])
    assert changed(before, after) == {"rm_id"} and after["rm_id"] == rm2["id"]
    assert logs()[1:] == [{"actor_id": admin_cp["id"], "actor_type": "admin", "actor_phone": "9000000004", "action": "cp_rm_changed",
                           "category": "cp_rm", "dashboard": "CP Inventory", "entity_uid": "CP0001", "entity_type": "channel_partner",
                           "entity_id": cp["id"], "details": {"new_rm_id": rm2["id"]}}]
    # a plain RM may not reassign (CP: admin or manager only)
    r = client.patch(f"/api/cp/admin/submissions/{sid}/listing-rm", json={"target_rm_id": None}, headers=bearer("rm2@openhouse.in"))
    assert (r.status_code, r.get_json()) == (403, {"error": "Admin or Manager only"})


def board_seed(g):
    """One flat for each board-load sync that it WOULD change: a visit done in Forms, a tower fixed in Forms, a new cp_status."""
    cp_id = g["cp"]["id"]
    s2 = seed("cp", "submissions", cp_id=cp_id, society_name="Palm Grove", status="Visit Scheduled", public_id="OHLNC0002", city="Noida")
    s3 = seed("cp", "submissions", cp_id=cp_id, society_name="Palm Grove", status="Submitted", public_id="OHLNC0003", city="Noida",
              forms_uid="U3", tower="A")
    s4 = seed("cp", "submissions", cp_id=cp_id, society_name="Palm Grove", status="Submitted", public_id="OHLNC0004", city="Noida")
    seed("props", "properties", uid="U2", lead_id="OHLNC0002", visit_submitted_at=datetime(2026, 12, 20, tzinfo=timezone.utc))
    seed("props", "properties", uid="U3", tower_no="B")
    seed("props", "properties", uid="U4", lead_id="OHLNC0004")
    one("props", "UPDATE cp_inventory_status SET valid_cp_id = TRUE, cp_status = 'Offer', supply_status = '' WHERE uid = 'U4' RETURNING uid")
    one("props", "UPDATE cp_inventory_status SET valid_cp_id = FALSE WHERE uid = 'U2' RETURNING uid")  # leave s2 to its own sync
    return s2["id"], s3["id"], s4["id"]


def test_board_load_writes_nothing_while_switched_off():
    """Review Focus 4: the board load runs CP's three syncs only when their switches are on."""
    g = graph()
    s2, s3, s4 = board_seed(g)
    admin_h = bearer("admin@openhouse.in")
    with switches():
        before = snapshot()
        r = client.get("/api/cp/admin/submissions", headers=admin_h)
        assert r.status_code == 200 and r.get_json()["counts"]["Total"] == 4, r.get_json()
        assert client.get("/api/cp/admin/submissions?all=true", headers=admin_h).status_code == 200
        assert snapshot() == before, "a board load wrote with the sync switches off"
        with recorders() as calls:
            assert client.get("/api/cp/admin/submissions", headers=admin_h).status_code == 200
        assert calls == []
    # switched on: each runs, in CP's order; a load-more (skip_counts) runs none, as in CP
    with switches(on=SYNCS), recorders() as calls:
        assert client.get("/api/cp/admin/submissions", headers=admin_h).status_code == 200
        assert calls == list(SYNC_FUNCS), calls
        assert client.get("/api/cp/admin/submissions?skip_counts=true&status=Submitted", headers=admin_h).status_code == 200
        assert calls == list(SYNC_FUNCS), calls
    with switches(on=["cp_unit_details_sync"]), recorders() as calls:
        client.get("/api/cp/admin/submissions", headers=admin_h)
        assert calls == ["_sync_unit_details_from_properties"], calls
    # and the seed above is one the real syncs do change (so "nothing written" above means something)
    with switches(on=SYNCS):
        assert client.get("/api/cp/admin/submissions", headers=admin_h).status_code == 200
    assert row("submissions", s2)["status"] == "Visit Completed"
    assert row("submissions", s3)["tower"] == "B"
    assert row("submissions", s4)["status"] == "Offer"


def test_viewer_edit_kept_as_cp():
    """CP parity, a KNOWN CP BUG kept on purpose (user, 28 Dec: copy as is, list for later): PATCH /admin/submissions/<id>
    has no require_acting_staff, so a viewer can edit a submission in their city. Fix it in CP's bug list, not here."""
    g = graph()
    sid = g["sub"]["id"]
    r = client.patch(f"/api/cp/admin/submissions/{sid}", json={"tower": "T9"}, headers=bearer("viewer@openhouse.in"))
    assert r.status_code == 200 and r.get_json() == {"ok": True, "updated_fields": ["tower"]}, r.get_json()
    assert row("submissions", sid)["tower"] == "T9"
    assert [e["kind"] for e in events(sid)] == ["comment"] and events(sid)[0]["text"] == "Edited: tower→T9"
    assert [(x["action"], x["actor_type"], x["actor_id"]) for x in logs()] == [("submission_edited", "viewer", g["viewer"]["id"])]
    # the other writes are closed to viewers, as in CP
    r = client.post(f"/api/cp/admin/submissions/{sid}/status", json={"status": "Hold"}, headers=bearer("viewer@openhouse.in"))
    assert (r.status_code, r.get_json()) == (403, {"error": "Viewers have read-only access"})


def test_counter_offer_rm_500_kept_as_cp():
    """CP parity, a KNOWN CP BUG kept on purpose: counter-offer reads g.user["cp_id"], which an RM's session lacks, so CP
    answers 500 (and writes nothing). An admin's works."""
    g = graph()
    sid = g["sub"]["id"]
    one("cp", "UPDATE submissions SET status = 'Visit Completed' WHERE id = %s RETURNING id", (sid,))
    app.logger.disabled = True  # (the KeyError's traceback)
    try:
        r = client.post(f"/api/cp/admin/submissions/{sid}/counter-offer", json={"price_lakhs": 95}, headers=bearer("mgr@openhouse.in"))
    finally:
        app.logger.disabled = False
    assert (r.status_code, r.get_json()) == (500, {"error": "Internal server error"})
    assert row("submissions", sid)["status"] == "Visit Completed" and events(sid) == [] and logs() == []
    r = client.post(f"/api/cp/admin/submissions/{sid}/counter-offer", json={"price_lakhs": 95}, headers=bearer("admin@openhouse.in"))
    assert r.status_code == 200 and r.get_json() == {"ok": True, "counter_offer_price": 9500000, "new_status": "Offer"}, r.get_json()
    after = row("submissions", sid)
    assert (after["status"], after["counter_offer_price"], after["counter_offer_status"], after["counter_offer_by"]) == \
        ("Offer", 9500000, "pending", g["admin"]["id"])
    assert [(e["kind"], e["to_status"]) for e in events(sid)] == [("counter_offer", None), ("status_change", "Offer")]
    assert [x["action"] for x in logs()] == ["counter_offer_sent"]


def test_view_as_cp_switched_off():
    """POST /admin/impersonate-cp/<id> ("View as CP") mints a partner token: 503 and no log row until CP_PARTNER_API=1."""
    g = graph()
    path = f"/api/cp/admin/impersonate-cp/{g['cp']['id']}"
    r = client.post(path, headers=bearer("admin@openhouse.in"))
    assert (r.status_code, r.get_json()) == (503, {"error": "switched off until the partners' app moves"})
    assert logs() == []
    assert client.post(path, headers=bearer("rm@openhouse.in")).status_code == 503  # off for everyone
    with patch.object(Config, "CP_PARTNER_API", True):
        r = client.post(path, headers=bearer("admin@openhouse.in"))
        assert r.status_code == 200 and r.get_json()["token"], r.get_json()
        assert client.post(path, headers=bearer("rm@openhouse.in")).get_json() == {"error": "Only admins can view as a CP"}
    assert [(x["action"], x["entity_uid"]) for x in logs()] == [("cp_impersonation_started", "CP0001")]


def test_media_upload_needs_cloudinary():
    """The upload proxy answers as CP does with Cloudinary unset (throwaway): no HTTP call."""
    graph()
    r = client.post("/api/cp/media/upload", headers=bearer("rm@openhouse.in"))
    assert (r.status_code, r.get_json()) == (503, {"error": "Cloudinary not configured"})


if __name__ == "__main__":
    test_status_change_writes_as_cp()
    test_reassigns_write_as_cp()
    test_board_load_writes_nothing_while_switched_off()
    test_viewer_edit_kept_as_cp()
    test_counter_offer_rm_500_kept_as_cp()
    test_view_as_cp_switched_off()
    test_media_upload_needs_cloudinary()
    print("ok")
