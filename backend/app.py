"""Flask entry point for Openhouse Supply CRM.

Local dev: `python -m backend.app`  (port 5070)
Production (Render): gunicorn wsgi:app (see backend/render.yaml)
"""
from __future__ import annotations

import logging
import os
from datetime import date, datetime
from decimal import Decimal

from flask import Flask, has_request_context, jsonify, request
from flask.json.provider import DefaultJSONProvider
from flask_compress import Compress
from flask_cors import CORS

from . import config, cp, direct, forms
from .api import analytics as analytics_api
from .api import approvals as approvals_api
from .api import auth as auth_api
from .api import boxes as boxes_api
from .api import home as home_api
from .api import logs as logs_api
from .api import matches as matches_api
from .api import notes as notes_api
from .api import followups as followups_api
from .api import tracker_fields as tracker_fields_api
from .api import status as status_api
from .api import partners as partners_api
from .api import payouts as payouts_api
from .api import performance as performance_api
from .api import price_checks as price_checks_api
from .api import units as units_api
from .api import leads as leads_api
from .api import users as users_api
from .api import visits as visits_api
from .db import get_conn, get_cp_conn

logging.basicConfig(level=getattr(logging, config.LOG_LEVEL, logging.INFO))


# The copied apps' paths answer in their own app's JSON. Direct's provider: NUMERIC → numbers, dates Flask's default.
# CP's app has none of its own: Flask's default for everything (Decimal → string too).
FLASK_DATES = ("/api/direct/", "/api/cp/")
FLASK_ALL = ("/api/cp/",)


class _JSONProvider(DefaultJSONProvider):
    """NUMERIC → JSON numbers; datetimes/dates → ISO-8601 (Flask's default is RFC 822), except under FLASK_DATES: the copied
    screens get their app's own form, Flask's default, which reads a naive time as UTC (ISO without an offset reads as local);
    under FLASK_ALL Flask's default does everything."""

    @staticmethod
    def default(o):
        path = request.path if has_request_context() else ""
        if path.startswith(FLASK_ALL):
            return DefaultJSONProvider.default(o)
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        if isinstance(o, (datetime, date)) and not path.startswith(FLASK_DATES):
            return o.isoformat()
        return DefaultJSONProvider.default(o)


def _ping(get) -> str:
    try:
        c = get()
        try:
            with c, c.cursor() as cur:
                cur.execute("SELECT 1")
        finally:
            c.close()
        return "connected"
    except Exception as e:
        return f"error: {e}"


def create_app() -> Flask:
    if not config.JWT_SECRET:
        raise RuntimeError("JWT_SECRET is not set — set it in backend/.env before starting the app.")

    app = Flask(__name__)
    app.json = _JSONProvider(app)
    CORS(app, origins=[config.FRONTEND_ORIGIN], supports_credentials=False)
    Compress(app)

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "db": _ping(get_conn), "cp_db": _ping(get_cp_conn)})

    app.register_blueprint(auth_api.bp)
    app.register_blueprint(analytics_api.bp)
    app.register_blueprint(home_api.bp)
    app.register_blueprint(units_api.bp)
    app.register_blueprint(leads_api.bp)
    app.register_blueprint(visits_api.bp)
    app.register_blueprint(notes_api.bp)
    app.register_blueprint(followups_api.bp)
    app.register_blueprint(tracker_fields_api.bp)
    app.register_blueprint(status_api.bp)
    app.register_blueprint(boxes_api.bp)
    app.register_blueprint(matches_api.bp)
    app.register_blueprint(approvals_api.bp)
    app.register_blueprint(partners_api.bp)
    app.register_blueprint(payouts_api.bp)
    app.register_blueprint(performance_api.bp)
    app.register_blueprint(price_checks_api.bp)
    app.register_blueprint(logs_api.bp)
    app.register_blueprint(users_api.bp)
    direct.register(app)
    cp.register(app)
    forms.register(app)

    # The slow caches are kept warm per worker by gunicorn.conf.py (post_worker_init), never here: see there.
    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5070))
    debug = os.environ.get("FLASK_DEBUG", "").strip().lower() in ("1", "true", "yes", "on")
    app.run(host="0.0.0.0", port=port, debug=debug)
