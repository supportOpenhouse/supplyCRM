"""Self-check: CP Inventory Portal's APIs (staff: the board and its actions; partner, OTP sign-in, relay and sync) are all
at /api/cp/..., nothing else of CP's is (no tickets), CP's JSON error answers and upload cap hold on CP's paths only, and
our own routes did not move.
Run: python -m backend.tests.test_cp_routes"""
from flask import abort

from backend import cp
from backend.app import create_app

# Taken from the decorators in CP's backend/routes/{admin,filter_presets,societies,media,meta,health,auth_routes,submissions,
# relay,sync}.py (1a384fe), CP's "/api" prefix rewritten to "/api/cp". routes/tickets.py is not copied (tickets stay in CP).
EXPECTED = """
GET    admin/submissions
GET    admin/submissions/invalid-rm
GET    admin/submissions/by-date
GET    admin/submissions/<int:sid>
GET    admin/direct-inventory/<oh_id>
POST   admin/submissions/<int:sid>/status
POST   admin/submissions/<int:sid>/counter-offer
POST   admin/submissions/<int:sid>/comment
PATCH  admin/submissions/<int:sid>
DELETE admin/submissions/<int:sid>
PATCH  admin/submissions/<int:sid>/cp
GET    admin/field-execs
GET    admin/properties/by-society
POST   admin/submissions/<int:sid>/schedule-visit
POST   admin/submissions/<int:sid>/reschedule-visit
POST   admin/submissions/<int:sid>/cancel-visit
POST   admin/submissions/bulk-schedule-visit
GET    admin/cp/<int:cp_id>/submissions
GET    admin/submissions.csv
GET    admin/rms
PATCH  admin/channel-partners/<int:cp_id>/rm
POST   admin/submissions/bulk-status
POST   admin/cp/<int:cp_id>/notes
DELETE admin/cp/notes/<int:note_id>
GET    admin/cps
POST   admin/impersonate-cp/<int:cp_id>
POST   admin/submissions/on-behalf
POST   admin/cps/bulk-reassign-rm
PATCH  admin/submissions/<int:sid>/listing-rm
POST   admin/submissions/bulk-reassign-listing-rm
GET    admin/staff-users
POST   admin/staff-users
PATCH  admin/staff-users/<source>/<int:user_id>
POST   admin/staff-users/<source>/<int:user_id>/force-logout
POST   admin/staff-users/force-logout-all
GET    admin/activity-log
GET    admin/activity-log/facets
GET    presets
PUT    presets
GET    societies
GET    societies/<int:society_id>/inventory
POST   media/upload
GET    my-rm
GET    rm-contacts
GET    health
GET    version
POST   auth/send-otp
POST   auth/verify-otp
POST   auth/logout
POST   auth/phone-login
GET    me
GET    submissions/stats
GET    submissions
GET    submissions/search
GET    submissions/<int:sid>
POST   submissions
POST   check-duplicate
POST   submissions/<int:sid>/withdraw
POST   submissions/<int:sid>/counter-offer-response
PATCH  submissions/<int:sid>/asking-price
GET    submissions/<int:sid>/events
GET    submissions/<int:sid>/rm-options
POST   submissions/<int:sid>/media
DELETE submissions/<int:sid>/media/video
POST   submissions/<int:sid>/book-visit
POST   relay/submissions/on-behalf
POST   sync/collated-data
GET    sync/collated-data/stats
POST   sync/channel-partners
POST   sync/channel-partners/update
POST   sync/acquisition-prices
GET    sync/submissions
"""
# The first path segment of each copied module's routes.
FIRSTS = {"admin", "presets", "societies", "media", "my-rm", "rm-contacts", "health", "version",
          "auth", "me", "submissions", "check-duplicate", "relay", "sync"}


def rules(app) -> set:
    return {(m, r.rule) for r in app.url_map.iter_rules() for m in r.methods - {"HEAD", "OPTIONS"}}


