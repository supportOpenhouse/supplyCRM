"""Mails from the person's own Gmail, with Supply Forms' Google client (Forms utils/email-sender.js, gmail-send.js, doc-attach.js).

A form's send: `ready()` first, then everything else inside `with one_at_a_time(uid)`: read the flat, refuse, `send()`, `log_sent()` at once, then the
flags. Gmail's send can fail after the mail has left, so a network error is never answered with a blind second try: the mail is looked up first."""
from __future__ import annotations

import logging
import re
import time
from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from email.message import EmailMessage
from email.policy import SMTP
from uuid import uuid4

import requests

from .. import senders
from ..db import get_props_write_conn
from . import google, kycstore, store

log = logging.getLogger(__name__)
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
MAX_FILE, MAX_TOTAL = 15 * 1024 * 1024, 20 * 1024 * 1024        # one document; all of them (Gmail takes 25 MB)
EXT = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/jpg": "jpg", "image/png": "png", "image/webp": "webp", "image/heic": "heic", "image/gif": "gif"}
RETRIES, WAIT = 2, 2        # tries after the first; seconds before looking the mail up, longer each time
HOLD = "This mail is being sent right now. Please wait a moment."


# ---------------------------------------------------------------- may it go out

def ready(user_id: int | None, uid: str | None = None) -> None:
    """Stop when a mail can't go out: sending is off, a test flat without testers, or the person has no Google permission. Writes nothing."""
    if not senders.allowed("gmail"):
        raise store.Stop("Mails are switched off in Supply CRM. Nothing was sent.", 503)
    if uid and senders.route("gmail", "anyone", uid) is None:
        raise store.Stop("This is a test flat and TEST_GMAIL_TO is not set. Nothing was sent.", 503)
    _token(user_id)


def _token(user_id) -> str:
    try:
        return google.access_token(user_id)
    except google.NotConnected as e:
        raise store.Stop(str(e), 400)       # not 401: the app would sign the person out


@contextmanager
def one_at_a_time(uid: str):
    """A second click (any worker) while this flat's mail is going out is refused, 409. Held as long as this connection's transaction is open."""
    conn = get_props_write_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_xact_lock(hashtext('forms_mail'), hashtext(%s)) AS mine", (uid,))
            if not cur.fetchone()["mine"]:
                raise store.Stop(HOLD, 409)
        yield
    finally:
        conn.close()        # rolls back (= lets go), and never raises: the mail may be out by now


# ---------------------------------------------------------------- addresses (comma-separated text in, comma-separated text out)

def _split(text: str | None) -> list[str]:
    return [a.strip() for a in (text or "").split(",") if a.strip()]


def city_cc(cc: str | None, city: str | None) -> str:
    """The city head gets a copy."""
    c = (city or "").lower()
    head = ("shashank.kumar@openhouse.in" if "gurgaon" in c or "gurugram" in c else "animesh.singh@openhouse.in" if "ghaziabad" in c or "gzb" in c
            else "abhishek.rathore@openhouse.in" if "noida" in c else None)
    return _add(cc, [head] if head else [], "")


def managers_cc(to: str | None, cc: str | None, sender: str | None) -> str:
    """Managers with one of the recipients, or the sender, in their team."""
    everyone = [a.lower() for a in (*_split(to), *_split(cc), sender or "") if a]
    names = {r["name"].lower() for r in store.query("SELECT name FROM users WHERE lower(email) = ANY(%s) AND is_active", (everyone,)) if r["name"]}
    managers = store.query("SELECT email, managed_team FROM users WHERE is_manager AND is_active AND managed_team IS NOT NULL")
    return _add(cc, [m["email"] for m in managers if names & {n.lower() for n in m["managed_team"]}], to, sender)


def staff_cc(to: str | None, cc: str | None, p: dict) -> str:
    """The flat's Assigned By and Token Requested By."""
    names = [n for n in ((p.get(c) or "").strip().lower() for c in ("assigned_by", "token_requested_by")) if n]
    return _add(cc, [r["email"] for r in store.query("SELECT email FROM users WHERE lower(name) = ANY(%s) AND is_active", (names,))], to)


