"""CP Behaviour Analysis — live port of the 3 Dec 2026 "CP Behaviour Analysis.html".

extract(conn) pulls one row per submission (+ first-reached times from
submission_events) and one row per registered CP from the CP portal DB.
compute(units, cps, now) turns them into the same tables the HTML embedded
(funnel, cohorts, tat, months, acq, societies, …), each split by city + 'All'.

Counting rules (from the report's notes):
- Duplicate = status 'Rejected' with reason 'Duplicacy' / 'Duplicate Rejected'.
  Duplicates only feed the duplicate figures and the outcome mix.
- A unit's level = furthest stage its history OR current status shows.
  Offer implies a completed visit. Token/AMA come only from the current
  Closure sub-status (Token Transferred / AMA Req → token; AMA Signed,
  Key Handover, Listed → AMA).
- Where the unit has a Forms record, Forms decides (units.forms_by_lead): visit done, token paid, AMA signed, and
  whether the deal is still alive. The portal keeps showing a deal as open after its token is refunded.
- Units and CPs made for testing are left out.
- CP cohort = furthest level of any of the CP's unique units.
- CPs are placed in the city where they submitted the most units.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median, quantiles

from .units import forms_by_lead

IST = timezone(timedelta(hours=5, minutes=30))
CITIES = ("Noida", "Gurgaon", "Ghaziabad")
STAGES = ("Submitted", "Visit Requested", "Visit Scheduled", "Visit Completed", "Token Transferred", "AMA Signed")
SUB, VR, VS, VC, TOKEN, AMA = range(6)
HISTORY_START = datetime(2026, 4, 18, tzinfo=timezone.utc)  # submission_events begins here

DUP_REASONS = {"Duplicacy", "Duplicate Rejected"}
AMA_REASONS = {"AMA Signed", "Key Handover", "Listed"}
TOKEN_REASONS = {"Token Transferred", "AMA Req"}
SELLER_REASONS = {"Seller Rejected", "Dead - Not Interested", "Dead - Sold", "Hold", "Dead - Legal"}

UNITS_SQL = """
SELECT s.id, COALESCE(s.public_id, 'S' || s.id) AS ref, s.cp_id, COALESCE(s.city, c.name) AS city,
       COALESCE(NULLIF(s.society, ''), s.society_name) AS society,
       s.status, s.status_reason, s.submitted_at, s.asking_price, s.occupancy_status,
       e.vr_at, e.vs_at, e.vc_at, e.offer_at, e.closure_at
FROM submissions s
LEFT JOIN cities c ON c.id = s.city_id
LEFT JOIN (
  SELECT se.submission_id,
    min(se.created_at) FILTER (WHERE se.to_status = 'Visit Requested' OR se.kind = 'visit_requested') AS vr_at,
    min(se.created_at) FILTER (WHERE se.to_status = 'Visit Scheduled') AS vs_at,
    min(se.created_at) FILTER (WHERE se.to_status IN ('Visit Completed', 'Offer')) AS vc_at,
    min(se.created_at) FILTER (WHERE se.to_status = 'Offer') AS offer_at,
    min(se.created_at) FILTER (WHERE se.to_status = 'Closure') AS closure_at
  FROM submission_events se
  GROUP BY se.submission_id
) e ON e.submission_id = s.id
WHERE s.deleted_at IS NULL AND s.cp_id NOT IN (SELECT id FROM channel_partners WHERE name ~* '\\mtest\\M')
"""

CPS_SQL = """
SELECT cp.id, cp.created_at, COALESCE(cp.city, c.name) AS city,
       lower(coalesce(cp.company, '')) = 'individual' AS individual
