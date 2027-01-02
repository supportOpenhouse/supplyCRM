"""Runtime config loaded from environment variables (backend/.env, then repo-root .env).

DATABASE_URL is the Direct Inventory app DB (users/auth + inventory + activity_log).
CP_DB_URL is the CP Inventory Portal app DB. Both portals' full env was copied into
backend/.env so their modules can be ported in later; only the vars below are read today.
JWT_SECRET is required — the app refuses to start without it (see app.py).
"""
from __future__ import annotations

import os

from dotenv import load_dotenv

_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BACKEND_DIR, ".env"))
load_dotenv()

# DB
DATABASE_URL          = os.environ.get("DATABASE_URL", "")
PROPERTIES_DB_URL     = os.environ.get("PROPERTIES_DB_URL", "")
CP_DB_URL             = os.environ.get("CP_DB_URL", "")
CP_WRITE_DB_URL       = os.environ.get("CP_WRITE_DB_URL", "")         # CP portal DB, read/write (submissions + submission_events only)
MEETINGS_DATABASE_URL = os.environ.get("MEETINGS_DATABASE_URL", "")   # phone calls to partners
TMD_DATABASE_URL      = os.environ.get("TMD_DATABASE_URL", "")        # Transaction Management: CP payments

# Auth
JWT_SECRET            = os.environ.get("JWT_SECRET", "")
JWT_ALGORITHM         = "HS256"
JWT_EXPIRY_HOURS      = 24 * 7
GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
# Supply Forms (backend/forms/). The secret of the Google client above (Forms' own, GOOGLE_OAUTH_CLIENT_ID): set = sign-in also asks for Gmail and Calendar.
FORMS_GOOGLE_CLIENT_SECRET = os.environ.get("FORMS_GOOGLE_CLIENT_SECRET", "").strip()
# Hard-coded on (user, Dec 28): the forms save, the external visit API answers, and the forms' mails, WhatsApp and calendar go out (senders.py), on our
# Render WEB service (Render sets both names itself). Not on a laptop: localhost uses the production databases. Not on the crons: reminders keep SEND_WHATSAPP.
LIVE_WEB              = os.environ.get("RENDER") == "true" and os.environ.get("RENDER_SERVICE_TYPE") == "web"
FORMS_OPEN            = LIVE_WEB or os.environ.get("FORMS_OPEN") == "1"      # the variable is for staging on fake data
FORMS_EXTERNAL_KEY    = os.environ.get("INTERNAL_API_KEY", "").strip()   # X-Internal-Key of /api/external/*, the same key Direct and CP send Forms
GOOGLE_VISION_API_KEY = os.environ.get("GOOGLE_VISION_API_KEY", "").strip()     # reads a cheque's photo
OPENHOUSE_TMD_SELLER_KYC_JSON = os.environ.get("OPENHOUSE_TMD_SELLER_KYC_JSON", "").strip()   # service account of the private KYC bucket
SELLER_KYC_BUCKET     = os.environ.get("SELLER_KYC_BUCKET", "openhouse-tmd-seller-kyc").strip()
ALLOWED_EMAIL_DOMAIN  = os.environ.get("ALLOWED_EMAIL_DOMAIN", "openhouse.in")

# LOCAL ONLY: when set, POST /api/auth/dev-login signs in as this user without Google.
# Never set it on Render. The endpoint also refuses non-loopback callers.
DEV_LOGIN_EMAIL       = os.environ.get("DEV_LOGIN_EMAIL", "").strip().lower()

# The answer to a change on a page the person may only read (services/access.level).
READ_ONLY_TEXT        = "READ ONLY FOR YOU AS OF NOW"
# Super admins (user, Dec 28 2026): may "view as" anyone, on prod too: the whole app as that person sees it, read only. Lower case.
SUPER_ADMINS          = frozenset({"sahaj.dureja@openhouse.in"})
# May approve a token or send it back here (user, Dec 28 2026): super admins, and Rahool. Emails, lower case. The old Tracker has its own list.
TOKEN_APPROVERS       = SUPER_ADMINS | {"rahool@openhouse.in"}
# May save on the Users page (team management) without being a Forms super user (user, Jan 2 2027). Needs a Forms row. Lower case.
USER_EDITORS          = frozenset({"rajnish@openhouse.in"})
VIEWING_READ_ONLY     = "VIEWING AS SOMEONE ELSE: READ ONLY"

# Analytics results are cached in-process this long (leadership reads them weekly).
ANALYTICS_TTL_HOURS   = float(os.environ.get("ANALYTICS_TTL_HOURS", "6") or 6)
# The merged flats list (Units) is rebuilt at most this often.
UNITS_TTL_MINUTES     = float(os.environ.get("UNITS_TTL_MINUTES", "10") or 10)

# Price checks: visits completed from this moment on get one, e.g. 2026-12-16T09:00+05:30 (go-live minus 2 days). Empty = the job saves nothing.
PRICE_CHECKS_FROM     = os.environ.get("PRICE_CHECKS_FROM", "").strip()

# Shared with the Supply Closure Tracker, same name and value there: it reads price check statuses with it and signs the
# tickets that open the popup (docs/supply-tracker-price-check.md). Empty = both are off.
SUPPLY_CRM_KEY        = os.environ.get("SUPPLY_CRM_KEY", "").strip()

# The Tracker's old Google Sheet flats (LEGACY-* rows): a JSON array, the same URL as the Tracker's. Empty = no legacy rows.
LEGACY_SHEET_URL      = os.environ.get("LEGACY_SHEET_URL", "").strip()
CLOUDINARY_CLOUD_NAME   = os.environ.get("CLOUDINARY_CLOUD_NAME", "").strip()     # note attachments (browser uploads straight to it)
CLOUDINARY_UPLOAD_PRESET = os.environ.get("CLOUDINARY_UPLOAD_PRESET", "").strip()

# The Mails box: the Tracker's Google service account (domain-wide delegation, gmail.readonly), same JSON as the Tracker's.
GOOGLE_SERVICE_ACCOUNT_JSON = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
# The Seller App box: TMD's supply API (no trailing /api) and the Tracker's key (= TMD's SUPPLY_TRACKER_KEY). Either empty = the box is off.
TMD_API_URL           = os.environ.get("TMD_API_URL", "").strip()
TMD_SUPPLY_KEY        = os.environ.get("TMD_SUPPLY_KEY", "")      # as is: it is an HMAC key
INTERAKT_API_KEY      = os.environ.get("INTERAKT_API_KEY", "")    # WhatsApp reminders (services/reminders.py), as the Tracker's

# CORS
FRONTEND_ORIGIN       = os.environ.get("FRONTEND_ORIGIN", "http://localhost:5174")

# Misc
LOG_LEVEL             = os.environ.get("LOG_LEVEL", "INFO")
