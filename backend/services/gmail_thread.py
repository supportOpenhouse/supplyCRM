"""The Mails box: a flat's token and Deal Terms Gmail threads as one timeline, exactly as the Supply Closure Tracker reads them
(spec §6a; Tracker api/token-thread.js). Read-only, nothing is written.

Gmail thread ids are per mailbox, so each thread is read as (service account, domain-wide delegation, gmail.readonly) the latest
sender in activity_logs, then the POC's and the token requester's Forms email. 404 = not this mailbox, try the next; any other
failure, a failed token exchange included, fails the whole request (the route answers 502).
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
from datetime import datetime, timezone

import requests
from google.auth.exceptions import GoogleAuthError, RefreshError
from google.auth.transport.requests import Request
from google.oauth2 import service_account

from .. import config
from ..db import get_props_conn

THREADS = ({"kind": "token", "label": "Token request", "col": "txn_mgmt_thread_id", "action": "email_token_request"},
           {"kind": "deal", "label": "Deal Terms", "col": "email_thread_id", "action": "email_deal_terms"})
SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
MAX_BODY = 8000
NOT_SENT, NOT_FOUND = "Not sent yet", "Not found in the sender's mailbox (it may have been deleted)"

_tokens: dict[str, tuple[str, float]] = {}      # mailbox -> (access token, expiry epoch)
_lock = threading.Lock()


def _access_token(mailbox: str) -> str:
    """The mailbox's Gmail token, cached until 60 s before it runs out. RuntimeError when the exchange fails."""
    with _lock:
        hit = _tokens.get(mailbox)
    if hit and hit[1] > time.time() + 60:
        return hit[0]
    if not config.GOOGLE_SERVICE_ACCOUNT_JSON:
        raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_JSON is not set")
    creds = service_account.Credentials.from_service_account_info(json.loads(config.GOOGLE_SERVICE_ACCOUNT_JSON), scopes=[SCOPE], subject=mailbox)
    try:
        creds.refresh(Request())      # outside the lock: two refreshes of one mailbox at once are harmless
    except GoogleAuthError as e:      # RefreshError, TransportError
        raise RuntimeError(f"Google token for {mailbox} failed: {e}") from e
    exp = creds.expiry.replace(tzinfo=timezone.utc).timestamp() if creds.expiry else time.time() + 3600     # google-auth: naive UTC
    with _lock:
        _tokens[mailbox] = (creds.token, exp)
    return creds.token


def _b64(data: str) -> str:
    data = (data or "").replace("-", "+").replace("_", "/")
    return base64.b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _walk(part, out: list) -> list:
    if not part:
        return out
    out.append(part)
    for p in part.get("parts") or []:
        _walk(p, out)
    return out


