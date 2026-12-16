"""Self-check for the CP Behaviour counting rules. Run: python -m backend.tests.test_cp_behaviour"""
from datetime import datetime, timedelta, timezone

from backend.services import cp_behaviour as cb

T0 = datetime(2026, 6, 1, tzinfo=timezone.utc)


def unit(cp_id, status, reason=None, city="Noida", **ev):
    return {"id": None, "cp_id": cp_id, "city": city, "society": "Soc A", "status": status,
            "status_reason": reason, "submitted_at": T0, "asking_price": 1e7, "occupancy_status": "Vacant",
            "vr_at": ev.get("vr"), "vs_at": ev.get("vs"), "vc_at": ev.get("vc"),
            "offer_at": ev.get("offer"), "closure_at": ev.get("closure"), "forms": ev.get("forms")}


def test_rules():
    d = lambda n: T0 + timedelta(days=n)
    units = [
        unit(1, "Closure", "AMA Signed", vs=d(1), vc=d(2), closure=d(9)),   # AMA, via current status
        unit(1, "Rejected", "Duplicacy", vs=d(1), vc=d(2)),                  # duplicate: out of funnel
        unit(2, "Rejected", "OH Rejected", vs=d(3), vc=d(4)),                 # history shows visit done
        unit(2, "Visit Cancelled", city="Gurgaon"),                          # counted as scheduled
        unit(3, "Rejected", "Duplicate Rejected"),                           # CP with only duplicates
        unit(4, "Price Rejected", "Future Prospect", vr=d(5)),               # reached VR, then dead
    ]
    cps = [{"id": i, "created_at": T0 - timedelta(days=10), "city": "Noida", "individual": i == 1} for i in (1, 2, 3, 4, 5)]
    out = cb.compute(units, cps, now=d(30))

    assert [u["level"] for u in units] == [cb.AMA, cb.VC, cb.VC, cb.VS, cb.SUB, cb.VR]
    assert [u["outcome"] for u in units] == ["Closed – won", "Duplicate", "OH rejected", "Visit cancelled", "Duplicate", "Price rejected"]

    funnel = {r["stage"]: r for r in out["funnel"] if r["city"] == "All"}
    assert funnel["Submitted"]["units"] == 4 and funnel["Submitted"]["cps"] == 3
    assert funnel["Visit Requested"]["units"] == 4                  # cumulative: VR or later
    assert funnel["Visit Completed"]["units"] == 2 and funnel["AMA Signed"]["cps"] == 1

    act = next(r for r in out["activation"] if r["city"] == "All")
    assert (act["registered"], act["submitted_any"], act["only_dup"], act["never"]) == (5, 4, 1, 2)

    cohorts = {r["cohort"]: r["cps"] for r in out["cohorts"] if r["city"] == "All"}
    assert cohorts == {"Transacted (AMA)": 1, "Visit completed": 1, "Submitted only": 1}

    tat = {r["step"]: r for r in out["tat"] if r["city"] == "All"}
    assert tat["Visit completed → Closure (token/AMA)"]["med"] == 7.0
    assert tat["Visit scheduled → Completed"]["n"] == 2


def test_forms_decides():
    def check(status, reason, **f):
        u = unit(1, status, reason, vs=T0, vc=T0, forms={**dict.fromkeys(("visited", "paid", "signed", "live", "cancelled"), False), **f})
        u["level"] = cb.level(u)
        return u["level"], cb.outcome(u)
    assert check("Offer", "Negotiation", visited=True, paid=True, cancelled=True) == (cb.TOKEN, "Cancelled after token")      # refunded, portal still says Offer
    assert check("Visit Cancelled", None, visited=True, paid=True, signed=True, live=True) == (cb.AMA, "Closed – won")          # a second visit went through
    assert check("Offer", "Negotiation", visited=True, live=True) == (cb.VC, "Open")
    assert check("Rejected", "OH Rejected") == (cb.VS, "OH rejected")                                                          # booked, never visited
    assert check("Rejected", "Dead - Sold", visited=True, paid=True, signed=True) == (cb.AMA, "Seller dropped / sold")
    recs = [{"kind": "C", "ref": "C1"}, {"kind": "F", "ref": "F1", "lead_id": "C1", "done_at": T0, "paid_at": None, "signed_at": None, "stage": "Visit done", "status": "Visit Completed"}]
    out = cb.add_forms([{"ref": "C1"}, {"ref": "test"}], recs)
    assert len(out) == 1 and out[0]["forms"] == {"visited": True, "paid": False, "signed": False, "live": True, "cancelled": False}


if __name__ == "__main__":
    test_rules()
    test_forms_decides()
    print("ok")
