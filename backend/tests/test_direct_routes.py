"""Self-check: Direct's lead, user, visit, Home, telephony, AI-call and inbound sync APIs are all at /api/direct/..., and our own routes did not move.
Run: python -m backend.tests.test_direct_routes"""
from backend import direct
from backend.app import create_app

MODULES = ("activity", "geo", "home", "post-token", "presets", "users", "visits", "inventory", "bonvoice", "ai-calls", "sync")

# Taken from the decorators in Direct's backend/api/ (5ac2347). Not here on purpose: POST /visits/forms-webhook (no caller), and
# GET activity, activity/export, activity/filters (Direct's Logs page was not ported; our Logs page is the one view of the log).
EXPECTED = """
GET    activity/user-report
GET    activity/user-report/analytics
GET    activity/user-report/days
GET    activity/user-report/leads
GET    geo/city-boundary
GET    geo/society-coords
GET    geo/micro-markets
GET    home/summary
GET    home/summary/quick
GET    home/summary/stages
GET    home/summary/visits
GET    home/task-tracking
GET    home/rm-stage-counts
GET    post-token/counts
GET    presets
PUT    presets
GET    users/profile
GET    users
GET    users/master-areas
POST   users
PATCH  users/<int:user_id>
POST   users/recompute-societies
GET    users/clashed-societies
GET    visits/field-execs
GET    visits/assignees
GET    visits/society-units
POST   visits/schedule
POST   visits/cancel
POST   visits/reschedule
GET    inventory
GET    inventory/badges
GET    inventory/ids
GET    inventory/export
GET    inventory/societies
GET    inventory/counts
GET    inventory/notifications
PUT    inventory/<oh_id>/assigned-rms
POST   inventory/bulk-update
POST   inventory/bulk-unarchive
POST   inventory/society-fix
GET    inventory/society-fixes
DELETE inventory/society-fixes/<int:fix_id>
POST   inventory/supply-sync
POST   inventory/cp-match-scan
POST   inventory/assign-missing
GET    inventory/rm-options
GET    inventory/<oh_id>
GET    inventory/<oh_id>/cp-matches
GET    inventory/<oh_id>/cp-matches/<int:sub_id>
GET    inventory/<oh_id>/visible-rms
POST   inventory
POST   inventory/<oh_id>/notes
POST   inventory/<oh_id>/unarchive
PATCH  inventory/<oh_id>
POST   bonvoice/call
GET    bonvoice/webhook
POST   bonvoice/webhook
POST   bonvoice/calls/sync
GET    bonvoice/calls
GET    bonvoice/calls/actors
GET    bonvoice/incoming
POST   bonvoice/incoming/ack
GET    bonvoice/leads/<oh_id>/calls
GET    bonvoice/meeting-calls/<call_id>
POST   ai-calls/ingest
GET    ai-calls
GET    ai-calls/facets
GET    ai-calls/<int:call_pk>
POST   ai-calls/convert
POST   sync/sheet
POST   sync/oh-pricing
"""


def rules(app) -> set:
    return {(m, r.rule) for r in app.url_map.iter_rules() for m in r.methods - {"HEAD", "OPTIONS"}}


def test_direct_routes():
    want = {(m, "/api/direct/" + p) for m, p in (line.split() for line in EXPECTED.strip().splitlines())}
    got = {(m, r) for m, r in rules(create_app())
           if r.startswith("/api/direct/") and r.split("/")[3] in MODULES}
    assert got == want, {"missing": sorted(want - got), "extra": sorted(got - want)}


def test_logs_routes_left_out():
    """Direct's activity list, export and filters answer 404 (only the reports' /user-report* routes are kept)."""
    client = create_app().test_client()
    for path in ("", "/export", "/filters"):
        assert client.get("/api/direct/activity" + path).status_code == 404, path


def test_no_stray_direct_module():
    """Every /api/direct/ rule is one of the copied modules or the sign-in adapter: a /api/direct/tickets or /dialer fails here."""
    firsts = {r.split("/")[3] for _, r in rules(create_app()) if r.startswith("/api/direct/")}
    assert firsts <= set(MODULES) | {"auth"}, sorted(firsts - set(MODULES) - {"auth"})


def test_our_routes_unmoved():
    after = rules(create_app())
    real, direct.register = direct.register, lambda app: None
    try:
        before = rules(create_app())
    finally:
        direct.register = real
    assert before == {(m, r) for m, r in after if not r.startswith("/api/direct/")}
    assert not [r for _, r in before if r.startswith("/api/direct/")]


if __name__ == "__main__":
    test_direct_routes()
    test_logs_routes_left_out()
    test_no_stray_direct_module()
    test_our_routes_unmoved()
    print("ok")
