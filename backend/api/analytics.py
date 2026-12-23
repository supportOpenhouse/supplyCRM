"""Leadership analytics: CP Behaviour + Direct lead funnel/TAT.

Both are recomputed at most every ANALYTICS_TTL_HOURS per worker (leadership
reads weekly); admins can force a refresh. Read-only against both portal DBs.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone

from flask import Blueprint, jsonify

from .. import config
from ..db import get_conn, get_cp_conn
from ..services import cp_behaviour, direct_funnel
from .auth import require_page
from .units import _data

bp = Blueprint("analytics", __name__, url_prefix="/api/analytics")

# ponytail: per-worker in-memory cache; move to a table if workers × rebuilds gets costly.
_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()


def _build_cp() -> dict:
    conn = get_cp_conn()
    try:
        units, cps = cp_behaviour.extract(conn)
    finally:
        conn.close()
    return cp_behaviour.compute(cp_behaviour.add_forms(units, _data()["raw"]["records"]), cps)


def _build_direct() -> dict:
    conn = get_conn()
    try:
        leads = direct_funnel.extract(conn)
    finally:
        conn.close()
    return {"leads": direct_funnel.add_forms(leads, _data()["raw"]["records"])}


_BUILDERS = {"cp": _build_cp, "direct": _build_direct}


def _get(name: str, fresh: bool = False) -> dict:
    with _lock:  # one rebuild at a time; others wait and then read the fresh copy
        hit = _cache.get(name)
        if fresh or not hit or time.time() - hit[0] > config.ANALYTICS_TTL_HOURS * 3600:
            data = _BUILDERS[name]()
            hit = (time.time(), {"data": data, "as_of": datetime.now(timezone.utc).isoformat()})
            _cache[name] = hit
        return hit[1]


@bp.get("/cp")
@require_page("analytics")
def cp():
    return jsonify(_get("cp"))


@bp.get("/direct")
@require_page("analytics")
def direct():
    return jsonify(_get("direct"))


@bp.post("/refresh/<name>")
@require_page("analytics")
def refresh(name: str):
    if name not in _BUILDERS:
        return jsonify({"error": "unknown report"}), 404
    return jsonify(_get(name, fresh=True))
