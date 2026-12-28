"""Self-check for the jobs runner and send switches. Run: python -m backend.tests.test_jobs"""
import io
import logging
import os
from contextlib import contextmanager, redirect_stdout
from unittest import mock
from unittest.mock import patch

from backend import config, jobs, senders, switches
from backend.cp import jobs as cp_jobs
from backend.cp.routes import admin as cp_admin
from backend.direct import jobs as direct_jobs
from backend.tests import throwaway

ran = []
REAL_BACKFILL = direct_jobs.backfill_locality   # the recorders below replace it


def ok():
    ran.append("ok")
    return {"n": 1}


def boom():
    raise RuntimeError("boom")


def env(**kw):
    for k in [k for k in os.environ if k.startswith(("JOB_", "SEND_", "TEST_"))]:
        del os.environ[k]
    os.environ.update(kw)


REAL_JOBS = jobs.JOBS
jobs.JOBS = {"a": boom, "b": ok}

# off by default
env()
assert not jobs.enabled("a") and not jobs.enabled("b")
assert jobs.main([]) == 1 and ran == []  # nothing enabled = loud failure, not a green cron
assert senders.route("whatsapp", "9999999999", "OHGX1") is None and not senders.allowed("whatsapp")

# JOB_X=1 enables; one failing job doesn't stop the next, exit non-zero
env(JOB_A="1", JOB_B="1")
assert jobs.enabled("a")
assert jobs.main([]) == 1 and ran == ["ok"]

# named job: runs only that one; disabled or unknown refuses
ran.clear()
env(JOB_B="1")
assert jobs.main(["b"]) == 0 and ran == ["ok"]
ran.clear()
assert jobs.main(["a"]) != 0 and ran == []
assert jobs.main(["nope"]) != 0

# senders
env(SEND_WHATSAPP="1", TEST_WHATSAPP_TO="1111111111")
assert senders.route("whatsapp", "9999999999", "OHGX1") == "9999999999"
assert senders.route("whatsapp", "9999999999", "OHGC1001") == "1111111111"
assert senders.route("whatsapp", "9999999999", "OHGD1818") == "1111111111"
assert senders.route("gmail", "x@y.in", "OHGX1") is None
assert senders.route("whatsapp", "9", " ohgc1001 ") == "1111111111"
assert senders.route("whatsapp", "9", None) == "9" and senders.route("whatsapp", "", "OHGX1") is None
env(SEND_GMAIL="1")
assert senders.route("gmail", "x@y.in", "OHGC1001") is None  # test UID, no TEST_GMAIL_TO: never the real one
try:
    senders.route("sms", "1", "U")
    raise SystemExit("unknown channel should raise")
except ValueError:
    pass

# ── Direct's five jobs: recorders only, never the real bodies ──
ORDER = ["supply_sync", "assign_missing", "backfill_locality", "ai_call_push", "meeting_calls"]
SWITCHES = {f"JOB_DIRECT_{n.upper()}": "1" for n in ORDER}
jobs.JOBS = REAL_JOBS
assert jobs.enabled is switches.enabled
assert [n for n in jobs.JOBS if n.startswith("direct_")] == [f"direct_{n}" for n in ORDER]


# no Meetings DB configured = a quiet skip, as in Direct (its get_meetings_conn returns None). Returns before any connection.
with patch.object(config, "MEETINGS_DATABASE_URL", ""):
    assert direct_jobs.meeting_calls() == 0


def record(name, rc=0, crash=False):
    def job():
        ran.append(name)
        if crash:
            raise RuntimeError("boom")
        return rc
    return job


def patch(**over):
    ran.clear()
    for n in ORDER:
        setattr(direct_jobs, n, record(n, **over.get(n, {})))


# test_direct_group_order
patch()
env(**SWITCHES)
assert jobs.main(["direct"]) == 0 and ran == ORDER

# test_direct_switch_off
for off in ORDER:
    patch()
    env(**{k: v for k, v in SWITCHES.items() if k != f"JOB_DIRECT_{off.upper()}"})
    assert jobs.main(["direct"]) == 0 and ran == [n for n in ORDER if n != off]
    patch()
    assert jobs.main([f"direct_{off}"]) == 2 and ran == []

# test_direct_isolation: a crash, or a non-zero return as in Direct's run_all_crons
for bad in ({"crash": True}, {"rc": 2}):
    patch(assign_missing=bad)
    env(**SWITCHES)
    assert jobs.main(["direct"]) == 1 and ran == ORDER
    patch(assign_missing=bad)
    assert jobs.main(["direct_assign_missing"]) == 1 and ran == ["assign_missing"]

# test_direct_none_enabled
patch()
env()
assert jobs.main(["direct"]) == 0 and ran == []

# the price-checks cron (no argument) never runs a Direct job, even with the switches set
patch()
jobs.JOBS = {**REAL_JOBS, "price_checks": record("price_checks"), "reminders": record("reminders")}
env(JOB_PRICE_CHECKS="1", **SWITCHES)
assert jobs.main([]) == 0 and ran == ["price_checks"]
patch()
env(**SWITCHES)
assert jobs.main([]) == 1 and ran == []


# ── CP's three syncs: recorders first, the real functions at the bottom ──
CP = ["visit_completed_sync", "unit_details_sync", "status_sync"]   # the board load's order
CP_SWITCHES = {f"JOB_CP_{n.upper()}": "1" for n in CP}
assert [n for n in jobs.JOBS if n.startswith("cp_")] == [f"cp_{n}" for n in CP]


