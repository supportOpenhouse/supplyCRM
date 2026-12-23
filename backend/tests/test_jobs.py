"""Self-check for the jobs runner and send switches. Run: python -m backend.tests.test_jobs"""
import os

from backend import jobs, senders

ran = []


def ok():
    ran.append("ok")
    return {"n": 1}


def boom():
    raise RuntimeError("boom")


def env(**kw):
    for k in [k for k in os.environ if k.startswith(("JOB_", "SEND_", "TEST_"))]:
        del os.environ[k]
    os.environ.update(kw)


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

if __name__ == "__main__":
    print("ok")