FROM channel_partners cp LEFT JOIN cities c ON c.id = cp.city_id
WHERE COALESCE(cp.role, 'cp') = 'cp' AND NOT COALESCE(cp.is_admin, FALSE) AND COALESCE(cp.name, '') !~* '\\mtest\\M'
"""


def extract(conn) -> tuple[list[dict], list[dict]]:
    with conn.cursor() as cur:
        cur.execute(UNITS_SQL)
        units = cur.fetchall()
        cur.execute(CPS_SQL)
        cps = cur.fetchall()
    return units, cps


def add_forms(units: list[dict], records: list[dict]) -> list[dict]:
    """Each unit with what Forms knows about it (None before a visit is booked). `records` has no test units, so they drop out here."""
    real, forms = {r["ref"] for r in records if r["kind"] == "C"}, forms_by_lead(records)
    return [{**u, "forms": forms.get(u["ref"])} for u in units if u["ref"] in real]


# ── unit classification ──────────────────────────────────────────────

def is_dup(u) -> bool:
    return u["status"] == "Rejected" and u["status_reason"] in DUP_REASONS


def current_level(status, reason) -> int:
    """The 'counted as' stage of the current status alone."""
    if status in ("Closure", "Offer"):
        if reason in AMA_REASONS:
            return AMA
        if status == "Closure" and reason in TOKEN_REASONS:
            return TOKEN
        return VC
    if status == "Rejected":
        return {"Visit Cancelled": VS, "Visit Completed": VC, "Cancelled Post Token": TOKEN}.get(reason, SUB)
    return {"Visit Requested": VR, "Visit Scheduled": VS, "Visit Cancelled": VS, "Visit Completed": VC}.get(status, SUB)


def level(u) -> int:
    if f := u["forms"]:
        return AMA if f["signed"] else TOKEN if f["paid"] else VC if f["visited"] else VS
    lv = current_level(u["status"], u["status_reason"])
    if u["vc_at"] or u["closure_at"]:
        lv = max(lv, VC)
    elif u["vs_at"]:
        lv = max(lv, VS)
    elif u["vr_at"]:
        lv = max(lv, VR)
    return lv


def outcome(u) -> str:
    s, r = u["status"], u["status_reason"]
    if is_dup(u):
        return "Duplicate"
    f = u["forms"] or {"live": False, "cancelled": False}
    if f["live"]:
        return "Closed – won" if u["level"] >= TOKEN else "Open"
    if f["cancelled"] or r == "Cancelled Post Token":
        return "Cancelled after token"
    if u["level"] >= TOKEN and s != "Rejected":
        return "Closed – won"
    if s == "Visit Cancelled" or (s == "Rejected" and r == "Visit Cancelled"):
        return "Visit cancelled"
    if s == "Price Rejected":
        return "Price rejected"
    if s == "Rejected":
        if r == "OH Rejected":
            return "OH rejected"
        if r in SELLER_REASONS:
            return "Seller dropped / sold"
        return "Other rejected"
    return "Open"


def open_stage(u) -> str | None:
    """Bucket for the open-units aging table; None if the unit is closed/dead."""
    if u["outcome"] != "Open":
        return None
    return {SUB: "Submitted / Unapproved", VR: "Visit Requested", VS: "Visit Scheduled"}.get(
        current_level(u["status"], u["status_reason"]), "Visit Completed / Offer")


# ── small stats helpers ──────────────────────────────────────────────

def pct(n, d):
    return round(n * 100 / d, 1) if d else None


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(median(xs), 1) if xs else None


def p75(xs):
    xs = [x for x in xs if x is not None]
    if len(xs) < 2:
        return round(xs[0], 1) if xs else None
    return round(quantiles(xs, n=4, method="inclusive")[2], 1)


def days(a, b):
    """Days from a to b, or None if either is missing or b is before a."""
    if not a or not b or b < a:
        return None
    return (b - a).total_seconds() / 86400


def month(ts) -> str:
    return ts.astimezone(IST).strftime("%Y-%m")


def add_months(m: str, k: int) -> str:
    y, mo = map(int, m.split("-"))
    y, mo = divmod(y * 12 + mo - 1 + k, 12)
    return f"{y}-{mo + 1:02d}"


# ── compute ──────────────────────────────────────────────────────────

def compute(units: list[dict], cps: list[dict], now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    for u in units:
        u["dup"] = is_dup(u)
        u["level"] = level(u)
        u["outcome"] = outcome(u)

    by_cp = defaultdict(list)
    for u in units:
        by_cp[u["cp_id"]].append(u)

    # Per-CP facts (CPs who submitted anything).
    cp_info = {}
    reg = {c["id"]: c for c in cps}
    for cp_id, us in by_cp.items():
        uniq = [u for u in us if not u["dup"]]
        main_city = Counter(u["city"] for u in us).most_common(1)[0][0]
        top = max((u["level"] for u in uniq), default=-1)
        subs = sorted(u["submitted_at"] for u in us if u["submitted_at"])
        uniq_subs = sorted(u["submitted_at"] for u in uniq if u["submitted_at"])
        reg_at = reg.get(cp_id, {}).get("created_at")
        cp_info[cp_id] = {
            "city": main_city, "units": us, "uniq": uniq, "top": top,
            "cohort": None if not uniq else "Transacted (AMA)" if top >= AMA else "Visit completed" if top >= VC else "Submitted only",
            "first": uniq_subs[0] if uniq_subs else None, "last": subs[-1] if subs else None,
            "months": {month(t) for t in subs},
            "umonths": {month(t) for t in uniq_subs},
            "reg_to_first": days(reg_at, uniq_subs[0]) if uniq_subs else None,
            "individual": reg.get(cp_id, {}).get("individual", False),
        }

    def split(rows_fn):
        """Run rows_fn(city, unit_filter, cp_filter) for 'All' and each city."""
        out = []
        for city in ("All",) + CITIES:
            in_u = (lambda u: True) if city == "All" else (lambda u, c=city: u["city"] == c)
            in_cp = (lambda i: True) if city == "All" else (lambda i, c=city: i["city"] == c)
            out += rows_fn(city, in_u, in_cp)
        return out

    data = {}

    # Duplicates summary (unit city).
    def dup_rows(city, in_u, _):
        us = [u for u in units if in_u(u)]
        dups = [u for u in us if u["dup"]]
        cps_all = {u["cp_id"] for u in us}
        cps_uniq = {u["cp_id"] for u in us if not u["dup"]}
        return [{
            "city": city, "all_units": len(us), "dup_units": len(dups), "unique_units": len(us) - len(dups),
            "dup_pct": pct(len(dups), len(us)), "all_cps": len(cps_all), "unique_cps": len(cps_uniq),
            "only_dup_cps": len(cps_all - cps_uniq),
            "dup_had_visit": sum(1 for u in dups if u["vc_at"]),
        }]
    data["dup_summary"] = split(dup_rows)

    # Activation (CP's registered city).
    def act_rows(city, *_):
        regs = [c for c in cps if city == "All" or c["city"] == city]
        infos = [cp_info[c["id"]] for c in regs if c["id"] in cp_info]
        n = len(regs)
        sub_any = len(infos)
        sub = sum(1 for i in infos if i["uniq"])
        vd = sum(1 for i in infos if i["top"] >= VC)
        ama = sum(1 for i in infos if i["top"] >= AMA)
        return [{
            "city": city, "registered": n, "submitted_any": sub_any, "only_dup": sub_any - sub,
            "submitted": sub, "submitted_pct": pct(sub, n), "visit_done": vd, "visit_done_pct": pct(vd, n),
            "ama": ama, "ama_pct": pct(ama, n), "never": n - sub,
            "reg_to_first_med": med([i["reg_to_first"] for i in infos]),
        }]
    data["activation"] = split(act_rows)

    # Funnel: units by unit city, CPs by main city. Cumulative (level ≥ stage).
    def funnel_rows(city, in_u, in_cp):
        us = [u for u in units if in_u(u) and not u["dup"]]
        infos = [i for i in cp_info.values() if in_cp(i) and i["uniq"]]
        rows, prev = [], None
        for k, name in enumerate(STAGES):
            n_u = sum(1 for u in us if u["level"] >= k)
            n_c = sum(1 for i in infos if i["top"] >= k)
            rows.append({
                "city": city, "stage": name, "units": n_u, "cps": n_c,
                "unit_conv_prev": pct(n_u, prev[0]) if prev else None,
                "cp_conv_prev": pct(n_c, prev[1]) if prev else None,
                "unit_pct_total": pct(n_u, len(us)), "cp_pct_total": pct(n_c, len(infos)),
            })
            prev = (n_u, n_c)
        return rows
    data["funnel"] = split(funnel_rows)

    # CP cohorts (main city).
    def cohort_rows(city, _, in_cp):
        infos = [i for i in cp_info.values() if in_cp(i) and i["uniq"]]
        total_cps, total_units = len(infos), sum(len(i["uniq"]) for i in infos)
        rows = []
        for name in ("Transacted (AMA)", "Visit completed", "Submitted only"):
            g = [i for i in infos if i["cohort"] == name]
            uniq = [u for i in g for u in i["uniq"]]
            allu = [u for i in g for u in i["units"]]
            rows.append({
                "city": city, "cohort": name, "cps": len(g), "cp_pct": pct(len(g), total_cps),
                "units": len(uniq), "unit_share": pct(len(uniq), total_units),
                "units_med": med([len(i["uniq"]) for i in g]),
                "one_unit_pct": pct(sum(1 for i in g if len(i["uniq"]) == 1), len(g)),
                "tenure_med": med([days(i["first"], i["last"]) for i in g]),
                "active_months_avg": round(sum(len(i["months"]) for i in g) / len(g), 1) if g else None,
                "active_30d_pct": pct(sum(1 for i in g if i["last"] and i["last"] >= now - timedelta(days=30)), len(g)),
                "visit_done_rate": pct(sum(1 for u in uniq if u["level"] >= VC), len(uniq)),
                "dup_pct": pct(sum(1 for u in allu if u["dup"]), len(allu)),
                "ohrej_pct": pct(sum(1 for u in uniq if u["outcome"] == "OH rejected"), len(uniq)),
                "price_pct": pct(sum(1 for u in uniq if u["outcome"] == "Price rejected"), len(uniq)),
                "seller_pct": pct(sum(1 for u in uniq if u["outcome"] == "Seller dropped / sold"), len(uniq)),
                "vacant_pct": pct(sum(1 for u in uniq if u["occupancy_status"] == "Vacant"), len(uniq)),
                "indiv_pct": pct(sum(1 for i in g if i["individual"]), len(g)),
                "reg_to_first_med": med([i["reg_to_first"] for i in g]),
                "ask_med": med([u["asking_price"] for u in uniq if u["asking_price"]]),
            })
        return rows
    data["cohorts"] = split(cohort_rows)

    # TAT per stage step (unique units submitted once history exists).
    steps = (
        ("Submitted → Visit requested", "submitted_at", "vr_at", None),
        ("Visit requested → Scheduled", "vr_at", "vs_at", None),
        ("Submitted → Visit scheduled", "submitted_at", "vs_at", None),
        ("Visit scheduled → Completed", "vs_at", "vc_at", None),
        ("Visit completed → Offer", "vc_at", "offer_at", None),
        ("Visit completed → Closure (token/AMA)", "vc_at", "closure_at", None),
        ("Submitted → Closure (end to end)", "submitted_at", "closure_at", None),
    )

    def tat_rows(city, in_u, _):
        us = [u for u in units if in_u(u) and not u["dup"] and u["submitted_at"] and u["submitted_at"] >= HISTORY_START]
        rows = []
        for ordn, (name, a, b, min_lv) in enumerate(steps):
            ds = [days(u[a], u[b]) for u in us if min_lv is None or u["level"] >= min_lv]
            ds = [d for d in ds if d is not None]
            rows.append({
                "city": city, "step": name, "ord": ordn, "n": len(ds), "med": med(ds), "p75": p75(ds),
                "within2": pct(sum(1 for d in ds if d <= 2), len(ds)), "over7": pct(sum(1 for d in ds if d > 7), len(ds)),
            })
        return rows
    data["tat"] = split(tat_rows)

    # Open units: days since first reaching the current stage.
    def aging_rows(city, in_u, _):
        groups = defaultdict(list)
        for u in units:
            if in_u(u) and not u["dup"] and (st := open_stage(u)):
                since = {"Visit Requested": u["vr_at"], "Visit Scheduled": u["vs_at"],
                         "Visit Completed / Offer": u["vc_at"]}.get(st)
                groups[st].append(days(since or u["submitted_at"], now))
        return [{
            "city": city, "stage": st, "units": len(ds), "med": med(ds),
            "over14": sum(1 for d in ds if d and d > 14), "over30": sum(1 for d in ds if d and d > 30),
        } for st in ("Submitted / Unapproved", "Visit Requested", "Visit Scheduled", "Visit Completed / Offer")
            if (ds := groups.get(st))]
    data["aging"] = split(aging_rows)

    # Month-wise (submission month, IST).
    def month_rows(city, in_u, _):
        us = [u for u in units if in_u(u) and u["submitted_at"]]
        first_month = {cp_id: month(i["first"]) for cp_id, i in cp_info.items() if i["first"]}
        by_m = defaultdict(list)
        for u in us:
            by_m[month(u["submitted_at"])].append(u)
        rows = []
        for m in sorted(by_m):
            allu = by_m[m]
            uniq = [u for u in allu if not u["dup"]]
            active = {u["cp_id"] for u in uniq}
            new = sum(1 for c in active if first_month.get(c) == m)
            rows.append({
                "city": city, "month": m, "units_all": len(allu), "dups": len(allu) - len(uniq), "units": len(uniq),
                "cps": len(active), "new_cps": new, "returning": len(active) - new,
                "upc": round(len(uniq) / len(active), 1) if active else None,
                "visit_req_pct": pct(sum(1 for u in uniq if u["level"] >= VR), len(uniq)),
                "visit_done": sum(1 for u in uniq if u["level"] >= VC),
                "visit_done_pct": pct(sum(1 for u in uniq if u["level"] >= VC), len(uniq)),
                "token": sum(1 for u in uniq if u["level"] >= TOKEN),
                "ama": sum(1 for u in uniq if u["level"] >= AMA),
                "closures": sum(1 for u in uniq if u["status"] == "Closure"),
                "dup_pct": pct(len(allu) - len(uniq), len(allu)),
                "open": sum(1 for u in uniq if u["outcome"] == "Open"),
                "tat_sub_vs": med([days(u["submitted_at"], u["vs_at"]) for u in uniq]),
                "tat_vs_vc": med([days(u["vs_at"], u["vc_at"]) for u in uniq]),
            })
        return rows
    data["months"] = split(month_rows)

    # Acquisition cohorts: CPs by month of first submission (main city).
    now_m = month(now)

    def acq_rows(city, _, in_cp):
        groups = defaultdict(list)
        for i in cp_info.values():
            if in_cp(i) and i["uniq"] and i["first"]:
                groups[month(i["first"])].append(i)
        rows = []
        for m in sorted(groups):
            g = groups[m]
            row = {
                "city": city, "month": m, "cps": len(g),
                "transacted": sum(1 for i in g if i["cohort"] == "Transacted (AMA)"),
                "visited": sum(1 for i in g if i["cohort"] == "Visit completed"),
                "submit_only": sum(1 for i in g if i["cohort"] == "Submitted only"),
            }
            for k in range(1, 7):
                mk = add_months(m, k)
                row[f"m{k}"] = None if mk > now_m else pct(sum(1 for i in g if mk in i["umonths"]), len(g))
            rows.append(row)
        return rows
    data["acq"] = split(acq_rows)

    # Top 15 societies per city by unique units.
    soc = defaultdict(list)
    for u in units:
        if u["city"] in CITIES and u["society"]:
            soc[(u["city"], u["society"].strip())].append(u)
    rows = []
    for city in CITIES:
        ranked = sorted(((k, v) for k, v in soc.items() if k[0] == city),
                        key=lambda kv: -sum(1 for u in kv[1] if not u["dup"]))[:15]
        for (c, name), us in ranked:
            uniq = [u for u in us if not u["dup"]]
            done = sum(1 for u in uniq if u["level"] >= VC)
            rows.append({
                "city": c, "soc": name, "units": len(uniq), "dups": len(us) - len(uniq),
                "cps": len({u["cp_id"] for u in uniq}), "visits": sum(1 for u in uniq if u["level"] >= VR),
                "done": done, "visit_done_pct": pct(done, len(uniq)),
                "ama": sum(1 for u in uniq if u["level"] >= AMA), "dup_pct": pct(len(us) - len(uniq), len(us)),
            })
    data["societies"] = rows

    # Outcome mix (unit city, all submissions incl. duplicates).
    order = ("Duplicate", "OH rejected", "Seller dropped / sold", "Price rejected", "Open", "Visit cancelled", "Closed – won", "Cancelled after token", "Other rejected")

    def outcome_rows(city, in_u, _):
        us = [u for u in units if in_u(u)]
        cnt = Counter(u["outcome"] for u in us)
        return [{"city": city, "outcome": o, "units": cnt[o], "pct": pct(cnt[o], len(us))} for o in order if cnt[o]]
    data["outcomes"] = split(outcome_rows)

    # Status → counted-as mapping, for the notes section.
    mp = Counter((u["status"], u["status_reason"]) for u in units)
    data["mapping"] = [{"status": s, "reason": r, "n": n, "counted_as": STAGES[current_level(s, r)]}
                       for (s, r), n in mp.most_common()]
    return data
