"""Google with Supply Forms' own client. The refresh token in Forms' users.google_refresh_token belongs to that client, and Transaction
Management sends its staff mails with the same column and the same client. So: never another client, never revoke, never save an empty
token or one without the two Gmail permissions, and never print or return a token."""
from __future__ import annotations

import requests

from .. import config, writes
from ..db import get_props_conn

TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = ["openid", "profile", "email", "https://www.googleapis.com/auth/gmail.send", "https://www.googleapis.com/auth/gmail.readonly",
          "https://www.googleapis.com/auth/calendar.events"]
NEEDED = set(SCOPES[3:5])       # Transaction Management's rule for saving a token; without Calendar the mails still work
AGAIN = "Your Google permission is missing or has ended. Sign out of Supply CRM, sign in again and allow Gmail and Calendar."


class NotConnected(Exception):
    """This person has no usable Google permission; str() is the text for them."""


def configured() -> bool:
    return bool(config.GOOGLE_OAUTH_CLIENT_ID and config.FORMS_GOOGLE_CLIENT_SECRET)


def _token(**form) -> requests.Response:
    return requests.post(TOKEN_URL, data={"client_id": config.GOOGLE_OAUTH_CLIENT_ID, "client_secret": config.FORMS_GOOGLE_CLIENT_SECRET, **form}, timeout=20)


def exchange(code: str, redirect_uri: str) -> dict | None:
    """The sign-in code's tokens (id_token, access_token, refresh_token, scope), or None when Google refuses it."""
    r = _token(grant_type="authorization_code", code=code, redirect_uri=redirect_uri)
    return r.json() if r.ok else None


def remember(email: str, tokens: dict) -> bool:
    """Save a sign-in's tokens on the person's active Forms row. False = they didn't allow Gmail, so nothing was saved (an older token stays)."""
    if not NEEDED <= set((tokens.get("scope") or "").split()):
        return False
    if tokens.get("refresh_token"):
        writes.run("props", lambda cur: cur.execute(
            "UPDATE users SET google_access_token = %s, google_refresh_token = %s WHERE lower(email) = %s AND is_active",
            (tokens["access_token"], tokens["refresh_token"], email.lower())))
    return True


def access_token(user_id: int | None) -> str:
    """A fresh access token for a Forms user, from their stored refresh token. NotConnected when there is none or Google refuses it."""
    conn = get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT google_refresh_token AS t FROM users WHERE id = %s AND is_active", (user_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    if not (row and row["t"]):
        raise NotConnected(AGAIN)
    r = _token(grant_type="refresh_token", refresh_token=row["t"])
    if r.status_code in (400, 401):         # invalid_grant: taken back or expired
        raise NotConnected(AGAIN)
    r.raise_for_status()
    return r.json()["access_token"]
