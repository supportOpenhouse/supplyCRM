"""The settings only Direct's code reads, copied from Direct's backend/config.py with its defaults. Every other name
(DATABASE_URL, CP_DB_URL, JWT_SECRET, ...) is ours, read from backend.config each time it is asked for (__getattr__ below),
so the two never disagree, also not after a test changes ours."""
from __future__ import annotations

import os

from .. import config as _ours  # also loads backend/.env (locally) before the names below are read


def __getattr__(name: str):
    return getattr(_ours, name)


CP_INVENTORY_TABLE    = os.environ.get("CP_INVENTORY_TABLE", "submissions")

# Apps Script push sync
SYNC_TOKEN            = os.environ.get("SYNC_TOKEN", "")

# AI-call (Bolna) lead ingest — POST /api/ai-calls/ingest. Unset → the endpoint
# answers 503 (fails closed) rather than accepting unauthenticated writes.
AI_CALLS_TOKEN        = os.environ.get("AI_CALLS_TOKEN", "")

# Forms integration (visit scheduling). FORMS_APP_URL is documented; the shared
# key defaults empty and the schedule endpoint reports "not configured" without it.
FORMS_APP_URL         = os.environ.get("FORMS_APP_URL", "")
INTERNAL_API_KEY      = os.environ.get("INTERNAL_API_KEY", "")

# ── Bonvoice PBX (click-to-call, auto-dialer, call log) ──────────────────
BONVOICE_BASE_URL       = os.environ.get("BONVOICE_BASE_URL", "https://backend.pbx.bonvoice.com")
BONVOICE_USERNAME       = os.environ.get("BONVOICE_USERNAME", "")
BONVOICE_PASSWORD       = os.environ.get("BONVOICE_PASSWORD", "")
BONVOICE_TOKEN          = os.environ.get("BONVOICE_TOKEN", "")
BONVOICE_DID            = os.environ.get("BONVOICE_DID", "")           # caller ID both parties see
BONVOICE_CHANNEL_ID     = os.environ.get("BONVOICE_CHANNEL_ID", "1")   # legA/legB channel id
BONVOICE_WEBHOOK_SECRET = os.environ.get("BONVOICE_WEBHOOK_SECRET", "")
BONVOICE_SYNC_INTERVAL_MINUTES = int(os.environ.get("BONVOICE_SYNC_INTERVAL_MINUTES", "15") or 15)
BONVOICE_SYNC_LOOKBACK_DAYS    = int(os.environ.get("BONVOICE_SYNC_LOOKBACK_DAYS", "1") or 1)


def bonvoice_base() -> str:
    """Every endpoint we use is served by the `backend.` host; the bare host
    (pbx.bonvoice.com) answers 405. Derive it rather than trust config: empty →
    default, missing scheme → https://, //pbx. → //backend.pbx. — so setting the
    bare host can't break calling."""
    base = (BONVOICE_BASE_URL or "").strip().rstrip("/")
    if not base:
        return "https://backend.pbx.bonvoice.com"
    if "://" not in base:
        base = "https://" + base
    if "//pbx." in base:
        base = base.replace("//pbx.", "//backend.pbx.", 1)
    return base


def bonvoice_configured() -> bool:
    """DID plus either a token or username+password."""
    return bool(BONVOICE_DID) and bool(BONVOICE_TOKEN or (BONVOICE_USERNAME and BONVOICE_PASSWORD))
