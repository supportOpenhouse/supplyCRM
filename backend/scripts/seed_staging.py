"""Local staging seed: fake data in the throwaway Postgres (localhost:5433) ONLY.

Run: .venv/bin/python -m backend.scripts.seed_staging   (needs bash backend/scripts/throwaway_db.sh first: schemas)
Applies migrations 001-005, TRUNCATEs every public table in scrm_direct / scrm_props / scrm_cp, inserts a small fake dataset.
Reads no env and no config: the three URLs are hardcoded and refused unless they are localhost:5433.
"""
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import psycopg2
from psycopg2.extras import Json

URLS = {k: f"postgresql://postgres@localhost:5433/scrm_{k}" for k in ("direct", "props", "cp")}
MIG = Path(__file__).resolve().parents[1] / "migrations"
MIGRATIONS = {"direct": ["001_supplycrm_match_decisions.sql", "004_supplycrm_changes.sql"],
              "props": ["002_supplycrm_price_checks.sql", "003_supplycrm_price_check_listings.sql", "005_users_supplycrm_access.sql"], "cp": []}

NOW = datetime.now(timezone.utc).replace(microsecond=0)
IST_NOW = (NOW + timedelta(hours=5, minutes=30)).replace(tzinfo=None)   # Forms' activity_logs.created_at is naive IST
TODAY = IST_NOW.date()


def d(days):
    return TODAY + timedelta(days=days)


def ago(days, hours=0):
    return NOW - timedelta(days=days, hours=hours)


def ist_ago(days):
    return IST_NOW - timedelta(days=days)


def guard():
    for k, u in URLS.items():
        p = urlparse(u)
        if p.hostname != "localhost" or p.port != 5433 or p.path != f"/scrm_{k}":
            sys.exit(f"refusing: {k} is not localhost:5433")


def ins(cur, table, **cols):
    cols = {k: (Json(v) if isinstance(v, dict) or k in ('followup_dates', 'managed_team') else v) for k, v in cols.items()}
    cur.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) RETURNING *",
                list(cols.values()))
    return cur.fetchone()


