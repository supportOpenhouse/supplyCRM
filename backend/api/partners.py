"""Channel partners: the list and one partner's page. Read-only."""
from __future__ import annotations

import threading
from collections import Counter
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

from ..services import partners as svc
from .auth import require_auth
from .units import PAGE_SIZE, _data

bp = Blueprint("partners", __name__, url_prefix="/api/partners")

_cache: dict = {}
_lock = threading.Lock()


def _partners() -> tuple[list[dict], list[dict]]:
    """(partners, merged flats). Re-read whenever the portal data behind the flats is (every UNITS_TTL_MINUTES)."""
    d = _data()
    with _lock:
        if _cache.get("as_of") != d["as_of"]:
            _cache.update(raw=svc.fetch(), as_of=d["as_of"], units=None)
        if _cache["units"] is not d["units"]:
            _cache.update(rows=svc.build(d["units"], _cache["raw"]), units=d["units"])
        return _cache["rows"], d["units"]


_OLD = datetime.min.replace(tzinfo=timezone.utc)
_SORTS = {**{k: (lambda p, k=k: p[k]) for k in ("subs", "in_play", "visits", "tokens", "won")},
          "name": lambda p: p["name"].lower(), "rm": lambda p: (p["rm"] or "~").lower(), "dups": lambda p: p["dups"] / p["subs"] if p["subs"] else 0,
          "last_sub": lambda p: p["last_sub"] or _OLD, "last_call": lambda p: p["last_call"] or _OLD}


@bp.get("")
@require_auth("admin")
def list_partners():
    """status = any of active|slowing|quiet|never (default: everyone who has submitted). call = recent | not_recent | never."""
    get = lambda k: (request.args.get(k) or "").strip()
    many = lambda k: {v for v in get(k).split("|") if v}
    terms, city, rms, has, call = get("q").lower().split(), get("city"), many("rm"), many("has"), get("call")
    month = datetime.now(timezone.utc) - timedelta(days=30)

    def keep(p):
        recent = bool(p["last_call"]) and p["last_call"] >= month
        return ((not city or p["city"] == city) and (not rms or p["rm"] in rms) and (not get("no_rm") or not p["rm"]) and all(t in p["hay"] for t in terms)
                and all(p.get(h) for h in has & {"in_play", "visits", "tokens", "won"})
                and (not call or {"recent": recent, "not_recent": not recent, "never": not p["last_call"]}.get(call, True))
                and (not get("kyc") or p["kyc"] == "approved"))
    rows = [p for p in _partners()[0] if keep(p)]
    boxes = Counter(p["status"] for p in rows)
    picked = {s for s in get("status").split("|") if s in svc.STATUSES}
    shown = [p for p in rows if (p["status"] in picked if picked else p["status"] != "never")]
    key, _, direction = (get("sort") or "last_sub:desc").partition(":")
    shown.sort(key=_SORTS.get(key, _SORTS["last_sub"]), reverse=direction == "desc")
    page = max(1, request.args.get("page", 1, type=int))
    return jsonify({"items": [{k: v for k, v in p.items() if k != "hay"} for p in shown[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]],
                    "boxes": [{"status": s, "count": boxes[s]} for s in svc.STATUSES], "submitted": sum(boxes[s] for s in svc.STATUSES if s != "never"),
                    "total": len(shown), "page": page, "pages": max(1, -(-len(shown) // PAGE_SIZE)), "page_size": PAGE_SIZE})


@bp.get("/options")
@require_auth("admin")
def options():
    return jsonify({"rms": sorted({p["rm"] for p in _partners()[0] if p["rm"]}, key=str.lower)})


@bp.get("/<code>")
@require_auth("admin")
def one(code: str):
    rows, units = _partners()
    p = next((p for p in rows if p["code"].upper() == code.upper()), None)
    if not p:
        return jsonify({"error": f"No partner with code {code}"}), 404
    return jsonify({**{k: v for k, v in p.items() if k != "hay"}, **svc.detail(p["code"], units)})
