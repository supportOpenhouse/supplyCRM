"""Self-check for the background refresh. Run: python -m backend.tests.test_cached"""
import logging
import threading
import time

from backend.cached import Cached


def wait(cond):
    end = time.time() + 2
    while not cond():
        assert time.time() < end, "timed out"
        time.sleep(0.005)


def test():
    loads, gate = [], threading.Event()
    gate.set()

    def load():
        gate.wait(2)
        loads.append(1)
        return [len(loads)]
    c = Cached(load, minutes=1)
    age = lambda s: setattr(c, "_at", time.time() - s)
    assert c.get() == [1] and c.get() == [1] and len(loads) == 1          # loaded once, then kept
    # Past its time: the old value comes back at once, however many ask, and one refresh runs.
    age(61); gate.clear()
    t = time.time()
    assert [c.get() for _ in range(5)] == [[1]] * 5 and time.time() - t < 0.5
    gate.set(); wait(lambda: c._value == [2]); time.sleep(0.05)
    assert len(loads) == 2 and c.get() == [2]
    age(181)
    assert c.get() == [3]                                                  # far too old: wait for a fresh one
    # A failed refresh keeps the old value until it is too old, then says so.
    c._load = lambda: 1 / 0
    age(61); logging.disable(logging.CRITICAL)
    assert c.get() == [3]; time.sleep(0.05); assert c.get() == [3]
    age(181)
    try:
        c.get(); raise SystemExit("should have failed")
    except ZeroDivisionError:
        pass
    # replace() never undoes a newer refresh.
    old = c._value; c._load = lambda: ["new"]; c.refresh(); c.replace(old, ["stale"])
    assert c._value == ["new"]
    c.replace(c._value, ["merged"]); assert c._value == ["merged"]
    # People arriving together on an empty cache share one load.
    n = []
    d = Cached(lambda: (time.sleep(0.05), n.append(1)) and "v", minutes=1)
    ts = [threading.Thread(target=d.get) for _ in range(6)]
    [x.start() for x in ts]; [x.join() for x in ts]
    assert len(n) == 1 and d.get() == "v"
    # keep_warm loads by itself, again after each `minutes`, and keeps going after a failed load.
    w, fail = [], [True]

    def flaky():
        if fail[0]:
            fail[0] = False
            raise RuntimeError("db down")
        w.append(1)
        return len(w)
    k = Cached(flaky, minutes=0.001)                  # 0.06 s
    k.keep_warm()
    wait(lambda: len(w) >= 3)
    assert k._value >= 3 and time.time() - k._at < 0.5
    logging.disable(logging.NOTSET)


if __name__ == "__main__":
    test()
    print("ok")