def truncate(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT string_agg(quote_ident(tablename), ', ') FROM pg_tables WHERE schemaname = 'public' AND tablename NOT LIKE 'pg\\_stat%'")
        names = cur.fetchone()[0]
        if names:
            cur.execute(f"TRUNCATE {names} RESTART IDENTITY CASCADE")


# ---------------------------------------------------------------------------------------------------------------- Direct
def seed_direct(conn):
    from psycopg2.extras import RealDictCursor
    cur = conn.cursor(cursor_factory=RealDictCursor)
    for code in ("N", "G", "GH"):
        cur.execute("INSERT INTO oh_id_counter (city_code, counter, suffix) VALUES (%s, 0, '')", (code,))
    admin = ins(cur, "users", email="staging.admin@openhouse.in", name="Staging Admin", phone="9000000001", role="admin", is_active=True, cities=["Noida", "Gurgaon", "Ghaziabad"])
    mgr = ins(cur, "users", email="meera.manager@openhouse.in", name="Meera Manager", phone="9000000002", role="manager", is_active=True, cities=["Noida"])
    rm1 = ins(cur, "users", email="ravi.rm@openhouse.in", name="Ravi RM", phone="9000000003", role="rm", is_active=True, cities=["Noida"], manager_ids=[mgr["id"]])
    rm2 = ins(cur, "users", email="gita.rm@openhouse.in", name="Gita RM", phone="9000000004", role="rm", is_active=True, cities=["Gurgaon"])
    ins(cur, "users", email="sahaj.dureja@openhouse.in", name="Sahaj Dureja", phone="9000000081", role="admin", is_active=True, cities=["Noida", "Gurgaon", "Ghaziabad"])
    ins(cur, "users", email="direct.rm.admin@openhouse.in", name="Divya Admin-RM", phone="9000000082", role="rm", is_active=True, cities=["Noida"])   # an rm here, an admin in Forms
    leads = [  # city, society, tower, unit, bhk, area, price, stage, reason, rm, seller, phone, follow_up
        ("Noida", "Seed Heights", "T1", "1201", 3, 1650, 18500000, "lead", None, rm1, "Anil Seller", "9000000011", None),
        ("Noida", "Seed Heights", "T2", "0804", 2, 1150, 12000000, "qualified", None, rm1, "Bina Seller", "9000000012", d(-2)),
        ("Noida", "Lotus Greens Demo", "A", "0502", 3, 1700, 21000000, "call_not_received", None, rm1, "Chetan Seller", "9000000013", d(0)),
        ("Noida", "Lotus Greens Demo", "B", "1105", 2, 1100, 11500000, "visit_scheduled", None, rm1, "Dev Seller", "9000000014", None),
        ("Gurgaon", "Palm Test Residency", "T3", "0903", 3, 1800, 32000000, "lead", None, rm2, "Esha Seller", "9000000015", None),
        ("Gurgaon", "Palm Test Residency", "T4", "1501", 4, 2400, 45000000, "follow_up", None, rm2, "Farhan Seller", "9000000016", d(-1)),
        ("Gurgaon", "Palm Test Residency", "T3", "0302", 2, 1200, 15500000, "pipeline", None, rm2, "Gauri Seller", "9000000017", None),
        ("Ghaziabad", "Sample Vihar", "C", "0601", 2, 1050, 7800000, "lost", "future_prospect", None, "Hari Seller", "9000000018", None),
        ("Ghaziabad", "Sample Vihar", "D", "0203", 3, 1450, 9900000, "active", None, None, "Isha Seller", "9000000019", None),
        ("Noida", "Seed Heights", "T1", "0701", 3, 1650, 17800000, "lead", None, None, "Jai Seller", "9000000020", None),   # same flat as a Forms/CP record: match review
    ]
    for city, soc, tower, unit, bhk, area, price, stage, reason, rm, seller, phone, fu in leads:
        row = ins(cur, "inventory", city=city, society=soc, tower=tower, unit_no=unit, bedrooms=bhk, area_sqft=area, price=price, stage=stage, stage_reason=reason,
                  seller_name=seller, seller_phone=phone, follow_up_at=fu, source="99acres", lead_source="scraper", locality="Test Sector",
                  listing_link=f"https://example.invalid/{soc.replace(' ', '-').lower()}/{tower}-{unit}", assigned_rm_ids=[rm["id"]] if rm else [],
                  assigned_mgr_id=mgr["id"] if rm is rm1 else None, created_at=ago(20))
        ins(cur, "activity_log", actor_user_id=admin["id"], actor_email=admin["email"], entity_type="inventory", entity_id=row["oh_id"], action="stage_changed",
            field="stage", before_value="lead", after_value=stage, created_at=ago(5))
    for city, soc, bhk, area, price, acq in [("Noida", "Seed Heights", 3, 1650, 19000000, 17500000), ("Noida", "Seed Heights", 2, 1150, 12500000, 11500000),
                                              ("Noida", "Lotus Greens Demo", 3, 1700, 22000000, 20000000), ("Gurgaon", "Palm Test Residency", 3, 1800, 33000000, 30500000),
                                              ("Gurgaon", "Palm Test Residency", 2, 1200, 16000000, 14800000), ("Ghaziabad", "Sample Vihar", 2, 1050, 8200000, 7500000)]:
        ins(cur, "oh_pricing", source_sheet="staging", city=city, society=soc, society_norm=soc.lower().replace(" ", ""), bhk=bhk, area_sqft=area, price=price, acq_price=acq)
    ins(cur, "supplycrm_match_decisions", ref_a="OHLND0001", ref_b="OHND9001", verdict="different", snapshot={"note": "staging"}, decided_by=admin["email"])
    return {"users": 6, "inventory": len(leads), "oh_pricing": 6, "activity_log": len(leads), "supplycrm_match_decisions": 1}


# ------------------------------------------------------------------------------------------------------------ Properties
def seed_props(conn):
    from psycopg2.extras import RealDictCursor
    cur = conn.cursor(cursor_factory=RealDictCursor)
    for city, loc, name, mm in [("Noida", "Sector 150", "Seed Heights", "Sector 150"), ("Noida", "Sector 78", "Lotus Greens Demo", "Sector 78"),
                                 ("Gurgaon", "Sector 65", "Palm Test Residency", "Golf Course Ext"), ("Ghaziabad", "Indirapuram", "Sample Vihar", "Indirapuram"),
                                 ("Gurgaon", "Sector 82", "Orchid Fake Towers", "Dwarka Expy")]:
        ins(cur, "master_societies", city=city, locality=loc, society_name=name, micro_market=mm, active=True, latitude=28.5, longitude=77.3, category=1)
    # Who may do what comes from here (services/access.py): email, name, phone, role flags, allowed_forms, supplycrm_access (None = never set =
    # the defaults; {} = nothing), managed_team. Not here, so on the defaults: the CP-only staff (seed_cp).
    booking = ["schedule", "visit", "token-request"]
    people = [
        ("pooja.poc", "Pooja POC", 31, {}, [*booking, "token-deal", "cp-bill", "listing", "pending-request"], None, []),   # the last four forms are closed ones; on two teams
        ("prem.poc", "Prem POC", 32, {}, ["*"], {"tracker": "full"}, []),
        ("mohan.mgr", "Mohan Manager", 33, {"is_manager": True}, booking, None, ["Pooja POC", "Prem POC"]),
        ("staging.admin", "Staging Admin", 1, {"is_admin": True, "is_super": True}, ["*"], None, []),
        ("sahaj.dureja", "Sahaj Dureja", 81, {"is_super": True}, ["*"], None, []),              # super user without the admin flag = still an admin. config.SUPER_ADMINS: may "view as"
        ("plain.admin", "Plain Admin", 83, {"is_admin": True}, ["admin_p"], None, ["Nina Nothing"]),   # no Direct, no CP row. An admin with a team counts as a manager
        ("direct.rm.admin", "Divya Admin-RM", 82, {"is_admin": True}, [], None, []),
        ("rahool", "Rahool Approver", 88, {"is_admin": True}, [], None, []),                       # config.TOKEN_APPROVERS: approves tokens, and is no super admin
        ("maya.mgr", "Maya Manager", 84, {"is_manager": True}, booking, {"tracker": "full", "match_review": "read", "logs": "full"},
         ["Pooja POC", "Gita RM", "Old Colleague"]),                                               # the last name matches nobody
        ("tara.top", "Tara Top-Manager", 85, {"is_top_manager": True}, [*booking, "ama-details", "final"], {"tracker": "full", "approvals": "read", "analytics": "read"}, ["Ravi RM"]),
        ("ravi.rm", "Ravi RM", 3, {}, booking, None, []),                                          # the defaults, with a Direct and a CP row
        ("gita.rm", "Gita RM", 4, {}, ["visit"], {"tracker": "full", "direct": "read", "cp": "full"}, []),
        ("meera.manager", "Meera Manager", 2, {}, [], {"tracker": "read", "direct": "full"}, []),  # a manager in Direct only: an RM here
        ("nina.none", "Nina Nothing", 86, {}, ["visit"], {}, []),
        ("ivan.inactive", "Ivan Inactive", 87, {"is_active": False}, ["visit"], {"tracker": "full", "cp": "full"}, []),   # an active CP row doesn't let him in
    ]
    email, id_of = {name: f"{e}@openhouse.in" for e, name, *_ in people}, {}
    for _, name, phone, flags, forms, may, team in people:
        id_of[name] = ins(cur, "users", email=email[name], name=name, phone="90000000%02d" % phone, allowed_forms=forms, supplycrm_access=may, managed_team=team,
                          can_assign=bool(team), can_visit="visit" in forms, **{"is_active": True, **flags})["id"]
    # The Tracker's own list: sign-in and names only, no rights here any more
    for em, nm, role in [("pooja.poc@openhouse.in", "Pooja POC", "commenter"), ("prem.poc@openhouse.in", "Prem POC", "commenter"),
                         ("mohan.mgr@openhouse.in", "Mohan Manager", "manager"), ("staging.admin@openhouse.in", "Staging Admin", "admin")]:
        ins(cur, "dashboard_users", email=em, name=nm, role=role, added_by="staging")

    visited = dict(schedule_date=TODAY, schedule_time="11:00 AM", schedule_submitted_at=ago(2), visit_submitted_at=NOW)
    # uid, city, society, tower, unit, config, area, ask, assigned_by, extra columns (the stage comes from the timestamps / flags)
    P = [
        ("OHND9001", "Noida", "Seed Heights", "T1", "0701", "3 BHK", 1650, 178, "Pooja POC", dict(lead_id="OHLNC0001", schedule_date=d(2), schedule_time="11:00 AM", schedule_submitted_at=ago(1), field_exec="Pooja POC", source="CP Listing", followup_dates=[{"date": d(0).isoformat(), "set_by": "pooja.poc@openhouse.in", "set_at": ago(2).isoformat()}])),
        ("OHND9002", "Noida", "Seed Heights", "T2", "0804", "2 BHK", 1150, 120, "Pooja POC", dict(schedule_date=d(-3), schedule_submitted_at=ago(6), visit_submitted_at=ago(2), field_exec="Pooja POC", source="Direct", poc_comments="Seller keen, wants 1.3 Cr", poc_comments_at=ago(3), followup_dates=[{"date": d(-4).isoformat(), "set_by": "pooja.poc@openhouse.in", "set_at": ago(6).isoformat()}])),   # follow-up cleared by a later comment
        ("OHND9003", "Noida", "Lotus Greens Demo", "A", "0502", "3 BHK", 1700, 210, "Pooja POC", dict(schedule_submitted_at=ago(9), visit_submitted_at=ago(7), token_submitted_at=ago(3), token_request_email_sent=True, deal_token_amount=200000, offer_price="195", status_override="Negotiation", status_override_at=ago(5), followup_dates=[{"date": d(-1).isoformat(), "set_by": "pooja.poc@openhouse.in", "set_at": ago(4).isoformat()}], is_high_priority=True)),
        ("OHND9004", "Noida", "Lotus Greens Demo", "B", "1105", "2 BHK", 1100, 115, "Prem POC", dict(schedule_submitted_at=ago(20), visit_submitted_at=ago(18), token_submitted_at=ago(14), token_request_email_sent=True, token_deal_submitted_at=ago(13), deal_token_amount=250000, token_approval="approved", token_approval_by="rahool@openhouse.in", token_approval_at=ago(13), guaranteed_sale_price=108, source="Direct", offer_price="108")),
        ("OHGD9005", "Gurgaon", "Palm Test Residency", "T3", "0903", "3 BHK", 1800, 320, "Prem POC", dict(schedule_submitted_at=ago(30), visit_submitted_at=ago(28), token_submitted_at=ago(24), token_request_email_sent=True, token_deal_submitted_at=ago(23), ama_submitted_at=ago(10), ama_date=d(-9), signed_ama_url="https://example.invalid/ama9005.pdf", cp_code="CPSEED01", cp_name="Kiran Partner", cp_phone="9000000041", total_cp_amount=160000, guaranteed_sale_price=305, source="CP Listing", lead_id="OHLGC0002", agreed_brokerage="0.5%")),
        ("OHGD9006", "Gurgaon", "Palm Test Residency", "T4", "1501", "4 BHK", 2400, 450, "Prem POC", dict(schedule_date=d(0), schedule_time="3:00 PM", schedule_submitted_at=ago(1), field_exec="Prem POC", source="Direct", direct_demand_priority=True, pricing_comments="Ask 4.5 Cr vs OH 4.2 Cr; nearby sold 4.1 Cr", pricing_comments_at=ago(1))),
        ("OHGD9007", "Gurgaon", "Palm Test Residency", "T3", "0302", "2 BHK", 1200, 155, "Pooja POC", dict(schedule_submitted_at=ago(12), visit_submitted_at=ago(10), is_dead=True, cancel_reason="Seller withdrew", visit_date_history={"cancelled_on": ago(8).isoformat()}, source="Direct")),
        ("OHGD9008", "Gurgaon", "Orchid Fake Towers", "T1", "1002", "3 BHK", 1750, 260, "Prem POC", dict(schedule_submitted_at=ago(40), visit_submitted_at=ago(38), token_submitted_at=ago(34), token_request_email_sent=True, token_deal_submitted_at=ago(33), deal_token_amount=300000, is_token_refunded=True, status_override="Cancelled Post Token", status_override_at=ago(20), cancel_reason="Buyer backed out", source="Direct")),
        ("OHND9009", "Noida", "Seed Heights", "T3", "0405", "2 BHK", 1180, 125, "Pooja POC", dict(schedule_submitted_at=ago(15), visit_submitted_at=ago(13), status_override="Future Prospect", status_override_at=ago(9), source="Direct", followup_dates=[{"date": d(5).isoformat(), "set_by": "pooja.poc@openhouse.in", "set_at": ago(9).isoformat()}])),
        ("OHND9010", "Noida", "Lotus Greens Demo", "C", "0903", "3 BHK", 1720, 215, "Pooja POC", dict(schedule_submitted_at=ago(50), visit_submitted_at=ago(48), token_submitted_at=ago(44), token_request_email_sent=True, token_deal_submitted_at=ago(43), ama_submitted_at=ago(30), ama_date=d(-29), signed_ama_url="https://example.invalid/ama9010.pdf", pending_request_submitted_at=ago(20), final_submitted_at=ago(5), key_handover_date=d(-5), source="Direct", guaranteed_sale_price=205)),   # handover
        ("OHGZ9011", "Ghaziabad", "Sample Vihar", "C", "0601", "2 BHK", 1050, 78, "Prem POC", dict(schedule_submitted_at=ago(4), visit_submitted_at=ago(2), source="Direct", offer_price="74", poc_comments="Negotiating", poc_comments_at=ago(1))),
        ("OHGZ9012", "Ghaziabad", "Sample Vihar", "D", "0203", "3 BHK", 1450, 99, "Prem POC", dict(schedule_date=d(1), schedule_time="10:00 AM", schedule_submitted_at=ago(0, 3), field_exec="Prem POC", source="CP Listing", lead_id="OHLGHC0003")),
        ("OHND9013", "Noida", "Seed Heights", "T2", "1203", "3 BHK", 1660, 182, "Pooja POC", dict(schedule_submitted_at=ago(3), visit_submitted_at=ago(1), source="Direct", is_high_priority=True, followup_dates=[{"date": d(-2).isoformat(), "set_by": "pooja.poc@openhouse.in", "set_at": ago(3).isoformat()}, {"date": "", "set_by": "pooja.poc@openhouse.in", "set_at": ago(1).isoformat()}])),   # follow-up set then cleared
        ("OHND9014", "Noida", "Lotus Greens Demo", "A", "0101", "2 BHK", 1090, 112, "Prem POC", dict(source="Direct")),                       # nothing scheduled yet
        ("OHGD9015", "Gurgaon", "Orchid Fake Towers", "T2", "0602", "3 BHK", 1760, 255, "Prem POC", dict(schedule_submitted_at=ago(7), visit_submitted_at=ago(5), token_submitted_at=ago(1), token_request_email_sent=True, source="Direct", deal_token_amount=250000)),   # token requested, not yet approved
        # one flat each for the people who had none, its visit done today (this week and this month on any day): own / team / all
        ("OHND9016", "Noida", "Seed Heights", "T5", "0606", "3 BHK", 1655, 181, "Ravi RM", dict(visited, field_exec="Ravi RM", source="CP Listing", lead_id="OHLNC0011")),
        ("OHGD9017", "Gurgaon", "Palm Test Residency", "T5", "1207", "3 BHK", 1805, 325, "Gita RM", dict(visited, field_exec="Gita RM", source="CP Listing", lead_id="OHLGC0013")),
        ("OHND9018", "Noida", "Lotus Greens Demo", "D", "0808", "3 BHK", 1705, 212, "Meera Manager", dict(visited, field_exec="Meera Manager", source="Direct")),
        ("OHGZ9019", "Ghaziabad", "Sample Vihar", "E", "0404", "2 BHK", 1055, 79, "Nina Nothing", dict(visited, field_exec="Nina Nothing", source="Direct")),
        ("OHGD9020", "Gurgaon", "Orchid Fake Towers", "T3", "0505", "2 BHK", 1250, 190, "Ivan Inactive", dict(visited, field_exec="Gita RM", source="Direct")),   # Gita's managers see it, Gita doesn't
        ("OHND9021", "Noida", "Seed Heights", "T6", "1010", "4 BHK", 2100, 260, "Mohan Manager", dict(visited, field_exec="Mohan Manager", source="Direct")),
        ("OHGD9022", "Gurgaon", "Orchid Fake Towers", "T4", "1404", "4 BHK", 2300, 340, "Maya Manager", dict(visited, field_exec="Maya Manager", source="Direct")),
        ("OHGZ9023", "Ghaziabad", "Sample Vihar", "F", "0909", "3 BHK", 1460, 101, "Tara Top-Manager", dict(visited, field_exec="Tara Top-Manager", source="Direct")),
    ]
    for uid, city, soc, tower, unit, cfg, area, ask, poc, extra in P:
        ins(cur, "properties", uid=uid, city=city, locality="Test Sector", society_name=soc, tower_no=tower, unit_no=unit, configuration=cfg, area_sqft=area,
            demand_price=ask, assigned_by=poc, contact_no="90000000%02d" % (50 + int(uid[-2:])), owner_broker_name="Owner " + uid[-2:], created_at=ago(60), **extra)
        if extra.get("visit_submitted_at") == NOW:
            ins(cur, "activity_logs", uid=uid, action="visit_submitted", category="visit", actor_email=email[poc], actor_name=poc, details={"seed": True}, created_at=IST_NOW, dashboard="Forms")
    # Price checks: flat, who has it (somebody without a visit in that micro market; None = nobody yet), created, brokers done, band when submitted
    size = {uid: (area, ask) for uid, *_, area, ask, _, _ in P}
    checks = [("OHND9002", "Prem POC", ago(2), 1, None), ("OHND9016", "Gita RM", NOW, 4, None), ("OHGD9017", "Ravi RM", NOW, 0, None), ("OHND9018", "Nina Nothing", NOW, 0, None),
              ("OHGZ9019", "Pooja POC", NOW, 2, None), ("OHGD9022", "Meera Manager", NOW, 0, None), ("OHGD9020", None, NOW, 0, None),
              ("OHGD9008", "Pooja POC", ago(37), 5, (14200, 15100, "high"))]                       # 9002 is late, 9016 lacks one broker, 9008 is done
    for uid, who, created, brokers, band in checks:
        low, high, sure = band or (None, None, None)
        ins(cur, "supplycrm_price_checks", uid=uid, assigned_to=id_of.get(who), created_at=created, psf_low=low, psf_high=high, confidence=sure, submitted_at=created + timedelta(days=1) if band else None)
        for i in range(brokers):
            area, ask = size[uid]
            ins(cur, "supplycrm_price_check_listings", uid=uid, created_at=created, url=f"https://example.invalid/{uid}/{i + 1}", broker_name=f"Broker {i + 1}", broker_phone=f"91{uid[-4:]}000{i + 1}",
                area_sqft=area, asking_price=ask * 100_000, quoted_price=ask * (97 + i) * 1000)
    for uid, note, who in [("OHND9002", "Seller wants quick closure, flexible on price.", "Pooja POC"), ("OHND9003", "Token discussed on call, cheque next week.", "Pooja POC"),
                           ("OHGD9005", "AMA signed; CP brokerage to be billed.", "Prem POC"), ("OHGD9007", "Cancelled: seller changed mind.", "Pooja POC")]:
        ins(cur, "property_notes", uid=uid, kind="poc", note_date=d(-1), note=note, author_email=who.split()[0].lower() + ".poc@openhouse.in", author_name=who, source="dashboard")
    for uid, action, cat, actor, dash in [("OHND9002", "visit_submitted", "visit", "Pooja POC", "Forms"), ("OHND9003", "email_token_request", "token", "Pooja POC", "Forms"),
                                           ("OHGD9005", "ama_signed", "ama", "Prem POC", "Forms"), ("OHND9002", "poc_comment", "comment", "Pooja POC", "Supply Tracker"),
                                           ("OHGD9007", "visit_cancelled", "visit", "Pooja POC", "Supply Tracker")]:
        ins(cur, "activity_logs", uid=uid, action=action, category=cat, actor_email=actor.split()[0].lower() + ".poc@openhouse.in", actor_name=actor,
            details={"seed": True}, created_at=ist_ago(2), dashboard=dash)
    # the properties trigger made cp_inventory_status rows from lead_id; these flats point at CP submissions (OHLNC0001 is a valid CP id)
    cur.execute("SELECT uid, cp_id, valid_cp_id FROM cp_inventory_status WHERE valid_cp_id")
    valid = [r["uid"] for r in cur.fetchall()]
    cur.execute("SELECT count(*) AS n FROM cp_inventory_status")
    return {"master_societies": 5, "users": len(people), "dashboard_users": 4, "properties": len(P), "property_notes": 4,
            "activity_logs": 5 + sum(x[-1].get("visit_submitted_at") == NOW for x in P), "supplycrm_price_checks": len(checks), "supplycrm_price_check_listings": sum(c[3] for c in checks),
            "cp_inventory_status": cur.fetchone()["n"], "_valid_cp_ids": valid}


# ------------------------------------------------------------------------------------------------------------------- CP
def seed_cp(conn):
    from psycopg2.extras import RealDictCursor
    cur = conn.cursor(cursor_factory=RealDictCursor)
    city = {n: ins(cur, "cities", name=n, rm_name="Seed RM", rm_phone="9000000061")["id"] for n in ("Noida", "Gurgaon", "Ghaziabad")}
    rm = ins(cur, "rms", name="Rita CP-RM", phone="9000000062", email="rita.rm@openhouse.in", is_active=True, city_id=city["Noida"], city="Noida", is_manager=False)
    mgr = ins(cur, "rms", name="Manoj CP-Manager", phone="9000000063", email="manoj.mgr@openhouse.in", is_active=True, city_id=city["Noida"], city="Noida", is_manager=True)
    cur.execute("UPDATE rms SET manager_ids = %s WHERE id = %s", ([mgr["id"]], rm["id"]))     # a CP manager with nobody below him sees nothing
    ravi = ins(cur, "rms", name="Ravi RM", phone="9000000003", email="ravi.rm@openhouse.in", is_active=True, city_id=city["Noida"], city="Noida", is_manager=False)
    gita = ins(cur, "rms", name="Gita RM", phone="9000000004", email="gita.rm@openhouse.in", is_active=True, city_id=city["Gurgaon"], city="Gurgaon", is_manager=False)
    ins(cur, "rms", name="Ivan Inactive", phone="9000000087", email="ivan.inactive@openhouse.in", is_active=True, city_id=city["Gurgaon"], city="Gurgaon", is_manager=False)
    ins(cur, "rms", name="Vera CP-Viewer", phone="9000000064", email="vera.viewer@openhouse.in", is_active=True, city_id=city["Noida"], city="Noida", is_viewer=True)
    cp1 = ins(cur, "channel_partners", cp_code="CPSEED01", name="Kiran Partner", phone="9000000041", company="Kiran Realty", city_id=city["Gurgaon"], city="Gurgaon", is_active=True, role="cp", rm_id=rm["id"])
    cp2 = ins(cur, "channel_partners", cp_code="CPSEED02", name="Lata Partner", phone="9000000042", company="Lata Estates", city_id=city["Noida"], city="Noida", is_active=True, role="cp", rm_id=rm["id"])
    ins(cur, "channel_partners", cp_code="CPADMIN1", name="Staging CP Admin", phone="9000000043", is_active=True, is_admin=True, role="admin", email="staging.admin@openhouse.in")
    soc = {n: ins(cur, "societies_irr", name=n, city_id=city[c], city=c)["id"] for n, c in [("Seed Heights", "Noida"), ("Palm Test Residency", "Gurgaon"), ("Sample Vihar", "Ghaziabad")]}
    ins(cur, "society_rm_mappings", society_id=soc["Seed Heights"], rm_id=rm["id"], society="Seed Heights")
    S = [  # cp, society, city, tower, unit, bhk, sqft, ask, status, public_id, forms_uid, reason
        (cp2, "Seed Heights", "Noida", "T1", "0701", 3, 1650, 17800000, "Visit Scheduled", "OHLNC0001", "OHND9001", None),
        (cp1, "Palm Test Residency", "Gurgaon", "T3", "0903", 3, 1800, 32000000, "Offer", "OHLGC0002", "OHGD9005", None),
        (cp1, "Sample Vihar", "Ghaziabad", "D", "0203", 3, 1450, 9900000, "Visit Scheduled", "OHLGHC0003", "OHGZ9012", None),
        (cp2, "Seed Heights", "Noida", "T2", "0501", 2, 1150, 12500000, "Submitted", "OHLNC0004", None, None),
        (cp2, "Seed Heights", "Noida", "T3", "0911", 3, 1650, 18200000, "Visit Requested", "OHLNC0005", None, None),
        (cp1, "Palm Test Residency", "Gurgaon", "T4", "0402", 2, 1210, 15000000, "Price Rejected", "OHLGC0006", None, "Price too high"),
        (cp2, "Seed Heights", "Noida", "T4", "1102", 3, 1700, 19000000, "Visit Completed", "OHLNC0007", None, None),
        (cp1, "Palm Test Residency", "Gurgaon", "T1", "1501", 4, 2400, 41000000, "Closure", "OHLGC0008", None, None),
        (cp1, "Sample Vihar", "Ghaziabad", "A", "0101", 2, 1050, 7200000, "Rejected", "OHLGHC0009", None, "Dead - Sold"),
        (cp2, "Seed Heights", "Noida", "T2", "0302", 2, 1150, 12100000, "Visit Cancelled", "OHLNC0010", None, None),
        (cp2, "Seed Heights", "Noida", "T5", "0606", 3, 1655, 18100000, "Visit Completed", "OHLNC0011", "OHND9016", None),
        (cp2, "Seed Heights", "Noida", "T7", "0209", 2, 1160, 12300000, "Submitted", "OHLNC0012", None, None),
        (cp1, "Palm Test Residency", "Gurgaon", "T5", "1207", 3, 1805, 32500000, "Visit Completed", "OHLGC0013", "OHGD9017", None),
        (cp1, "Palm Test Residency", "Gurgaon", "T2", "0708", 2, 1215, 15200000, "Submitted", "OHLGC0014", None, None),
    ]
    whose = {"OHLNC0011": ravi, "OHLNC0012": ravi, "OHLGC0013": gita, "OHLGC0014": gita}      # the others are Rita's
    for i, (cp, socn, c, tower, unit, bhk, sqft, ask, status, pid, fuid, reason) in enumerate(S):
        mine, sent, moved = whose.get(pid, rm), ago(max(25 - i * 3, 1)), ago(max(20 - i * 3, 0))
        s = ins(cur, "submissions", cp_id=cp["id"], society_id=soc[socn], society_name=socn, society=socn, city=c, city_id=city[c], tower=tower, unit_no=unit, bhk=bhk, sqft=sqft,
                asking_price=ask, status=status, status_reason=reason, public_id=pid, forms_uid=fuid, seller_name="CP Seller %d" % (i + 1), seller_phone="-", submitted_at=sent,
                listing_rm_id=mine["id"], assigned_rm_id=rm["id"], field_exec_name=(mine["name"] if pid in whose else "Pooja POC") if fuid else None)
        ins(cur, "submission_events", submission_id=s["id"], actor_cp_id=cp["id"], kind="status", from_status=None, to_status="Submitted", created_at=sent)
        if status not in ("Submitted",):
            ins(cur, "submission_events", submission_id=s["id"], actor_rm_id=mine["id"], kind="status", from_status="Submitted", to_status=status, created_at=moved)
    ins(cur, "activity_log", actor_id=rm["id"], actor_type="rm", action="login", category="auth", dashboard="CP Portal", details={"seed": True})
    return {"cities": 3, "rms": 6, "channel_partners": 3, "societies_irr": 3, "society_rm_mappings": 1, "submissions": len(S),
            "submission_events": len(S) + sum(1 for row in S if row[8] != "Submitted"), "activity_log": 1}


def main():
    guard()
    out = {}
    for key, fn in (("direct", seed_direct), ("props", seed_props), ("cp", seed_cp)):
        conn = psycopg2.connect(URLS[key])
        try:
            with conn:
                with conn.cursor() as cur:
                    for m in MIGRATIONS[key]:
                        cur.execute((MIG / m).read_text())
                truncate(conn)
                out[key] = fn(conn)
        finally:
            conn.close()
    valid = out["props"].pop("_valid_cp_ids")
    for k, v in out.items():
        print(f"{k}: " + ", ".join(f"{t}={n}" for t, n in v.items()))
    print("cp_inventory_status with valid_cp_id:", valid)
    print("""uids: OHND9001 scheduled + CP-linked (OHLNC0001) + follow-up due today | OHND9002 visit done, follow-up cleared by a later comment |
  OHND9003 token requested + Negotiation override + starred + overdue follow-up | OHND9004 token approved | OHGD9005 AMA signed + CP deal (CPSEED01) |
  OHGD9006 scheduled today + direct_demand_priority + pricing comments | OHGD9007 is_dead (visit cancelled) | OHGD9008 Cancelled Post Token (is_token_refunded) |
  OHND9009 Future Prospect | OHND9010 handover | OHGZ9011 visit done + offer | OHGZ9012 CP-linked scheduled | OHND9013 follow-up set then cleared + starred |
  OHND9014 no visit | OHGD9015 token requested, approval pending. The Direct lead for Seed Heights T1 0701 is the same flat as OHND9001 / CP OHLNC0001 (match review).
  OHND9016-9023: one flat each, visited today, for Ravi, Gita, Meera, Nina, Ivan (Gita went), Mohan, Maya, Tara. 8 price checks, 14 CP submissions.
People (all @openhouse.in; what each may do = supplycrm_access, never set = Supply Tracker and CP read):
  admins    staging.admin (super; Direct + CP admin) | sahaj.dureja (super; Direct admin; may "view as") | plain.admin (no Direct, no CP row; team Nina) | direct.rm.admin (Direct rm)
  managers  mohan.mgr (never set; Pooja, Prem) | maya.mgr (Tracker + Logs full, Team + Match review read; Pooja, Gita, a name nobody has) | tara.top (top manager; Tracker full, Approvals + Analytics read; Ravi)
  RMs       pooja.poc (never set) | prem.poc (Tracker full) | ravi.rm (never set; Direct + CP rows) | gita.rm (Tracker full, Direct read, CP full; both rows)
            meera.manager (Tracker read, Direct full; a manager in Direct only) | nina.none (nothing: Home only) | ivan.inactive (off in Forms, active in CP: refused)
  no Forms row  rita.rm (CP rm) | manoj.mgr (CP manager, Rita below him) | vera.viewer (CP viewer)""")


if __name__ == "__main__":
    main()
