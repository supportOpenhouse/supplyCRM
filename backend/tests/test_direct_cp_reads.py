"""Every read behind the copied Direct and CP screens, made by a Supply CRM admin with no row in either section (throwaway DB).
That admin runs the copied code with no id of their own (direct/api/auth.py, cp/auth.py), which no Direct or CP login ever had, so
each GET route is called on seeded data: no crash, no sign-out (a 401 ends the whole session), nothing written, and the same answer
as the section's own admin gets. The screens' own calls are read from their source, so a new one is checked too, or fails here
until it has sample arguments. Prints the routes it swept. Run: python -m backend.tests.test_direct_cp_reads"""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend import cp
from backend.app import create_app
from backend.tests import throwaway
from backend.tests.test_people import seed_direct_user, seed_forms_user, seed_rm
from backend.tests.throwaway import Json, bearer, seed, snapshot

throwaway.use()
throwaway.no_http()
app = create_app()
client = app.test_client()
routes = app.url_map.bind("localhost")
FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"
NEW, OWN = "new@openhouse.in", "own@openhouse.in"        # our admin with no row there; the section's own admin
NOW = datetime.now(timezone.utc)
FROM, TO = (NOW - timedelta(days=7)).date().isoformat(), (NOW + timedelta(days=1)).date().isoformat()


# ── what the screens call, from their source ──

def route_of(literal: str, section: str) -> str:
    """'/api/inventory/${id}/calls?x=${y}' -> the route it reaches. A ${…} that doesn't follow a slash only adds the query."""
    path = re.split(r"\?|(?<!/)\$\{", literal)[0]
    path = re.sub(r"\$\{[^}]*\}", "1", path)
    return routes.match(f"/api/{section}/{path.removeprefix('/api').lstrip('/')}", "GET", return_rule=True)[0].rule


def sources(folder: str) -> str:
    return "\n".join(f.read_text() for f in sorted((FRONTEND / folder).rglob("*.js*")) if f.name != "client.js")


def direct_screens() -> set[str]:
    return {route_of(m[1], "direct") for m in re.finditer(r"\bapi\s*\.(?:get|download)\(\s*['\"`]([^'\"`]*)", sources("direct"))}


def cp_screens() -> set[str]:
    """CP's screens call helpers (api.adminListRms()): the GET ones of cp/api/client.js, by name, plus its CSV download."""
    file = (FRONTEND / "cp/api/client.js").read_text()
    body = file[file.index("export const api = {"):file.index("export async function downloadAdminCsv")]
    body = re.sub(r"^ *//.*$", "", re.sub(r"/\*.*?\*/", "", body, flags=re.S), flags=re.M)
    helpers = dict(re.findall(r"^  (\w+): (.*?)(?=^  \w+[:,]|^\};)", body, re.S | re.M))
    used = {m[1] for m in re.finditer(r"\bapi\s*\.(\w+)", sources("cp"))} - {"js"}      # "api.js" in an import
    assert used <= set(helpers), used - set(helpers)
    reads = {re.search(r"request\(\s*(['`])(.*?)\1", helpers[n], re.S)[2] for n in used if "method:" not in helpers[n]}
    csv = re.search(r"cp\.download\(`\$\{API_BASE\}([^`]*)`", file)[1]
    return {route_of(x, "cp") for x in reads | {csv}}


# ── the data ──