def _add(cc, more: list, to, sender=None) -> str:
    there = _split(cc)
    blocked = {a.lower() for a in (*there, *_split(to), sender or "")}
    return ", ".join([*there, *(a for a in more if a and a.lower() not in blocked)])


def addresses(text: str | None) -> str:
    """Gmail refuses the whole mail for one bad address, and a field may hold two with a space between: split, drop what isn't one, no doubles."""
    out = {}
    for a in re.split(r"[,;\s]+", text or ""):
        a = re.sub(r"^<|>$", "", a)
        if re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", a):
            out.setdefault(a.lower(), a)
    return ", ".join(out.values())


# ---------------------------------------------------------------- documents: attached, a link only when that fails

def _fetch(url: str) -> tuple[bytes, str]:
    name = kycstore.name_of(url)
    if name:
        data, ctype = kycstore.read(name)
    else:
        r = requests.get(url, timeout=20)
        r.raise_for_status()
        data, ctype = r.content, (r.headers.get("content-type") or "application/octet-stream").split(";")[0].strip()
    if not data or len(data) > MAX_FILE:
        raise ValueError("empty or too large")
    return data, ctype


def _try_fetch(url: str):
    try:
        return _fetch(url)
    except Exception as e:
        return e


def collect_docs(uid: str, docs: list[dict]) -> tuple[list[tuple], dict]:
    """docs = [{key, label, url}] -> ([(filename, content_type, bytes)], {key: filename}). One that can't be fetched is only missing here: doc_line links it."""
    docs, files, attached, total = [d for d in docs if d.get("url")], [], {}, 0
    with ThreadPoolExecutor(8) as pool:
        for d, got in zip(docs, pool.map(lambda d: _try_fetch(d["url"]), docs)):
            if isinstance(got, Exception):
                log.error("attach %s/%s: %s", uid, d["key"], type(got).__name__)        # not its text: that holds the file's address
                continue
            data, ctype = got
            if total + len(data) > MAX_TOTAL:
                continue
            total += len(data)
            ext = re.search(r"\.([a-z0-9]{2,5})$", (kycstore.name_of(d["url"]) or d["url"]).split("?")[0], re.I)
            name = f"{uid}_{re.sub(r'[^A-Za-z0-9]+', '_', d['label']).strip('_')}.{ext[1].lower() if ext else EXT.get(ctype, 'bin')}"
            files.append((name, ctype, data))
            attached[d["key"]] = name
    return files, attached


def doc_line(doc: dict, attached: dict, link_text: str = "Click here to view") -> str:
    """The mail's line for one document: "Attached", else its link (a private file's lasts 7 days, the most Google allows)."""
    url = doc.get("url")
    if not url:
        return ""
    if doc["key"] in attached:
        return f"<p><strong>{doc['label']}:</strong> Attached ({attached[doc['key']]})</p>"
    name = kycstore.name_of(url)
    if name and not kycstore.configured():
        return f"<p><strong>{doc['label']}:</strong> could not be attached</p>"
    href = kycstore.signed_url(name, 7 * 24 * 60) if name else url
    return f'<p><strong>{doc["label"]}:</strong> <a href="{href}" target="_blank" style="color:#1a73e8;text-decoration:underline">{link_text}</a></p>'


# ---------------------------------------------------------------- Gmail

class GmailError(Exception):
    def __init__(self, status: int, text: str):
        self.status = status
        super().__init__(text)


def _gmail(method: str, path: str, token: str, **kw) -> dict:
    r = getattr(requests, method)(GMAIL + path, headers={"Authorization": f"Bearer {token}"}, timeout=120, **kw)
    if not r.ok:
        try:
            text = r.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            text = f"Gmail answered {r.status_code}"
        raise GmailError(r.status_code, text)
    return r.json()


def _post(token: str, raw: str, thread_id: str | None) -> dict:
    try:
        return _gmail("post", "/send", token, json={"raw": raw, **({"threadId": thread_id} if thread_id else {})})
    except GmailError as e:
        # a thread of someone else's mailbox: the References header alone keeps the mail in it for the people who have it
        if thread_id and (e.status == 404 or re.search("thread", str(e), re.I) and re.search("not found|invalid|does not exist", str(e), re.I)):
            return _gmail("post", "/send", token, json={"raw": raw})
        raise


