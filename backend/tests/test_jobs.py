"""Self-check for the jobs runner and send switches. Run: python -m backend.tests.test_jobs"""
import io
import os
from contextlib import redirect_stdout
from unittest.mock import patch

from backend import config, jobs, senders, switches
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
    print("ok")