def world() -> dict:
    """One lead per stage with its RM, notes, prices, calls and an AI call; a CP board with one card that matches the first lead."""
    throwaway.reset()
    seed_forms_user(NEW, name="New", is_admin=True)
    seed_forms_user(OWN, name="Own", supplycrm_access={"direct": "read", "cp": "read"})
    seed("props", "users", email="exec@openhouse.in", name="Exec", phone="9000000020", is_active=True, can_visit=True, can_assign=True)
    seed("props", "master_societies", society_name="Palm Grove", city="Noida", locality="Sector 50", micro_market="Central")
    seed("props", "properties", uid="U1", city="Noida", society_name="Palm Grove", tower_no="A", unit_no="101", lead_id="OHLND0005", schedule_date=FROM)

    rm = seed_rm("rm@openhouse.in", name="Cp Rm", phone="9000000002", city="Noida")
    seed("cp", "channel_partners", cp_code="ADMIN", name="Own", phone="9000000001", email=OWN, role="admin", is_admin=True)
    partner = seed("cp", "channel_partners", cp_code="CP0001", name="Partner", phone="9800000001", role="cp", city="Noida", rm_id=rm["id"])
    sub = seed("cp", "submissions", cp_id=partner["id"], society_name="Palm Grove", society="Palm Grove", city="Noida", tower="A", unit_no="101", floor="1", bhk=3,
               sqft=1500, asking_price=15000000, status="Submitted", public_id="OHLNC0001", forms_uid="U1", collated_match=True,
               match_details=Json([{"source": "inventory", "id": "OHLND0001", "match_type": "perfect"}]))
    seed("cp", "submission_events", submission_id=sub["id"], kind="comment", text="hello", actor_rm_id=rm["id"])

    seed("direct", "oh_id_counter", city_code="N", counter=50, suffix="")
    own = seed_direct_user(OWN, role="admin", name="Own", phone="9000000010")
    mgr = seed_direct_user("mgr@openhouse.in", role="manager", name="Mgr", cities=["Noida"], phone="9000000011")
    drm = seed_direct_user("drm@openhouse.in", role="rm", name="Direct Rm", cities=["Noida"], society=["Palm Grove"], micro_market=["Central"],
                           manager_ids=[mgr["id"]], phone="9000000012")
    stages = ("lead", "active", "qualified", "follow_up", "visit_scheduled", "pipeline", "rejected", "lead")
    for n, stage in enumerate(stages, 1):
        oh = f"OHLND{n:04d}"
        seed("direct", "inventory", oh_id=oh, city="Noida", locality="Sector 50", society="Palm Grove", tower="A", unit_no="101", floor="1", bedrooms=3,
             area_sqft=1500, price=15000000, seller_name="Seller", seller_phone="9111111111", listing_link=f"https://x/{n}", stage=stage,
             assigned_rm_ids=[drm["id"]] if n < 8 else [], follow_up_at=FROM if stage == "follow_up" else None, cp_match="perfect" if n == 1 else None,
             cp_match_ids=Json([{"id": sub["id"], "match": "perfect"}]) if n == 1 else None, consider_deleted=n == 8,
             note_thread=Json([{"body": "called", "at": NOW.isoformat(), "by": "Direct Rm"}]))
        seed("direct", "activity_log", actor_user_id=drm["id"], actor_email="drm@openhouse.in", entity_type="inventory", entity_id=oh, action="stage_change",
             field="stage", before_value="lead", after_value=stage)
    seed("direct", "oh_pricing", source_sheet="N", city="Noida", society="Palm Grove", society_norm="palm grove", bhk=3, area_sqft=1500, price=14000000)
    seed("direct", "call_logs", call_id="c1", leg="A", oh_id="OHLND0001", direction="incoming", source_number="9111111111", destination_number="9000000012",
         answered=True, status="ANSWERED", placed_by="drm@openhouse.in", start_at=NOW, end_at=NOW + timedelta(seconds=40), raw=Json({}))
    meeting = seed("direct", "meeting_app_calls", id="11111111-1111-1111-1111-111111111111", rm_user_id=drm["id"], rm_email="drm@openhouse.in", call_type="out",
                   other_number10="9111111111", started_at=NOW, received_at=NOW, duration_seconds=30, oh_id="OHLND0001")
    ai = seed("direct", "ai_calls", call_id="x1", phone="+919111111111", city="Noida", society="Palm Grove", called_at=NOW, outcome="connected",
              call_tag="want_to_sell", lead_stage="hot", campaign="c", raw=Json({}))
    return {"oh_id": "OHLND0001", "sub_id": sub["id"], "sid": sub["id"], "cp_id": partner["id"], "society_id": 1, "call_id": meeting["id"], "call_pk": ai["id"],
            "rm": drm["id"], "own": own["id"], "cp_rm": rm["id"]}


