"""KYC papers in the private bucket shared with Transaction Management (its kycstore.py, Forms' utils/kycstore.js): the *_url column holds
"gs://<bucket>/<object>", a browser gets a signed link that lasts minutes. Old rows keep their Cloudinary links."""
from __future__ import annotations

import binascii
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import quote, unquote

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account

from .. import config

HOST = "storage.googleapis.com"
COLS = frozenset({"owner_aadhaar_front_url", "owner_aadhaar_back_url", "owner_pan_url", "owner_property_doc_url", "cheque_image_url",
                  "co_owner_aadhaar_front_url", "co_owner_aadhaar_back_url", "co_owner_pan_url", "co_owner_cheque_url",
                  "cp_aadhaar_front_url", "cp_aadhaar_back_url", "cp_pan_card_url", "cp_cancelled_cheque_url", "cp_coi_url", "cp_gst_invoice_url"})
_cred = None


def configured() -> bool:
    return bool(config.OPENHOUSE_TMD_SELLER_KYC_JSON)


def _credentials():
    global _cred
    if _cred is None:
        _cred = service_account.Credentials.from_service_account_info(json.loads(config.OPENHOUSE_TMD_SELLER_KYC_JSON),
                                                                      scopes=["https://www.googleapis.com/auth/devstorage.read_write"])
    return _cred


def _headers() -> dict:
    c = _credentials()
    if not c.valid:
        c.refresh(Request())
    return {"Authorization": f"Bearer {c.token}"}


def object_name(uid: str, role: str, doc_key: str, filename: str | None) -> str:
    """supply-kyc/<uid>/<role>/<doc_key>/<uuid><ext>: a new name per upload, so a replacement never overwrites the file before it."""
    safe = lambda v: re.sub(r"[^A-Za-z0-9_-]", "_", str(v or "unknown"))
    ext = "." + safe(filename.rsplit(".", 1)[1].lower()[:5]) if filename and "." in filename else ""
    return f"supply-kyc/{safe(uid)}/{safe(role)}/{safe(doc_key)}/{uuid.uuid4().hex}{ext}"


def upload(name: str, data: bytes, content_type: str) -> None:
    requests.post(f"https://{HOST}/upload/storage/v1/b/{config.SELLER_KYC_BUCKET}/o", params={"uploadType": "media", "name": name}, data=data,
                  headers={**_headers(), "Content-Type": content_type}, timeout=60).raise_for_status()


def read(name: str) -> tuple[bytes, str]:
    r = requests.get(f"https://{HOST}/storage/v1/b/{config.SELLER_KYC_BUCKET}/o/{quote(name, safe='')}", params={"alt": "media"}, headers=_headers(), timeout=30)
    r.raise_for_status()
    return r.content, r.headers.get("content-type", "application/octet-stream").split(";")[0].strip()


def signed_url(name: str, minutes: int = 15) -> str:
    """V4 signed GET link, as Transaction Management's signed_url (at most 7 days)."""
    c, now = _credentials(), datetime.now(timezone.utc)
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    scope, path = f"{day}/auto/storage/goog4_request", f"/{config.SELLER_KYC_BUCKET}/{quote(name, safe='/~')}"
    params = {"X-Goog-Algorithm": "GOOG4-RSA-SHA256", "X-Goog-Credential": f"{c.service_account_email}/{scope}", "X-Goog-Date": stamp,
              "X-Goog-Expires": str(minutes * 60), "X-Goog-SignedHeaders": "host"}
    q = "&".join(f"{quote(k, safe='~')}={quote(v, safe='~')}" for k, v in sorted(params.items()))
    canonical = "\n".join(["GET", path, q, f"host:{HOST}\n", "host", "UNSIGNED-PAYLOAD"])
    to_sign = "\n".join(["GOOG4-RSA-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    return f"https://{HOST}{path}?{q}&X-Goog-Signature={binascii.hexlify(c.sign_bytes(to_sign.encode())).decode()}"


def ref(name: str) -> str:
    return f"gs://{config.SELLER_KYC_BUCKET}/{name}"


def name_of(value) -> str | None:
    """The object's name for a reference to our bucket, or a signed link we made; None for anything else (a Cloudinary link)."""
    v = value.strip() if isinstance(value, str) else ""
    for prefix in (f"gs://{config.SELLER_KYC_BUCKET}/", f"https://{HOST}/{config.SELLER_KYC_BUCKET}/"):
        if v.startswith(prefix):
            return unquote(v[len(prefix):].split("?")[0]) or None
    return None


def to_store(row: dict) -> dict:
    """A form's body before it is saved: a signed link it was shown goes back to its gs:// reference (links expire)."""
    return {k: ref(n) if k in COLS and (n := name_of(v)) else v for k, v in row.items()}


def to_show(row: dict) -> dict:
    """A row on its way to the form: references become links that open. Without the key the reference itself goes out, so saving keeps it."""
    return {k: signed_url(n) if k in COLS and configured() and (n := name_of(v)) else v for k, v in row.items()}
