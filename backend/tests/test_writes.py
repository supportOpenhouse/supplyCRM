"""Self-check for writes.update (throwaway DB). Run: python -m backend.tests.test_writes"""
from backend import writes
from backend.tests import throwaway
from backend.tests.throwaway import one, seed


def row(uid):
    return one("props", "SELECT * FROM properties WHERE uid = %s", (uid,))


def count_logs(uid):
    return one("props", "SELECT count(*) AS n FROM activity_logs WHERE uid = %s", (uid,))["n"]


def raises(exc, fn):
    try:
        fn()
    except exc as e:
        return e
    raise AssertionError(f"{exc.__name__} not raised")


def test_only_changed_columns():
    throwaway.use(); throwaway.reset()
    seed("props", "properties", uid="U1", city="Noida", cp_name="X")
    out = writes.update("props", "properties", {"uid": "U1"}, {"cp_name": "Y"}, guard=None, logs=[])
    assert row("U1")["city"] == "Noida" and row("U1")["cp_name"] == "Y"
    assert out == {"uid": "U1", "cp_name": "Y"}, out


def test_guard_refuses_and_nothing_written():
    seed("props", "properties", uid="U2", token_request_email_sent=False)
    e = raises(writes.Refused, lambda: writes.update(
        "props", "properties", {"uid": "U2"}, {"token_approval": "approved"},
        guard_cols=("token_request_email_sent",), guard=lambda r: None if r["token_request_email_sent"] else "Token mail not sent",
        logs=[writes.props_log("U2", "token_approved", "token_approval", "a@x", "A", {})]))
    assert str(e) == "Token mail not sent"
    assert row("U2")["token_approval"] is None and count_logs("U2") == 0


def test_log_written_and_created_at_is_ist_default():
    seed("props", "properties", uid="U3")
    writes.update("props", "properties", {"uid": "U3"}, {"cp_name": "Z"}, guard=None,
                  logs=[writes.props_log("U3", "edit", "edit", "a@x", "A", {"k": 1})])
    log = one("props", "SELECT *, abs(extract(epoch FROM created_at - (now() AT TIME ZONE 'Asia/Kolkata'))) AS gap FROM activity_logs WHERE uid = 'U3'")
    assert log["details"] == {"k": 1} and log["dashboard"] == "Supply CRM" and log["actor_name"] == "A", log
    assert log["gap"] < 60, log["gap"]


def test_bad_log_rolls_back_update():
    seed("props", "properties", uid="U4", cp_name="A")
    bad = lambda cur, saved=None: cur.execute("INSERT INTO activity_logs (uid, nope) VALUES (%s, 1)", ("U4",))
    try:
        writes.update("props", "properties", {"uid": "U4"}, {"cp_name": "B"}, guard=None, logs=[bad])
    except Exception:
        pass
    else:
        raise AssertionError("bad log did not fail")
    assert row("U4")["cp_name"] == "A"


def test_no_row_and_bad_input():
    raises(LookupError, lambda: writes.update("props", "properties", {"uid": "nope"}, {"cp_name": "B"}, guard=None,
                                              logs=[writes.props_log("nope", "a", "b", "e", "n", {})]))
    assert count_logs("nope") == 0
    raises(ValueError, lambda: writes.update("nope", "properties", {"uid": "U1"}, {"cp_name": "B"}, guard=None, logs=[]))
    raises(ValueError, lambda: writes.update("props", "properties", {"uid": "U1"}, {}, guard=None, logs=[]))


def test_multi_key_and_direct():
    seed("props", "properties", uid="U5", city="Noida", cp_name="A")
    raises(LookupError, lambda: writes.update("props", "properties", {"uid": "U5", "city": "Delhi"}, {"cp_name": "B"}, guard=None, logs=[]))
    u = seed("direct", "users", email="w@x.in", role="rm", name="Old")
    writes.update("direct", "users", {"id": u["id"]}, {"name": "New"}, guard=None,
                  logs=[writes.direct_log(str(u["id"]), "renamed", None, "a@x", {"to": "New"}, entity_type="user")])
    assert one("direct", "SELECT name, role FROM users WHERE id = %s", (u["id"],)) == {"name": "New", "role": "rm"}
    log = one("direct", "SELECT * FROM activity_log WHERE entity_id = %s", (str(u["id"]),))
    assert log["entity_type"] == "user" and log["action"] == "renamed" and log["metadata"] == {"to": "New"}


def test_many_rows_refused():
    seed("props", "properties", uid="M1", city="Zed", cp_name="A")
    seed("props", "properties", uid="M2", city="Zed", cp_name="A")
    e = raises(ValueError, lambda: writes.update("props", "properties", {"city": "Zed"}, {"cp_name": "B"}, guard=None, logs=[]))
    assert "2 rows" in str(e)
    assert row("M1")["cp_name"] == "A" and row("M2")["cp_name"] == "A"


def test_empty_refusal_text_refuses():
    seed("props", "properties", uid="E1", cp_name="A")
    raises(writes.Refused, lambda: writes.update("props", "properties", {"uid": "E1"}, {"cp_name": "B"}, guard=lambda r: "", logs=[]))
    assert row("E1")["cp_name"] == "A"


