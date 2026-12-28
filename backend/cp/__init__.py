"""CP Inventory Portal's backend, copied as it is (Phase 3), at /api/cp/*. Shares our app, databases and sign-in;
everything of its own lives here (config.py, db.py, auth.py are its shims)."""
from flask import Flask, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from .config import Config

PREFIX = "/api/cp/"
# CP's app.py: "Cap request bodies a hair above the 100 MB video limit (multipart overhead) so the media-upload proxy
# accepts max-size videos but oversize bodies are rejected with a clean 413." Ours has no app-wide cap: CP's paths only.
MAX_CONTENT_LENGTH = 110 * 1024 * 1024
# CP's app.py error handlers, answered only on CP's paths (every other path keeps Flask's default).
ERRORS = {400: "Bad request", 404: "Not found", 405: "Method not allowed", 500: "Internal server error"}
# The partner side (CP's partners' app, still on CP until it moves): "switched off" unless CP_PARTNER_API=1, before CP's
# own checks run, so nothing happens (no SMS, no token, no write). CP's sign-in (OTP send / verify, phone login, logout),
# every route of routes/submissions.py (a partner's own listings), and meta.py's /my-rm and /rm-contacts (partner-facing;
# rm-contacts is public in CP). /me stays open: our staff use it (a partner's token there is refused by auth.py while off).
PARTNER_OFF = {"error": "switched off until the partners' app moves"}
PARTNER_BLUEPRINTS = {"cp_submissions"}
PARTNER_ENDPOINTS = {"cp_auth_routes.send_otp_route", "cp_auth_routes.verify_otp_route", "cp_auth_routes.phone_login",
                     "cp_auth_routes.logout", "cp_meta.my_rm", "cp_meta.rm_contacts"}


def _partner_gate():
    if not Config.CP_PARTNER_API and (request.blueprint in PARTNER_BLUEPRINTS or request.endpoint in PARTNER_ENDPOINTS):
        return jsonify(PARTNER_OFF), 503


def _csrf_origin_guard():
    # CSRF defense-in-depth for cookie-auth browser requests. SameSite=Lax
    # already withholds the cookie from cross-site state-changing requests;
    # this rejects any mutating /api call that DOES ride the session cookie
    # but whose Origin/Referer isn't our SPA. Header-authenticated callers
    # (partner relay, Interakt webhooks, sync/cron secrets, impersonation
    # Bearer) are checked too only if they also carry the cookie — which
    # server-to-server callers never do — so they're unaffected.
    # ponytail: SameSite=Lax + this Origin check; add double-submit CSRF
    # tokens only if a stricter audit demands it.
    # Supply CRM: CP's app.py guard, as it is, limited to CP's paths (/api/cp/).
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if not request.path.startswith("/api/cp/"):
        return
    if not request.cookies.get(Config.AUTH_COOKIE_NAME):
        return
    origin = request.headers.get("Origin")
    if origin is not None:
        if origin != Config.FRONTEND_ORIGIN:
            return jsonify({"error": "Cross-origin request blocked"}), 403
        return
    referer = request.headers.get("Referer", "")
    if referer == Config.FRONTEND_ORIGIN or referer.startswith(Config.FRONTEND_ORIGIN + "/"):
        return
    return jsonify({"error": "Cross-origin request blocked"}), 403


def _body_cap():
    """CP's MAX_CONTENT_LENGTH on CP's paths, from the declared Content-Length (Flask 3.0 has no per-request limit)."""
    if request.path.startswith(PREFIX) and (request.content_length or 0) > MAX_CONTENT_LENGTH:
        raise RequestEntityTooLarge()


def _json_error(code: int):
    def handler(e):
        if not request.path.startswith(PREFIX):
            return e  # not CP's: Flask's default answer, as before
        return jsonify({"error": ERRORS[code]}), code
    return handler


def register(app: Flask) -> None:
    from .routes import admin, auth_routes, filter_presets, health, media, meta, relay, societies, submissions, sync
    if Config.CP_PARTNER_API:
        Config.validate()  # CP's create_app check: the partner side doesn't start half-configured (no OTP / Kaleyra / JWT secret)
    app.before_request(_partner_gate)
    app.before_request(_csrf_origin_guard)
    app.before_request(_body_cap)
    for code in ERRORS:
        app.register_error_handler(code, _json_error(code))
    # CP's app.py order (routes/tickets.py is not copied: tickets stay in CP)
    for bp in (health.bp, media.bp, auth_routes.bp, meta.bp, societies.bp, relay.bp, submissions.bp, admin.bp, sync.bp,
               filter_presets.bp):
        app.register_blueprint(bp)
