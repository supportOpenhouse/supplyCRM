"""Self-check for the match-review finder. Run: python -m backend.tests.test_matches"""
from datetime import datetime, timedelta, timezone

from backend.services import matches as m
from backend.services import units as u

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)
N = iter(range(1, 999))


def flat(tower, unit, *, area=1000, bhk="2", floor="10", phone="9000000001", state="open", kind="D", days=1, cp_phone=None):
    ref = f"R{next(N)}"
    return {"id": ref, "city": "Noida", "society": "Gaur", "tower": tower, "unit": unit, "area": area, "bhk": bhk, "floor": floor, "state": state,
            "opened_at": NOW - timedelta(days=days), "records": [{"ref": ref, "kind": kind, "phone": phone, "cp_phone": cp_phone}]}


def hit(a, b, *rest, different=()):
    r = m.find([a, b, *rest], set(different))
    return (r[0]["why"], r[0]["strength"]) if r else None


def test_spelling():
    for a, b in (("T10", "10"), ("Emerald", "E"), ("mentova", "Mantova"), ("L Block", "L"), ("6 ebony", "t-6"), ("B(Pearl Tower)", "B"), ("Tower 05", "T5")):
        assert m.tower_alike(a, b), (a, b)
    for a, b in (("T1", "T2"), ("D", "D1"), ("A", "B"), ("Tower 11", "Tower 12"), ("", "A")):
        assert not m.tower_alike(a, b), (a, b)
    assert m.unit_alike("4001", "401") and m.unit_alike("2204", "2240") and m.unit_alike("a1501", "1501")
    assert not m.unit_alike("506", "508") and not m.unit_alike("1901", "1910"[::-1]) and not m.unit_alike("12", "112")


def test_pairs():
    other = dict(phone="9000000002")
    assert hit(flat("", ""), flat("B", "1609", days=9)) == ("phone", "strong")
    assert hit(flat("", "", floor="3"), flat("B", "1609")) == ("phone", "likely")         # floors differ
    assert hit(flat("", "", area=1400), flat("B", "1609")) is None                       # sizes contradict
    assert hit(flat("", "", phone=""), flat("B", "1609", phone="")) is None              # nothing in common
    assert hit(flat("A", "1106"), flat("B", "1609")) is None                             # one seller, two known flats
    assert hit(flat("T10", "901"), flat("10", "901", **other)) == ("tower", "strong")
    assert hit(flat("T10", "901", floor="9"), flat("10", "901", floor="", **other)) == ("tower", "likely")
    assert hit(flat("A", "4001"), flat("A", "401", **other)) == ("unit", "likely")
    assert hit(flat("A", "1203", floor="12"), flat("A", "203", floor="2", **other)) is None   # real flats on two floors
    assert hit(flat("T", "L02"), flat("L", "02", **other)) == ("unit", "strong")
    assert hit(flat("", "303"), flat("O", "303", **other)) == ("no_tower", "likely")
    assert hit(flat("", "", state="lost"), flat("B", "1609", state="lost")) is None      # both closed
    # A CP's or broker's number is not evidence.
    assert hit(flat("", ""), flat("B", "1609"), flat("C", "1", area=500, cp_phone="9000000001")) is None
    assert hit(flat("", ""), *(flat("B", str(1600 + i), area=1000 + 100 * i) for i in range(5))) is None


def test_decisions():
    a, b = flat("", ""), flat("B", "1609")
    assert hit(a, b, different=[frozenset((a["id"], b["id"]))]) is None
    visited, lead = flat("Emerald", "1703", kind="F", days=1), flat("E", "1703", days=9)
    assert m.alias_for(visited, lead) == {"city": "Noida", "society": "Gaur", "from": "E", "to": "Emerald"}   # the visited spelling wins
    assert m.alias_for(flat("", "1"), flat("B", "1")) is None


if __name__ == "__main__":
    for f in (test_spelling, test_pairs, test_decisions):
        f()
    print("ok")
