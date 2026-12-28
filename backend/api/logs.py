"""The combined activity logs: the list, what its filters offer, and its CSV. Read-only."""
from __future__ import annotations

import csv
import io
from datetime import date

from flask import Blueprint, Response, g, jsonify, request

from ..cached import Cached
from ..services import access, logs
from . import units
from .auth import require_page

bp = Blueprint("logs", __name__, url_prefix="/api/logs")

_options = Cached(logs.options, 10)
CSV_HEADER = ["When (IST)", "App", "UID", "Actor", "Actor email", "Action", "Category", "Field", "Before", "After", "Details"]


def _asked() -> tuple[dict, str, bool]:
    """(filters, sort column, newest / Z first) from the address: lists are '|'-separated. ValueError = say so."""
    a = request.args
    f = {k: [v for v in a.get(k, "").split("|") if v] for k in ("app", "action", "category", "actor")}
    f["q"] = a.get("q", "")[:200].replace("\0", "")
    for k in ("from", "to"):
        if a.get(k):
            f[k] = date.fromisoformat(a[k])
    sort, _, way = a.get("sort", "at:desc").partition(":")
    if sort not in logs.SORTS or way not in ("asc", "desc"):
        raise ValueError("sort is not one of the columns")
    return f, sort, way == "desc"


@bp.errorhandler(ValueError)
def _bad(e):
    return jsonify({"error": str(e)}), 400


@bp.get("")
@require_page("logs")
def rows():
    """One page. `unit` = the UID is a flat this person can open here (many old leads in the logs no longer exist)."""
    last = logs.MAX_ROWS // logs.PAGE_SIZE
    page = min(max(request.args.get("page", 1, type=int), 1), last)
    total, keys = logs.find(*_asked(), page * logs.PAGE_SIZE)
    flats = units._mine()["by_ref"] if access.can(g.user["person"], "units") else {}
    items = [{**r, "unit": (r["uid"] or "").upper() in flats} for r in logs.rows(keys[(page - 1) * logs.PAGE_SIZE:])]
    return jsonify({"items": items, "total": total, "page": page, "pages": max(1, min(last, -(-total // logs.PAGE_SIZE))),
                    "page_size": logs.PAGE_SIZE, "max_rows": logs.MAX_ROWS, "max_csv": logs.MAX_CSV})


@bp.get("/options")
@require_page("logs")
def options():
    return jsonify(_options.get())


def _words(v) -> str:
    """Details for a spreadsheet: "template: token_request; recipients: …". Empty parts are left out."""
    if isinstance(v, dict):
        return "; ".join(f"{k}: {_words(x)}" for k, x in v.items() if x not in (None, "", [], {}))
    return ", ".join(map(_words, v)) if isinstance(v, list) else str(v)


def _columns(d) -> list[str]:
    """Field / Before / After of a row about one field, then the rest of its details (Direct keeps those under metadata)."""
    if not isinstance(d, dict):
        return ["", "", "", _words(d or "")]
    rest = {**d["metadata"], **{k: v for k, v in d.items() if k != "metadata"}} if isinstance(d.get("metadata"), dict) else dict(d)
    take = lambda *keys: next((_words(rest.pop(k)) for k in keys if rest.get(k) is not None), "")
    change = [take("field"), take("before_value", "old", "from", "previous"), take("after_value", "new", "to", "value")] if d.get("field") else ["", "", ""]
    return [*change, _words(rest)]


@bp.get("/export.csv")
@require_page("logs")
def export():
    """Every matching row in the asked order, the first MAX_CSV of them."""
    _, keys = logs.find(*_asked(), logs.MAX_CSV)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_HEADER)
    for i in range(0, len(keys), 5000):         # their details a part at a time: 50,000 at once is too much memory
        for r in logs.rows(keys[i:i + 5000]):
            w.writerow([units._cell(v) for v in (r["at"].strftime("%Y-%m-%d %H:%M:%S"), r["app"], r["uid"], r["actor"], r["email"], r["action"], r["category"], *_columns(r["details"]))])
    return Response(buf.getvalue(), mimetype="text/csv")