def html_to_text(html: str) -> str:
    t = re.sub(r"<(style|script)[\s\S]*?</\1>", "", html, flags=re.I)
    t = re.sub(r"</(p|div|tr|li|h\d)>", "\n", re.sub(r"<br\s*/?>", "\n", t, flags=re.I), flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&#39;", "'"), ("&quot;", '"')):
        t = t.replace(a, b)
    t = re.sub(r"&#8377;|&#x20b9;", "₹", t, flags=re.I)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", t)).strip()


def strip_quoted(text: str) -> str:
    """Drop the quoted earlier conversation: from 'On … wrote:' (the line may wrap once), else from a '>' block of 2+ lines."""
    t = re.sub(r"\r\n?", "\n", text)
    on = re.search(r"(^|\n)[ \t]*On [^\n]{4,200}(\n[^\n]{0,120})?wrote:[ \t]*(\n|\Z)", t)
    if on:
        return t[:on.start()].strip()
    q = re.search(r"(^|\n)>[^\n]*(\n>[^\n]*)+", t)
    return (t[:q.start()] if q else t).strip()


def shape(m: dict, first: bool) -> dict:
    headers = {h["name"].lower(): h["value"] for h in (m.get("payload") or {}).get("headers") or []}
    parts = _walk(m.get("payload"), [])
    plain = next((p for p in parts if p.get("mimeType") == "text/plain" and (p.get("body") or {}).get("data")), None)
    html = next((p for p in parts if p.get("mimeType") == "text/html" and (p.get("body") or {}).get("data")), None)
    body = _b64(plain["body"]["data"]) if plain else html_to_text(_b64(html["body"]["data"])) if html else (m.get("snippet") or "")
    body = re.sub(r"\r\n?", "\n", body)
    if not first:
        body = strip_quoted(body)
    at = m.get("internalDate")
    return {"from": headers.get("from", ""), "to": headers.get("to", ""), "cc": headers.get("cc", ""),
            "date": datetime.fromtimestamp(int(at) / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z") if at else headers.get("date", ""),
            "subject": headers.get("subject", ""),
            "body": body[:MAX_BODY] + "\n…" if len(body) > MAX_BODY else body,
            "attachments": [p["filename"] for p in parts if p.get("filename")]}


def _read(thread_id: str, mailboxes: list[str]):
    """(mailbox, thread) from the first mailbox that holds it, or None."""
    for mailbox in mailboxes:
        r = requests.get("https://gmail.googleapis.com/gmail/v1/users/me/threads/" + requests.utils.quote(thread_id, safe="!~*'()"),
                         params={"format": "full"}, headers={"Authorization": "Bearer " + _access_token(mailbox)}, timeout=20)
        if r.status_code == 404:
            continue
        if not r.ok:
            raise RuntimeError(f"Gmail {r.status_code}")
        return mailbox, r.json()
    return None


def _email_of(cur, name) -> str | None:
    if not name:
        return None
    cur.execute("SELECT email FROM users WHERE LOWER(name) = LOWER(%s) AND is_active = true LIMIT 1", (name.strip(),))
    row = cur.fetchone()
    return row["email"] if row else None


def load(uid: str) -> dict:
    """{messages, threads, has_mail_thread}. LookupError: no such properties row. RuntimeError: Gmail or Google failed (502)."""
    conn = get_props_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT uid, assigned_by, token_requested_by, txn_mgmt_thread_id, email_thread_id FROM properties WHERE uid = %s", (uid,))
            p = cur.fetchone()
            if not p:
                raise LookupError("Property not found")
            fallbacks = [_email_of(cur, p["assigned_by"]), _email_of(cur, p["token_requested_by"])]
            senders = {}
            for t in THREADS:
                cur.execute("""SELECT actor_email FROM activity_logs WHERE uid = %s AND action = %s AND actor_email IS NOT NULL AND actor_email <> ''
                               ORDER BY created_at DESC LIMIT 1""", (uid, t["action"]))
                row = cur.fetchone()
                senders[t["kind"]] = row and row["actor_email"]
    finally:
        conn.close()
    messages, threads = [], []
    for t in THREADS:
        head = {"kind": t["kind"], "label": t["label"]}
        if not p[t["col"]]:
            threads.append({**head, "found": False, "reason": NOT_SENT})
            continue
        mailboxes = list(dict.fromkeys(e.lower() for e in (senders[t["kind"]], *fallbacks) if e))
        got = _read(p[t["col"]], mailboxes)
        if not got:
            threads.append({**head, "found": False, "reason": NOT_FOUND})
            continue
        threads.append({**head, "found": True, "mailbox": got[0]})
        messages += [{**shape(m, i == 0), "thread": t["kind"], "threadLabel": t["label"]} for i, m in enumerate(got[1].get("messages") or [])]
    messages.sort(key=lambda m: m["date"])      # one timeline (ISO dates from internalDate sort as text)
    # has_mail_thread: the Tracker shows the box only when one of the two ids is set
    return {"messages": messages, "threads": threads, "has_mail_thread": bool(p["txn_mgmt_thread_id"] or p["email_thread_id"])}
