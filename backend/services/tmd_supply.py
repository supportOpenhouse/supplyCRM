"""Transaction Management's supply API for the Seller App box, exactly as the Supply Closure Tracker uses it (spec §6c; Tracker
api/_tmd.js + api/seller-app.js). Nothing changes in TMD: same TMD_API_URL, the Tracker's TMD_SUPPLY_KEY (= TMD's SUPPLY_TRACKER_KEY).

ticket          what the browser sends to TMD with the file: base64url(JSON {ohid, slot, by, name, exp}) "." hex HMAC-SHA256(key,
                "tmd-supply-upload." + part 1), the bytes JS JSON.stringify makes. The key never leaves the server.
verify_receipt  TMD's signed answer to an upload: 64-hex signature, at most 15 minutes off. Returns its contents, or None.
get             GET one TMD supply path with the key; (status, json).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import time

import requests

from .. import config

UPLOAD_SLOTS = ("sale_deed", "builder_agreement", "allotment_letter", "parking_allotment", "possession_letter", "loan_statement", "maintenance_bill",
                "electricity_bill", "property_tax", "additional_documents", "maintenance_proof", "electricity_proof")
PAPER_LABELS = {
    "sale_deed": "Sale deed", "builder_agreement": "Builder agreement", "allotment_letter": "Allotment letter", "parking_allotment": "Parking allotment",
    "possession_letter": "Possession letter", "loan_statement": "Loan statement", "maintenance_bill": "Maintenance bill", "electricity_bill": "Electricity bill",
    "property_tax": "Property tax", "additional_documents": "Other papers", "maintenance_proof": "Maintenance proof", "electricity_proof": "Electricity proof",
}
TICKET_MINUTES = 10
RECEIPT_MINUTES = 15
NOT_SET_UP = "Seller App view isn't set up (TMD_API_URL / TMD_SUPPLY_KEY)"


def base() -> str:
    """TMD's API without trailing slashes; '' when TMD_API_URL or TMD_SUPPLY_KEY is missing (the box is off)."""
    return config.TMD_API_URL.rstrip("/") if config.TMD_API_URL and config.TMD_SUPPLY_KEY else ""


def _sign(key: str, msg: str) -> bytes:
    return hmac.new(key.encode(), msg.encode(), hashlib.sha256).digest()


def ticket(key: str, ohid: str, slot: str, by: str, name: str, now: float | None = None) -> str:
    exp = int((time.time() if now is None else now)) + TICKET_MINUTES * 60      # Math.floor(Date.now() / 1000) + 600
    raw = json.dumps({"ohid": ohid, "slot": slot, "by": by, "name": name, "exp": exp}, separators=(",", ":"), ensure_ascii=False)
    body = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
    return body + "." + _sign(key, "tmd-supply-upload." + body).hex()


def verify_receipt(key: str, receipt) -> dict | None:
    parts = str(receipt or "").split(".")
    body, sig = parts[0], parts[1] if len(parts) > 1 else ""
    if not body or not re.fullmatch(r"[0-9a-f]{64}", sig):
        return None
    if not hmac.compare_digest(_sign(key, "tmd-supply-receipt." + body), bytes.fromhex(sig)):
        return None
    try:
        r = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode("utf-8", errors="replace"))
    except (ValueError, binascii.Error):
        return None
    at = r.get("at") if isinstance(r, dict) else None
    if isinstance(at, bool) or not isinstance(at, (int, float)) or abs(time.time() - at) > RECEIPT_MINUTES * 60:
        return None
    return r


def get(path: str, params: dict) -> tuple[int, dict]:
    """(status, body) for our response: TMD's body on 2xx; its 404 stays 404, any other failure is 502 with TMD's error text."""
    try:
        r = requests.get(base() + path, params=params, headers={"X-Supply-Key": config.TMD_SUPPLY_KEY, "Accept": "application/json"}, timeout=20)
    except requests.RequestException as e:
        return 502, {"error": f"Couldn't reach TMD: {e}"}
    try:
        out = r.json()
    except ValueError:
        out = {}
    if not r.ok:
        return (404 if r.status_code == 404 else 502), {"error": (out.get("error") if isinstance(out, dict) else None) or f"TMD answered {r.status_code}"}
    return 200, out
