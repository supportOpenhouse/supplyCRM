"""The Mails and Seller App boxes of a flat, taken over from the Supply Closure Tracker's expanded row (spec §6a, §6c). Non-LEGACY only.

Reading (mails, Seller App, a co-owner KYC link) = the Tracker's per-record rule on the flat's current Forms record (tracker.target:
Supply CRM admin, its POC, or a POC / field exec in their team); seeing the flat through Direct or CP is not enough. The KYC link
(D11) is passed to the browser and never cached or logged here (TMD logs the open with `viewer`).
Uploading a paper = the Tracker's write rule (tracker.target) and not a viewer (fix: the Tracker let viewers upload). Each step is an
activity_logs row (category seller_app): 'started' commits BEFORE the ticket is handed out; the file itself goes from the browser to TMD.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone

import requests
from flask import Blueprint, g, jsonify, request
from requests.utils import quote

from .. import config, writes
from ..services import gmail_thread, tmd_supply as tmd, tracker
from .auth import require_page

bp = Blueprint("boxes", __name__, url_prefix="/api/boxes")
_log = logging.getLogger(__name__)


@bp.errorhandler(LookupError)
def _missing(e):
    return jsonify({"error": str(e)}), 404


@bp.errorhandler(PermissionError)
def _denied(e):
    return jsonify({"error": str(e)}), 403


def _seen_uid(ref: str, legacy_text: str) -> str:
    """The uid of the flat's current Forms record, for a Supply CRM admin or the person the Tracker's rule lets act on it (tracker.target:
    its POC, or a POC / field exec in their team). Anyone else gets 403, a Direct- or CP-only view of the flat included."""
    t = tracker.target(g.user["person"], ref)
    if t["legacy"]:
        raise LookupError(legacy_text)
    return t["uid"]


def _reply(status: int, body: dict):
    resp = jsonify(body)
    resp.status_code = status
    if status == 200:
        resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.get("/<ref>/mails")
@require_page("units")
def mails(ref: str):
    uid = _seen_uid(ref, "No mails for legacy rows")
    try:
        return jsonify(gmail_thread.load(uid))
    except (RuntimeError, ValueError, requests.RequestException) as e:
        _log.exception("mails for %s", uid)
        return jsonify({"error": f"Couldn't load the mails: {e}"}), 502


@bp.get("/<ref>/seller-app")
@require_page("units")
def seller_app(ref: str):
    if not tmd.base():
        return jsonify({"error": tmd.NOT_SET_UP}), 503
    status, body = tmd.get("/api/supply/seller-app", {"ohid": _seen_uid(ref, "No Seller App for legacy rows")})
    if status == 200:
        body = {**body, "can_upload": _can_upload(ref)}     # ours, for the Upload buttons; TMD's keys are passed through unchanged
    return _reply(status, body)


@bp.get("/<ref>/seller-app/kyc/<int:n>")
@require_page("units")
def kyc_file(ref: str, n: int):
    """D11: only the short-lived link; TMD records who opened it."""
    if n < 1:
        return jsonify({"error": "No such file"}), 404
    if not tmd.base():
        return jsonify({"error": tmd.NOT_SET_UP}), 503
    uid = _seen_uid(ref, "No Seller App for legacy rows")
    return _reply(*tmd.get("/api/supply/seller-app/kyc-file", {"ohid": uid, "id": str(n), "viewer": g.user["person"]["email"]}))


def _uploader(ref: str):
    """(target, person) for someone who may upload papers on this flat."""
    p = g.user["person"]
    t = tracker.target(p, ref)
    if t["legacy"]:
        raise LookupError("No Seller App for legacy rows")
    if tracker.role(p) == "viewer":
        raise PermissionError("Viewers cannot make edits")
    return t, p


def _can_upload(ref: str) -> bool:
    try:
        _uploader(ref)
    except (LookupError, PermissionError):
        return False
    return True


def _log_row(t: dict, p: dict, action: str, details: dict):
    """One seller_app activity_logs row, committed on its own (the Tracker's order: ..., ohid, source, timestamp_ist)."""
    writes.run("props", tracker.log(t["uid"], action, "seller_app", {**details, "ohid": t["uid"].upper()}, p))


def _number(v):
    """JS Number(v) || null, as JSON would show it."""
    if isinstance(v, bool):
        v = int(v)
    elif isinstance(v, str):
        try:
            v = float(v.strip() or 0)
        except ValueError:
            return None
    if not isinstance(v, (int, float)) or not math.isfinite(v) or not v:
        return None
    return int(v) if v == int(v) else v


def _file(body: dict) -> tuple[str, dict] | None:
    slot = str(body.get("slot") or "")
    if slot not in tmd.UPLOAD_SLOTS:
        return None
    return slot, {"file_name": str(body.get("file_name") or "")[:200], "file_size": _number(body.get("file_size"))}


@bp.post("/<ref>/seller-app/upload")
@require_page("units")
def upload(ref: str):
    if not tmd.base():
        return jsonify({"error": tmd.NOT_SET_UP}), 503
    t, p = _uploader(ref)
    got = _file(request.get_json(silent=True) or {})
    if not got:
        return jsonify({"error": "Unknown paper"}), 400
    slot, file = got
    try:
        _log_row(t, p, "seller_app_upload_started", {"stage": "started", "field": "seller_app_paper", "slot": slot, "paper": tmd.PAPER_LABELS[slot], **file})
    except Exception:
        _log.exception("seller app start log on %s failed", t["uid"])
        return jsonify({"error": "Couldn't record the upload in Logs, so it wasn't started. Try again."}), 503
    ohid = t["uid"].upper()
    email, name = tracker.actor(p)
    return _reply(200, {"upload_url": tmd.base() + "/api/supply/seller-app/papers/" + slot + "/files?ohid=" + quote(ohid, safe="!~*'()"),
                        "ticket": tmd.ticket(config.TMD_SUPPLY_KEY, ohid, slot, email, name), "expires_in_minutes": tmd.TICKET_MINUTES})


@bp.post("/<ref>/seller-app/receipt")
@require_page("units")
def receipt(ref: str):
    if not tmd.base():
        return jsonify({"error": tmd.NOT_SET_UP}), 503
    t, p = _uploader(ref)
    r = tmd.verify_receipt(config.TMD_SUPPLY_KEY, (request.get_json(silent=True) or {}).get("receipt"))
    if not r or r.get("ohid") != t["uid"].upper() or str(r.get("by") or "").lower() != p["email"].lower():
        return jsonify({"error": "Not a valid upload receipt"}), 400
    try:
        _log_row(t, p, "seller_app_paper_uploaded", {
            "stage": "uploaded", "field": "seller_app_paper", "slot": r.get("slot"), "paper": tmd.PAPER_LABELS.get(r.get("slot")) or r.get("slot"),
            "file_name": r.get("file_name"), "file_size": r.get("size"), "file_id": r.get("file_id"), "verified": bool(r.get("verified")),
            "uploaded_at": datetime.fromtimestamp(r["at"], timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")})
    except Exception:
        _log.exception("seller app upload log on %s failed", t["uid"])
        return jsonify({"error": "The upload went through, but the tracker couldn't record it in Logs"}), 500
    return jsonify({"ok": True})


@bp.post("/<ref>/seller-app/failed")
@require_page("units")
def failed(ref: str):
    if not tmd.base():
        return jsonify({"error": tmd.NOT_SET_UP}), 503
    t, p = _uploader(ref)
    body = request.get_json(silent=True) or {}
    got = _file(body)
    if not got:
        return jsonify({"error": "Unknown paper"}), 400
    slot, file = got
    try:
        _log_row(t, p, "seller_app_upload_failed", {"stage": "failed", "field": "seller_app_paper", "slot": slot, "paper": tmd.PAPER_LABELS[slot], **file,
                                                    "error": str(body.get("failed") or "")[:300]})
    except Exception:       # the Tracker swallows this one too: the page has already told the person it failed
        _log.exception("seller app failure log on %s failed", t["uid"])
    return jsonify({"ok": True})
