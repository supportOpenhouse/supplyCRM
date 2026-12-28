"""What every form needs before a flat is picked: the option lists (Forms routes/config.js), the
Cloudinary address for photos, and the private KYC upload (server.js /api/kyc/upload)."""
from __future__ import annotations

import base64
import binascii

from flask import Blueprint, jsonify, request

from .. import config
from ..api.auth import require_page
from . import auth, kycstore, store

bp = Blueprint("forms_options", __name__, url_prefix="/api/forms")
store.answers(bp)

OPTIONS = {
    "sources": ["CP", "Direct"],
    "configurations": ["2 BHK", "2.5 BHK", "3 BHK", "3.5 BHK", "4 BHK"],
    "extraAreas": ["Basement", "Lawn", "Terrace", "Servant Room", "Store Room", "Study Room", "Pooja Room", "No Extra Room"],
    "possessionStatuses": ["Owner Staying", "Tenant", "Vacant"],
    "parkingOptions": ["1 Open", "1 Closed", "2 Open", "2 Closed", "1 Open + 1 Closed", "Stilt Parking", "No Parking"],
    "furnishingLevels": ["Unfurnished", "Semi-Furnished", "Fully Furnished"],
    "furnishingDetails": ["Lights", "Fans", "Modular Kitchen", "Chimney", "Almirahs", "ACs", "Geysers"],
    "directions": ["North", "South", "East", "West", "North-East", "North-West", "South-East", "South-West"],
    "balconyViews": ["Road", "Club", "Garden", "Park/Playground", "Swimming Pool", "Open Area", "Other Building", "Tower", "N/A"],
    "balconyAttach": ["Master Bedroom", "2nd Bedroom", "3rd Bedroom", "Living Room", "Kitchen"],
    "documentsAvailable": ["  Allotment Letter issued by the Builder", "  Possession Letter/Certificate by the Builder",
        "  Builder Buyer Agreement", "  Conveyance Deed/Sub Lease Deed/Sale Deed", "  Other Documents"],
    "banks": ["Aditya Birla Housing Finance Ltd.", "Au Small Finance Bank Ltd.", "Axis Bank Ltd.", "Bandhan Bank Ltd.", "Bank of Baroda",
        "Bank of India", "Bank of Maharashtra", "Bajaj Housing Finance", "Canara Bank", "Central Bank of India", "City Union Bank Ltd.",
        "CSB Bank Limited", "DCB Bank Ltd.", "Dhanlaxmi Bank Ltd.", "Federal Bank Ltd.", "GAIL India Limited", "Godrej Housing Finance",
        "HDFC Bank Ltd", "HSBC India", "ICICI Bank Ltd.", "IDBI Bank Limited", "IDFC FIRST Bank Limited", "IIFL Home loan Ltd.", "Indian Bank",
        "Indian Overseas Bank", "IndusInd Bank Ltd", "Jammu & Kashmir Bank Ltd.", "Karnataka Bank Ltd.", "Karur Vysya Bank Ltd.",
        "Kotak Mahindra Bank Ltd", "L&T Finance Bank Limited", "LIC Housing Finance Limited", "Nainital bank Ltd.", "Piramal Finance Limited",
        "Punjab & Sind Bank", "Punjab National Bank", "PNB Housing Finance limited", "RBL Bank Ltd.", "Save Housing Finance Limited",
        "South Indian Bank Ltd.", "Standard Charted India", "State Bank of India", "Tamilnad Mercantile Bank Ltd.", "UCO Bank",
        "Union Bank of India", "Utkarsh Small Finance Bank Limited", "YES Bank Ltd."],
    "yesNo": ["Yes", "No"],
}
UID_LETTERS = {"city": {"Gurgaon": "G", "Noida": "N", "Ghaziabad": "GH"}, "source": {"CP": "C", "Direct": "D"}}


@bp.get("/config")
@require_page("home")       # the forms and the Supply Tracker's Edit
def options():
    names = store.query("SELECT trim(name) AS name, can_assign, can_visit FROM users WHERE is_active AND COALESCE(trim(name), '') <> '' ORDER BY 1")
    return jsonify({"options": {**OPTIONS, "assignedByList": [r["name"] for r in names if r["can_assign"]], "assignedToList": [r["name"] for r in names if r["can_visit"]]},
                    "cloudinary": {"cloudName": config.CLOUDINARY_CLOUD_NAME, "uploadPreset": config.CLOUDINARY_UPLOAD_PRESET}, "open": config.FORMS_OPEN})


KYC_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp", "image/heic", "image/heif", "application/pdf"}


def _kyc(roles: set[str]):
    """{uid, role, doc_key, filename, content_type, data: base64} -> {ref, url}: the form saves `ref` in the column and shows `url`."""
    if not kycstore.configured():
        raise store.Stop("Document storage is not set up on this server (OPENHOUSE_TMD_SELLER_KYC_JSON). Please tell the admin.", 503)
    b = request.get_json(silent=True) or {}
    if not b.get("uid") or f"{b.get('doc_key')}_url" not in kycstore.COLS and b.get("doc_key") not in kycstore.COLS or b.get("role") not in roles:
        raise store.Stop("uid, role and doc_key are required")
    ctype = str(b.get("content_type") or "").lower()
    if ctype not in KYC_TYPES:
        raise store.Stop("Only JPG, PNG, WEBP, HEIC or PDF", 415)
    try:
        data = base64.b64decode(b.get("data") or "", validate=True)
    except (binascii.Error, ValueError):
        raise store.Stop("The file didn't arrive whole. Please try again.")
    if not data:
        raise store.Stop("Empty file")
    if len(data) > 10 * 1024 * 1024:
        raise store.Stop("File exceeds 10MB", 413)
    store.read(b["uid"], (), auth.me())
    name = kycstore.object_name(b["uid"], b["role"], b["doc_key"], b.get("filename"))
    kycstore.upload(name, data, ctype)
    return jsonify({"ref": kycstore.ref(name), "url": kycstore.signed_url(name)}), 201


@bp.post("/token-request/kyc")
@require_page("forms_token_request")
def kyc_token():
    return _kyc({"owner", "co_owner", "cp"})


@bp.post("/ama-details/kyc")
@require_page("forms_co_owner")
def kyc_co_owner():
    return _kyc({"owner", "co_owner"})
