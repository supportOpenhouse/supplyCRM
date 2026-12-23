"""Self-check for the CP mirror (services/cp_mirror.py) on the throwaway DB.
Run: python -m backend.tests.test_cp_mirror"""
from backend.services import cp_mirror
from backend.tests import throwaway
from backend.tests.throwaway import one, seed

throwaway.use()


def setup(sub_status="Visit Completed", reason=None, lead_id="OHLGC0001", subs=1, deleted=False):
    throwaway.use(); throwaway.reset()
    seed("props", "properties", uid="F1", city="Gurgaon", lead_id=lead_id, status_override="Negotiation", status_override_at="2026-12-20 10:00")
    cp = seed("cp", "channel_partners", cp_code="C1", name="CP", phone="9999999999")["id"]
    return [seed("cp", "submissions", public_id=f"{lead_id}-{i}" if i else lead_id, forms_uid="F1", status=sub_status, status_reason=reason, cp_id=cp,
                 society_name="S", deleted_at="2026-12-01" if deleted else None)["id"] for i in range(subs)]


def cis(**cols):
    conn = throwaway._connect("props")
    with conn, conn.cursor() as cur:
        cur.execute("UPDATE cp_inventory_status SET " + ", ".join(f"{k} = %s" for k in cols) + " WHERE uid = 'F1'", list(cols.values()))
    conn.close()


def sub(sid):
    return one("cp", "SELECT status, status_reason FROM submissions WHERE id = %s", (sid,))


def events():
    return one("cp", "SELECT count(*) n FROM submission_events")["n"]


def test_updates_with_one_event():
    [sid] = setup()
    assert one("props", "SELECT valid_cp_id, cp_status FROM cp_inventory_status WHERE uid = 'F1'") == {"valid_cp_id": True, "cp_status": "Offer"}
    assert cp_mirror.sync("F1") == "updated"
    assert sub(sid) == {"status": "Offer", "status_reason": "Negotiation"} and events() == 1
    assert cp_mirror.sync("F1") == "same" and events() == 1


def test_keeps_visit_cancelled():
    [sid] = setup("Visit Cancelled", reason="Negotiation")
    assert cp_mirror.sync("F1") == "kept_cancelled"
    assert sub(sid) == {"status": "Visit Cancelled", "status_reason": "Negotiation"} and events() == 0
    cis(supply_status="Followup")                     # CP still mirrors the reason on a cancelled card; the stage stays
    assert cp_mirror.sync("F1") == "kept_cancelled"
    assert sub(sid) == {"status": "Visit Cancelled", "status_reason": "Followup"} and events() == 0


def test_no_cp():
    setup(lead_id="OHLND0001")                        # a Direct lead id: valid_cp_id is false
    assert cp_mirror.sync("F1") == "no_cp"
    setup()
    assert cp_mirror.sync("NOPE") == "no_cp"
    setup(deleted=True)                               # CP's sync skips deleted cards
    assert cp_mirror.sync("F1") == "no_cp" and events() == 0


def test_reason_rules():
    [sid] = setup("Offer", reason="Followup")
    cis(supply_status="")                             # no stage change, blank source: never cleared
    assert cp_mirror.sync("F1") == "same" and sub(sid)["status_reason"] == "Followup"
    cis(cp_status="Rejected", supply_status="")       # stage change, blank source: cleared to NULL
    assert cp_mirror.sync("F1") == "updated" and sub(sid) == {"status": "Rejected", "status_reason": None} and events() == 1
    cis(cp_status="", supply_status="")               # blank stage: status left alone
    assert cp_mirror.sync("F1") == "same"
    cis(cp_status="Nonsense", supply_status="X")      # unrecognised stage ignored, reason still mirrored
    assert cp_mirror.sync("F1") == "updated" and sub(sid) == {"status": "Rejected", "status_reason": "X"} and events() == 1
    cis(cp_status="Duplicate Rejected", supply_status="X")   # CP's alias of Rejected
    assert cp_mirror.sync("F1") == "same"


def test_only_the_card_cp_matches():
    a, b = setup(subs=2, sub_status="Rejected")       # b: same forms_uid, another public_id (a duplicate CP left at Rejected)
    assert cp_mirror.sync("F1") == "updated"
    assert sub(a) == {"status": "Offer", "status_reason": "Negotiation"} and sub(b) == {"status": "Rejected", "status_reason": None} and events() == 1


def test_card_moved_meanwhile_is_left_alone():
    [sid] = setup()
    real = cp_mirror._read
    def read(get, q, params):
        rows = real(get, q, params)
        if "FROM submissions" in q:
            conn = throwaway._connect("cp")
            with conn, conn.cursor() as cur:
                cur.execute("UPDATE submissions SET status = 'Price Rejected' WHERE id = %s", (sid,))
            conn.close()
        return rows
    cp_mirror._read = read
    try:
        assert cp_mirror.sync("F1") == "same"
    finally:
        cp_mirror._read = real
    assert sub(sid) == {"status": "Price Rejected", "status_reason": None} and events() == 0


def test_never_raises():
    setup()
    real = cp_mirror.get_props_conn
    cp_mirror.get_props_conn = lambda: 1 / 0
    try:
        assert cp_mirror.sync("F1") == "error"
    finally:
        cp_mirror.get_props_conn = real


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("ok")