def test_cp_routes():
    want = {(m, "/api/cp/" + p) for m, p in (line.split() for line in EXPECTED.strip().splitlines())}
    got = {(m, r) for m, r in rules(create_app()) if r.startswith("/api/cp/") and r.split("/")[3] in FIRSTS}
    assert got == want, {"missing": sorted(want - got), "extra": sorted(got - want)}


def test_no_stray_cp_module():
    """Every /api/cp/ rule belongs to a copied module: a /api/cp/tickets fails here."""
    firsts = {r.split("/")[3] for _, r in rules(create_app()) if r.startswith("/api/cp/")}
    assert firsts <= FIRSTS, sorted(firsts - FIRSTS)
    assert not [r for _, r in rules(create_app()) if r.startswith("/api/cp/") and "ticket" in r], "tickets stay in CP"


def test_our_routes_unmoved():
    after = rules(create_app())
    real, cp.register = cp.register, lambda app: None
    try:
        before = rules(create_app())
    finally:
        cp.register = real
    assert before == {(m, r) for m, r in after if not r.startswith("/api/cp/")}
    assert not [r for _, r in before if r.startswith("/api/cp/")]
    assert ("GET", "/api/health") in before  # ours, next to CP's /api/cp/health


def _app_with_test_routes():
    app = create_app()
    for prefix in ("/api/cp", "/api"):
        name = prefix.replace("/", "_")
        app.add_url_rule(f"{prefix}/test-400", f"t400{name}", lambda: abort(400))
        app.add_url_rule(f"{prefix}/test-500", f"t500{name}", lambda: 1 / 0)
        app.add_url_rule(f"{prefix}/test-big", f"tbig{name}", lambda: "fine", methods=["POST"])
    app.config["PROPAGATE_EXCEPTIONS"] = False  # answer a crash as production does
    app.logger.disabled = True  # (the test crash's traceback)
    return app


def test_json_errors_on_cp_paths_only():
    """CP's app.py handlers (400/404/405/500 → {"error": ...}) on /api/cp/*; every other path keeps Flask's default page."""
    client = _app_with_test_routes().test_client()
    cases = [("get", "test-400", 400, "Bad request"), ("get", "test-nope", 404, "Not found"),
             ("post", "health", 405, "Method not allowed"), ("get", "test-500", 500, "Internal server error")]
    for method, path, code, error in cases:
        r = getattr(client, method)("/api/cp/" + path)
        assert (r.status_code, r.get_json()) == (code, {"error": error}), (path, r.status_code, r.data[:200])
        r = getattr(client, method)("/api/" + path)
        assert r.status_code == code and r.mimetype == "text/html" and r.get_json(silent=True) is None, (path, r.status_code, r.data[:200])
    r = client.get("/api/cp/tickets")
    assert (r.status_code, r.get_json()) == (404, {"error": "Not found"})


def test_upload_cap_on_cp_paths_only():
    """CP's MAX_CONTENT_LENGTH (110 MB, for the media upload proxy) on /api/cp/*; our routes keep no cap."""
    client = _app_with_test_routes().test_client()
    big = {"CONTENT_LENGTH": str(cp.MAX_CONTENT_LENGTH + 1)}
    assert client.post("/api/cp/test-big", data=b"x", environ_overrides=big).status_code == 413
    assert client.post("/api/cp/media/upload", data=b"x", environ_overrides=big).status_code == 413
    ok = {"CONTENT_LENGTH": str(cp.MAX_CONTENT_LENGTH)}
    assert client.post("/api/cp/test-big", data=b"x" * 10, environ_overrides=ok).status_code == 200
    r = client.post("/api/test-big", data=b"x", environ_overrides=big)
    assert (r.status_code, r.data) == (200, b"fine")


if __name__ == "__main__":
    test_cp_routes()
    test_no_stray_cp_module()
    test_our_routes_unmoved()
    test_json_errors_on_cp_paths_only()
    test_upload_cap_on_cp_paths_only()
    print("ok")
