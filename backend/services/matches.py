"""Match review: pairs of flats that are probably one flat, for a person to decide.

Flats with the same city + society + tower + unit are merged without asking (services/units.py).
This finds the near misses inside one society, where at least one side is open:

  phone     same seller phone and size, where a tower or unit is missing or the towers differ
  tower     same unit, tower written another way ('T10' / '10', 'Emerald' / 'E', 'Mentova' / 'Mantova')
  unit      same tower and floor, unit mistyped ('4001' / '401') or holding the tower ('L02' in T)
  no_tower  same unit, floor and size, tower missing on one side

A pair is 'strong' when two independent details agree as well, otherwise 'likely'.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from itertools import combinations

from .units import clean, norm

WHY = ("phone", "tower", "unit", "no_tower")
AREA_TOLERANCE = 0.02
TYPO = 0.8
MAX_FLATS_PER_PHONE = 4        # a number on more flats than this is a broker's, not an owner's
_FILLER = re.compile(r"tower|block|wing")


def _zeros(s: str) -> str:
    return re.sub(r"(?<!\d)0+(?=\d)", "", s)


def _token(v) -> str:
    return _zeros(norm(clean(v)))


def tower_alike(a: str, b: str) -> bool:
    """Same tower written differently. Digits are the tower's identity: T1 is never T2."""
    a, b = (_FILLER.sub("", _token(x)) or _token(x) for x in (a, b))
    if not a or not b or a == b:
        return bool(a) and a == b
    (la, da), (lb, db) = ((re.sub(r"\d", "", x), re.sub(r"\D", "", x)) for x in (a, b))
    if da != db:
        return False
    if da and (la in ("", "t") or lb in ("", "t")):      # 'T10' / '10' / 'Iris 10'
        return True
    if la.startswith(lb) or lb.startswith(la):           # 'E' / 'Emerald'
        return True
    return min(len(la), len(lb)) >= 4 and SequenceMatcher(None, la, lb).ratio() >= TYPO


def unit_alike(a: str, b: str) -> bool:
    """A plausible slip of the pen: an extra or missing character, or two digits swapped."""
    if a == b or min(len(a), len(b)) < 3:
        return a == b
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]
    short, long_ = sorted((a, b), key=len)
    return len(long_) - len(short) == 1 and any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))


def _facts(u: dict) -> dict:
    return {"u": u, "t": _token(u["tower"]), "n": _token(u["unit"]), "area": float(u["area"] or 0), "bhk": u["bhk"], "floor": norm(u["floor"]),
            "phones": {r["phone"] for r in u["records"] if r["phone"]}}


def compare(a: dict, b: dict, owner_phone) -> tuple[str, str] | None:
    """(why, strength) for two `_facts`, or None. `owner_phone` says whether a number is a real seller's."""
    area = bool(a["area"] and b["area"]) and abs(a["area"] - b["area"]) <= AREA_TOLERANCE * max(a["area"], b["area"])
    if a["area"] and b["area"] and not area:
        return None                                       # sizes contradict
    bhk, floor = (bool(a[k]) and a[k] == b[k] for k in ("bhk", "floor"))
    phone = any(owner_phone(p) for p in a["phones"] & b["phones"])
    towers = tower_alike(a["u"]["tower"], b["u"]["tower"])
    same_unit = bool(a["n"]) and a["n"] == b["n"]
    open_tower, open_unit = not (a["t"] and b["t"]), not (a["n"] and b["n"])

    if a["t"] and b["t"] and a["n"] and b["n"]:
        if same_unit and towers:
            return ("tower", "strong" if phone or area and bhk and floor else "likely") if area or phone else None
        if a["n"] == b["t"] + b["n"] or b["n"] == a["t"] + a["n"] or a["t"] + a["n"] == b["t"] + b["n"]:
            return ("unit", "strong" if area and (phone or floor) else "likely") if area or phone else None
        if towers and floor and area and unit_alike(a["n"], b["n"]):
            return "unit", "strong" if phone else "likely"
        return ("phone", "likely") if phone and same_unit and area else None
    if phone and (area or bhk) and (open_tower or towers) and (open_unit or same_unit):
        return "phone", "strong" if area and bhk and (floor or not (a["floor"].isdigit() and b["floor"].isdigit())) else "likely"
    if same_unit and open_tower and area and bhk and floor:
        return "no_tower", "likely"
    return None


def seller_phones(units: list[dict]):
    """A test for a number: is it a real seller's? Not any CP's (Forms often holds the CP's as the contact), nor one on many flats."""
    flats, cps = defaultdict(set), set()
    for u in units:
        for r in u["records"]:
            if r["phone"]:
                flats[r["phone"]].add(u["id"])
            if r.get("cp_phone"):
                cps.add(r["cp_phone"])
    return lambda p: p not in cps and len(flats[p]) <= MAX_FLATS_PER_PHONE


def find(units: list[dict], decided_different: set[frozenset]) -> list[dict]:
    """Every pair waiting for a decision, strongest first, then most recent."""
    by_society, owner_phone = defaultdict(list), seller_phones(units)
    for u in units:
        by_society[(u["city"], norm(u["society"]))].append(u)
    owner = {r["ref"]: u["id"] for u in units for r in u["records"]}
    blocked = {frozenset(owner.get(ref) for ref in pair) for pair in decided_different}

    out = []
    for flats in by_society.values():
        # Only flats sharing a seller phone or most of a unit number can pair up, so bucket on those first.
        facts = [_facts(u) for u in flats]
        buckets = defaultdict(set)
        for i, f in enumerate(facts):
            for p in f["phones"]:
                buckets["p" + p].add(i)
            digits = re.sub(r"\D", "", f["n"])
            if f["n"]:
                buckets["n" + f["n"]].add(i)
                buckets["s" + "".join(sorted(digits))].add(i)
                for j in range(len(f["n"])):
                    buckets["d" + f["n"][:j] + f["n"][j + 1:]].add(i)
                buckets["d" + f["n"]].add(i)
                buckets["w" + f["t"] + f["n"]].add(i)
                buckets["w" + f["n"]].add(i)
        for i, j in {p for b in buckets.values() if len(b) > 1 for p in combinations(sorted(b), 2)}:
            a, b = facts[i], facts[j]
            if "open" not in (a["u"]["state"], b["u"]["state"]) or frozenset((a["u"]["id"], b["u"]["id"])) in blocked:
                continue
            if hit := compare(a, b, owner_phone):
                old, new = sorted((a["u"], b["u"]), key=lambda u: u["opened_at"] or datetime.min.replace(tzinfo=timezone.utc))
                out.append({"older": old, "newer": new, "why": hit[0], "strength": hit[1], "alias": alias_for(new, old)})
    latest = lambda m: m["newer"]["opened_at"] or datetime.min.replace(tzinfo=timezone.utc)
    return sorted(sorted(out, key=latest, reverse=True), key=lambda m: m["strength"] != "strong")


def alias_for(new: dict, old: dict) -> dict | None:
    """The spelling a 'same flat' answer would teach: both towers known, units equal, towers written differently.
    The spelling on the flat that is further along (the visited one) is the one kept."""
    if not (new["tower"] and old["tower"]) or _token(new["unit"]) != _token(old["unit"]) or not tower_alike(new["tower"], old["tower"]):
        return None
    visited = lambda u: any(r["kind"] == "F" for r in u["records"])
    keep, drop = (new, old) if visited(new) and not visited(old) else (old, new)
    if norm(keep["tower"]) == norm(drop["tower"]):
        return None
    return {"city": new["city"], "society": new["society"], "from": drop["tower"], "to": keep["tower"]}