def _find(token: str, message_id: str) -> dict | None:
    try:
        return (_gmail("get", "", token, params={"q": f"rfc822msgid:{message_id.strip('<>')}"}).get("messages") or [None])[0]
    except (GmailError, requests.RequestException, ValueError):
        return None


def _deliver(token: str, raw: str, thread_id: str | None, message_id: str) -> dict:
    for attempt in range(RETRIES + 1):
        try:
            return _post(token, raw, thread_id)
        except (GmailError, requests.RequestException) as e:
            if isinstance(e, GmailError) and e.status != 429 and e.status < 500:
                raise
            time.sleep(WAIT * (attempt + 1))        # Gmail needs a moment to list a mail that did leave
            landed = _find(token, message_id)
            if landed:
                return landed
            if attempt == RETRIES:
                raise


def _message_id(token: str, gmail_id: str) -> str | None:
    """The Message-ID Gmail gave the mail (it replaces ours): what later replies refer to."""
    try:
        found = _gmail("get", f"/{gmail_id}", token, params={"format": "metadata", "metadataHeaders": "Message-Id"})
        return next((h["value"] for h in found["payload"]["headers"] if h["name"].lower() == "message-id"), None)
    except (GmailError, requests.RequestException, ValueError, KeyError):
        return None


def send(user: dict, *, uid: str, to: str, cc: str | None, subject: str, html: str, pdfs=(), attachments=(), thread_id: str | None = None,
         references: str | None = None) -> dict:
    """pdfs = [(filename, bytes)], attachments = [(filename, content_type, bytes)] (collect_docs). A test flat's mail goes to TEST_GMAIL_TO, without CC.
    -> {gmail_id, thread_id, message_id, to, cc, subject}: hand it to log_sent. Raises Stop (nothing went out)."""
    to, cc = addresses(senders.route("gmail", to, uid)), "" if uid.strip().upper() in senders.TEST_UIDS else addresses(cc)
    if not to:
        raise store.Stop("No valid address to send this mail to.")
    m = EmailMessage(policy=SMTP)
    ours = f"<{int(time.time() * 1000)}.{uuid4().hex}@openhouse.in>"
    m["Message-ID"], m["From"], m["To"], m["Subject"] = ours, user["email"], to, subject
    if cc:
        m["Cc"] = cc
    if references:
        m["In-Reply-To"] = m["References"] = references
    m.set_content(html, subtype="html", cte="base64")
    for name, ctype, data in (*((n, "application/pdf", d) for n, d in pdfs), *attachments):
        main, _, sub = ctype.partition("/")
        m.add_attachment(data, maintype=main if sub else "application", subtype=sub or "octet-stream", filename=name)
    data = m.as_bytes(policy=SMTP.clone(max_line_length=None))       # headers on one line each: Python breaks a long Message-ID when it folds
    token = _token(user["id"])
    try:
        sent = _deliver(token, urlsafe_b64encode(data).decode().rstrip("="), thread_id, ours)
    except GmailError as e:
        raise store.Stop(google.AGAIN, 400) if e.status == 401 else store.Stop(str(e) or "Failed to send email", 500)
    except requests.RequestException:
        log.exception("mail for %s did not go out", uid)
        raise store.Stop("Failed to send email: Gmail could not be reached.", 500)
    return {"gmail_id": sent["id"], "thread_id": sent.get("threadId"), "message_id": _message_id(token, sent["id"]) or ours, "to": to, "cc": cc, "subject": subject}


def log_sent(uid: str, action: str, user: dict, sent: dict) -> None:
    """Forms' one activity_logs row per mail that went out (Transaction Management dates the token from it), saved on its own right after the send, so
    nothing that fails later can lose it. Never raises: the mail is out."""
    try:
        store.run(uid, lambda cur: store.note(cur, uid, action, "email", {"email": user["email"]},
                                              {"to": _split(sent["to"]), "cc": _split(sent["cc"]), "gmail_id": sent["gmail_id"], "subject": sent["subject"]}))
    except Exception:
        log.exception("%s for %s WAS SENT (gmail id %s) but its log row was not saved", action, uid, sent["gmail_id"])