def test_trigger_write_rolls_back():
    seed("props", "properties", uid="T1")
    before = one("props", "SELECT * FROM cp_inventory_status WHERE uid = 'T1'")
    assert before is not None
    bad = lambda cur, saved=None: cur.execute("INSERT INTO activity_logs (uid, nope) VALUES ('T1', 1)")
    try:
        writes.update("props", "properties", {"uid": "T1"}, {"is_dead": True}, guard=None, logs=[bad])
    except Exception:
        pass
    else:
        raise AssertionError("bad log did not fail")
    assert row("T1")["is_dead"] is not True
    assert one("props", "SELECT * FROM cp_inventory_status WHERE uid = 'T1'") == before
    writes.update("props", "properties", {"uid": "T1"}, {"is_dead": True}, guard=None, logs=[])
    assert one("props", "SELECT supply_status FROM cp_inventory_status WHERE uid = 'T1'") != {k: before[k] for k in ("supply_status",)}, "trigger should fire on success"


def test_changes_shape():
    assert writes.changes_shape({"a": 1, "b": 2, "c": None}, {"a": 1, "b": 3, "c": "x"}) == {"b": {"old": 2, "new": 3}, "c": {"old": None, "new": "x"}}
    assert writes.changes_shape({"a": 1}, {"a": 1}) == {}


def count_changes():
    return one("direct", "SELECT count(*) AS n FROM supplycrm_changes")["n"]


def test_change_recorded_only_after_commit():
    seed("props", "properties", uid="C1", cp_name="A")
    n = count_changes()
    raises(writes.Refused, lambda: writes.update("props", "properties", {"uid": "C1"}, {"cp_name": "B"}, guard=lambda r: "no", logs=[], change=("F", "C1")))
    raises(LookupError, lambda: writes.update("props", "properties", {"uid": "nope"}, {"cp_name": "B"}, guard=None, logs=[], change=("F", "nope")))
    bad = lambda cur, saved=None: cur.execute("INSERT INTO activity_logs (uid, nope) VALUES ('C1', 1)")
    try:
        writes.update("props", "properties", {"uid": "C1"}, {"cp_name": "B"}, guard=None, logs=[bad], change=("F", "C1"))
    except Exception:
        pass
    else:
        raise AssertionError("bad log did not fail")
    assert count_changes() == n
    writes.update("props", "properties", {"uid": "C1"}, {"cp_name": "B"}, guard=None, logs=[], change=("F", "C1"))
    assert count_changes() == n + 1
    assert one("direct", "SELECT kind, ref FROM supplycrm_changes ORDER BY id DESC LIMIT 1") == {"kind": "F", "ref": "C1"}
    writes.update("props", "properties", {"uid": "C1"}, {"cp_name": "C"}, guard=None, logs=[])
    assert count_changes() == n + 1                                       # no change= → nothing recorded


def test_failed_change_note_still_returns_the_saved_row():
    seed("props", "properties", uid="C2", cp_name="A")
    real = writes.record_change
    writes.record_change = lambda kind, ref: 1 / 0
    try:
        out = writes.update("props", "properties", {"uid": "C2"}, {"cp_name": "B"}, guard=None, logs=[], change=("F", "C2"))
    finally:
        writes.record_change = real
    assert out == {"uid": "C2", "cp_name": "B"} and row("C2")["cp_name"] == "B"


def cp_sub(public_id):
    cp = seed("cp", "channel_partners", cp_code="C" + public_id, name="CP", phone=public_id)["id"]
    return seed("cp", "submissions", public_id=public_id, status="Visit Completed", cp_id=cp, society_name="S")["id"]


def test_cp_write_with_event():
    s = cp_sub("P1")
    out = writes.update("cp", "submissions", {"id": s}, {"status": "Offer"}, guard=None,
                        logs=[writes.cp_event(s, "status_change", "Visit Completed", "Offer", "synced", None, None)])
    assert out == {"id": s, "status": "Offer"}, out
    ev = one("cp", "SELECT * FROM submission_events WHERE submission_id = %s", (s,))
    assert (ev["kind"], ev["from_status"], ev["to_status"], ev["text"], ev["actor_cp_id"], ev["actor_rm_id"]) == \
        ("status_change", "Visit Completed", "Offer", "synced", None, None), ev
    assert ev["created_at"] is not None


def test_cp_bad_event_rolls_back_status():
    s = cp_sub("P2")
    bad = lambda cur, saved=None: cur.execute("INSERT INTO submission_events (submission_id, nope) VALUES (%s, 1)", (s,))
    try:
        writes.update("cp", "submissions", {"id": s}, {"status": "Offer"}, guard=None, logs=[bad])
    except Exception:
        pass
    else:
        raise AssertionError("bad event did not fail")
    assert one("cp", "SELECT status FROM submissions WHERE id = %s", (s,))["status"] == "Visit Completed"


def test_cp_write_conn_needs_url():
    from backend import config
    real = config.CP_WRITE_DB_URL
    config.CP_WRITE_DB_URL = ""
    try:
        raises(RuntimeError, throwaway._ORIGINAL["get_cp_write_conn"])
    finally:
        config.CP_WRITE_DB_URL = real


if __name__ == "__main__":
    test_only_changed_columns()
    test_guard_refuses_and_nothing_written()
    test_log_written_and_created_at_is_ist_default()
    test_bad_log_rolls_back_update()
    test_no_row_and_bad_input()
    test_multi_key_and_direct()
    test_many_rows_refused()
    test_empty_refusal_text_refuses()
    test_trigger_write_rolls_back()
    test_changes_shape()
    test_cp_write_with_event()
    test_cp_bad_event_rolls_back_status()
    test_cp_write_conn_needs_url()
    test_change_recorded_only_after_commit()
    test_failed_change_note_still_returns_the_saved_row()
    print("ok")