def cp_patched(crash=None):
    ran.clear()
    return mock.patch.multiple(cp_jobs, **{n: record(n, crash=n == crash) for n in CP})


# test_cp_group_order (and only CP's jobs, with every other switch on too)
with cp_patched():
    env(**CP_SWITCHES, JOB_PRICE_CHECKS="1", **SWITCHES)
    assert jobs.main(["cp"]) == 0 and ran == CP, ran

# test_cp_switch_off
for off in CP:
    with cp_patched():
        env(**{k: v for k, v in CP_SWITCHES.items() if k != f"JOB_CP_{off.upper()}"})
        assert jobs.main(["cp"]) == 0 and ran == [n for n in CP if n != off]
        ran.clear()
        assert jobs.main([f"cp_{off}"]) == 2 and ran == []

# test_cp_isolation
with cp_patched(crash="unit_details_sync"):
    env(**CP_SWITCHES)
    assert jobs.main(["cp"]) == 1 and ran == CP

# test_cp_none_enabled
with cp_patched():
    env()
    out = io.StringIO()
    with redirect_stdout(out):
        assert jobs.main(["cp"]) == 0
    assert ran == [] and out.getvalue().strip() == "no job enabled (set JOB_<NAME>=1), nothing run", out.getvalue()

# neither the price-checks cron (no argument) nor the direct group runs a CP job
with cp_patched():
    patch()
    env(JOB_PRICE_CHECKS="1", **CP_SWITCHES, **SWITCHES)
    assert jobs.main([]) == 0 and ran == ["price_checks"]
    ran.clear()
    assert jobs.main(["direct"]) == 0 and ran == ORDER
    patch()
    env(**CP_SWITCHES)
    assert jobs.main([]) == 1 and ran == []


def test_cp_syncs_real():
    """The three copied functions through the jobs on the throwaway DBs; the Direct DB is not needed."""
    from backend.tests.test_cp_writes import board_seed, row
    throwaway.use()
    throwaway.no_http()
    throwaway.reset()
    partner = throwaway.seed("cp", "channel_partners", cp_code="CP0001", name="Partner", phone="9000000005")
    s2, s3, s4 = board_seed({"cp": partner})
    env(**CP_SWITCHES)

    def no_direct():
        raise AssertionError("a CP sync used the Direct DB")

    out = io.StringIO()
    with mock.patch.object(cp_admin, "get_inv_conn", no_direct), redirect_stdout(out), capture_logs() as logged:
        assert jobs.main(["cp"]) == 0, out.getvalue()
    assert out.getvalue().split() == ["cp_visit_completed_sync:", "done", "cp_unit_details_sync:", "done", "cp_status_sync:", "done"], out.getvalue()
    for tag in ("visit_completed", "unit_details", "cp_status"):
        assert f"[cron_sync_{tag}] done — updated 1 submission(s)" in logged.getvalue(), logged.getvalue()
    assert row("submissions", s2)["status"] == "Visit Completed"
    assert row("submissions", s3)["tower"] == "B"
    assert row("submissions", s4)["status"] == "Offer"

    # CP's functions swallow their errors and return 0: the job must still fail, and the other two still run
    def down():
        raise RuntimeError("cp db down")

    for name, args in (("cp_status_sync", ["cp_status_sync"]), ("cp_unit_details_sync", ["cp"])):
        out = io.StringIO()
        with mock.patch.object(cp_admin, "get_app_conn", down), redirect_stdout(out), capture_logs():
            assert jobs.main(args) == 1
        assert f"{name}: FAILED" in out.getvalue(), out.getvalue()
    # CP returns 0 without a Properties DB: a cron set up without it must not look green
    out = io.StringIO()
    with mock.patch.object(config, "PROPERTIES_DB_URL", ""), redirect_stdout(out):
        assert jobs.main(["cp"]) == 1
    assert out.getvalue().count("FAILED") == 3, out.getvalue()
    throwaway.reset()


@contextmanager
def capture_logs():
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    try:
        yield buf
    finally:
        root.removeHandler(handler)
        root.setLevel(level)


def test_direct_backfill_locality_real():
    """The real body, on the throwaway DBs through our pools: master_societies' locality is written onto inventory."""
    throwaway.use()
    throwaway.no_http()
    throwaway.reset()
    throwaway.seed("props", "master_societies", society_name=" Palm Grove ", locality="Sector 50", city="Noida")
    throwaway.seed("direct", "inventory", oh_id="OHLND0001", city="Noida", society="palm grove", locality="Old", listing_link="https://x/1")
    throwaway.seed("direct", "inventory", oh_id="OHLND0002", city="Noida", society="Elsewhere", locality="Keep", listing_link="https://x/2")
    for want in (1, 0):   # the second run finds nothing left to change
        out = io.StringIO()
        with redirect_stdout(out):
            assert REAL_BACKFILL() == 0
        assert f"inventory rows that would change: {want}" in out.getvalue() and f"updated {want} inventory rows" in out.getvalue(), out.getvalue()
    got = throwaway.one("direct", "SELECT string_agg(oh_id || '=' || locality, ',' ORDER BY oh_id) AS s FROM inventory")["s"]
    assert got == "OHLND0001=Sector 50,OHLND0002=Keep", got
    throwaway.reset()


if __name__ == "__main__":
    test_direct_backfill_locality_real()
    test_cp_syncs_real()
    print("ok")