def queries(ids: dict) -> dict[str, list[str]]:
    """The query strings the screens send, per route ("" = none). A route that isn't here is called without one."""
    board = f"q=palm&city=Noida&stage=lead,active,qualified&sort=price&dir=asc&rm_id={ids['rm']}&limit=50&offset=0"
    period, card = f"from={FROM}&to={TO}", f"city=Noida&search=palm&bhk=3&date_from={FROM}&date_to={TO}&rm_id={ids['cp_rm']}"
    return {"/api/direct/inventory": ["", board, "deleted=all", "deleted=only", "q=9111111111"],
            "/api/direct/inventory/counts": ["", board + "&with_reasons=1", "rm_id=none"],
            "/api/direct/inventory/badges": ["ids=OHLND0001,OHLND0005&flags=visit_overdue", "ids=OHLND0001&flags=active_today"],
            "/api/direct/inventory/ids": ["", board], "/api/direct/inventory/export": ["", board], "/api/direct/inventory/societies": ["city=Noida"],
            "/api/direct/geo/city-boundary": ["city=Noida"], "/api/direct/visits/society-units": ["society=Palm+Grove"],
            "/api/direct/users": ["", "role=rm"], "/api/direct/users/profile": ["", f"user_id={ids['rm']}"],
            "/api/direct/home/rm-stage-counts": ["", f"assigned_from={FROM}&assigned_to={TO}"],
            "/api/direct/bonvoice/calls": ["limit=50&offset=0", "q=seller&answered=true&duration=%3C1+min&source=bonvoice", "placed_by=drm@openhouse.in",
                                           "source=meeting_app"],
            "/api/direct/ai-calls": ["limit=50&offset=0", f"q=palm&lead_stage=hot&call_tag=want_to_sell&outcome=connected&campaign=c&status=new&{period}"],
            "/api/direct/activity/user-report": [period, period + "&users=drm@openhouse.in"],
            "/api/direct/activity/user-report/analytics": [period, period + "&users=drm@openhouse.in"],
            "/api/direct/activity/user-report/days": [f"{period}&email={e}" for e in ("drm@openhouse.in", NEW)],
            "/api/direct/activity/user-report/leads": [f"email=drm@openhouse.in&date={NOW.date()}"],
            "/api/cp/admin/submissions": ["", "limit=15", "all=true", card, "skip_counts=true&status=Submitted&offset=0", "invalid_rm=true"],
            "/api/cp/admin/submissions.csv": ["", card], "/api/cp/admin/rms": ["", "include_inactive=true"], "/api/cp/admin/cps": ["q=part&limit=20", "q=part&city=Noida"],
            "/api/cp/admin/properties/by-society": ["society_name=Palm+Grove"], "/api/cp/societies": ["", "search=palm&limit=15&city=Noida"]}


# ── the sweep ──

# Not a signed-in person's reads: the partner side (off), CP's sheet exports (their own token), the call provider's webhook check.
NOT_OURS = ("/api/cp/sync/", "/api/direct/bonvoice/webhook")
# About the caller themselves, so the two admins' answers differ.
OWN_ONLY = {"/api/direct/auth/me", "/api/direct/users/profile", "/api/direct/bonvoice/incoming", "/api/cp/me"}
MISSING = {"/api/direct/users/profile": {"error": "user not found"}}      # the route's own 404: My profile of someone with no Direct user


def sweep(section: str, screens: set[str]) -> None:
    ids = world()
    asks = queries(ids)
    ours = sorted(r.rule for r in app.url_map.iter_rules() if "GET" in r.methods and r.rule.startswith(f"/api/{section}/") and not r.rule.startswith(NOT_OURS)
                  and r.endpoint.split(".")[0] not in cp.PARTNER_BLUEPRINTS and r.endpoint not in cp.PARTNER_ENDPOINTS)
    assert len(screens) > 10 and screens <= set(ours), screens - set(ours)
    before, bad = snapshot(), []
    for rule in ours:
        path = re.sub(r"<(?:\w+:)?(\w+)>", lambda m: str(ids[m[1]]), rule)
        for query in asks.get(rule, [""]):
            url = path + ("?" + query if query else "")
            r, own = (client.get(url, headers=bearer(e)) for e in (NEW, OWN))
            want = (404, MISSING[rule]) if rule in MISSING and not query else (200, None)
            if r.status_code != want[0] or want[1] and r.get_json() != want[1]:
                bad.append((url, r.status_code, r.get_data(as_text=True)[:200]))
            elif rule not in OWN_ONLY and r.data != own.data:
                bad.append((url, "not what the section's own admin gets", r.get_data(as_text=True)[:200], own.get_data(as_text=True)[:200]))
    assert not bad, "\n".join(map(str, bad))
    assert snapshot() == before, f"a {section} read wrote"
    print(f"{section}: {len(ours)} GET routes swept, {len(screens)} of them called by the screens (*):")
    print("\n".join(f"  {'*' if r in screens else ' '} {r}  {' | '.join(asks.get(r, []))}" for r in ours))


def test_direct():
    sweep("direct", direct_screens())


def test_cp():
    sweep("cp", cp_screens())


if __name__ == "__main__":
    test_direct()
    test_cp()
    throwaway.reset()
    print("ok")
