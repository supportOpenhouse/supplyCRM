"""Self-check for price check sharing and assignment. Run: python -m backend.tests.test_price_checks"""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

from backend.services.price_checks import access, covered, plan, read_ticket

NOW = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
MARKETS = {("Noida", s): m for s, m in (("alpha", "M1"), ("beta", "M2"), ("gamma", "M3"))} | {("Gurgaon", "delta"): "G1"}


def visit(uid, society, poc, days_ago, cfg="3 BHK", city="Noida", exec_=None):
    return {"uid": uid, "city": city, "society": society, "configuration": cfg, "assigned_by": poc, "field_exec": exec_, "done_at": NOW - timedelta(days=days_ago)}


def run(new, people, history=(), checks=()):
    vs = sorted([*history, *new], key=lambda v: v["done_at"])
    rows = plan(vs, [{"id": i, "name": n} for i, n in enumerate(people, 1)], MARKETS, list(checks), NOW - timedelta(days=5))
    return {r["uid"]: r["shares"] or (r["poc"] and r["poc"]["name"]) for r in rows}


def test_plan():
    people = ["A", "B", "C", "G"]
    hist = [visit("h1", "Alpha", "A", 30), visit("h2", "Beta", "B", 30), visit("h3", "Beta", "C", 30), visit("h4", "Delta", "G", 30, city="Gurgaon")]
    # Alpha: A is inside. Equal loads go to the same city first (B, C), then the other city's G gets the next one, not B again.
    new = [visit("n1", "Alpha", "A", 4), visit("n2", "Alpha", "A", 3, "2 BHK"), visit("n3", "Alpha", "A", 2, "4 BHK"), visit("n4", "Alpha", "A", 1, "3.0BHK")]
    assert run(new, people, hist) == {"n1": "B", "n2": "C", "n3": "G", "n4": "n1"}         # '3.0BHK' = '3 BHK', within 15 days
    # A field exec's visit counts as being there; a visit over 60 days old does not.
    assert run([visit("n1", "Alpha", "A", 4, exec_="B")], people, hist) == {"n1": "C"}
    assert run([visit("n1", "Gamma", "B", 1)], ["A", "B"], [visit("h1", "Gamma", "A", 70), visit("h2", "Alpha", "A", 10)]) == {"n1": "A"}
    # A saved check: shared inside 15 days, not after; its own flat is never planned again; open ones count as load.
    saved = lambda days: {"uid": "old", "assigned_to": 2, "created_at": NOW - timedelta(days=days), "submitted_at": None, "city": "Noida", "society": "ALPHA", "configuration": "3 BHK"}
    assert run([visit("n1", "Alpha", "A", 1)], people, hist, [saved(10)]) == {"n1": "old"}
    assert run([visit("n1", "Alpha", "A", 1)], people, hist, [saved(20)]) == {"n1": "C"}
    assert run([visit("old", "Alpha", "A", 1)], people, hist, [saved(1)]) == {}
    # Unknown society, or nobody left: a check without a POC, never a guess.
    assert run([visit("n1", "Nowhere", "A", 1)], people, hist) == run([visit("n1", "Alpha", "A", 1)], ["A"], hist) == {"n1": None}


def test_covered():
    check = {**visit("old", "Alpha", "A", 20), "created_at": NOW - timedelta(days=20)}
    vs = [visit("old", "Alpha", "A", 20), visit("in", "ALPHA", "A", 6), visit("late", "Alpha", "A", 4), visit("before", "Alpha", "A", 21), visit("size", "Alpha", "A", 10, "2 BHK"), visit("nobhk", "Alpha", "A", 10, None)]
    assert {u: c["uid"] for u, c in covered([check], vs).items()} == {"in": "old"}


def test_access():
    who = lambda **k: {"id": 1, "manager": False, "boss": False, "team": set(), **k}
    got = lambda w, c, opened=None: "".join(k[0] for k, v in access(w, {"uid": "U", **c}, opened).items() if v)          # v, w, m
    mine, other, nobody = {"assigned_to": 1, "poc": "A"}, {"assigned_to": 2, "poc": "Bob  K"}, {"assigned_to": None, "poc": None}
    assert (got(who(), mine), got(who(), other), got(who(), nobody)) == ("vw", "", "")
    assert (got(who(), other, "U"), got(who(), other, "X")) == ("v", "")
    boss, manager = who(boss=True), who(manager=True, team={"bobk"})
    assert got(boss, other) == got(boss, nobody) == got(manager, other) == got(manager, nobody) == "vwm"
    assert got(manager, {"assigned_to": 3, "poc": "Cy"}) == ""


def test_ticket():
    def sign(key, body):
        b = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
        return b + "." + hmac.new(key.encode(), f"supplycrm-price-check.{b}".encode(), hashlib.sha256).hexdigest()
    body = {"email": "a@x", "name": "Ä", "uid": None, "exp": 100}
    good = sign("k", body)
    assert read_ticket("k", good, 99) == body
    assert read_ticket("k", good, 100) is read_ticket("other", good, 99) is read_ticket("k", "", 99) is read_ticket("k", "x" + good, 99) is read_ticket("k", good + "é", 99) is None


if __name__ == "__main__":
    test_covered()
    test_access()
    test_ticket()
    test_plan()
    print("ok")
