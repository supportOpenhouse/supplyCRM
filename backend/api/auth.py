"""Google OAuth login + JWT issuance.

Login flow:
  1. Frontend uses Google Identity Services to obtain an `id_token` JWT.
  2. Frontend POSTs `{ id_token }` to /api/auth/google.
  3. Backend verifies the token, enforces openhouse.in domain, looks the person up
     (people.who) and issues an app JWT that carries only the email.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import Blueprint, g, jsonify, request
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from .. import config
from ..db import get_conn
from ..services import access, people
from ..services.activity import log as log_activity
from ..forms import google as forms_google

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _issue_jwt(user: dict) -> str:
    """The token says only who you are; role and scope are read from the database on every request (require_auth)."""
    email = user["email"].lower()
    payload = {
        "sub": email,
        "email": email,
        "name": user.get("name"),
        "exp": datetime.now(tz=timezone.utc) + timedelta(hours=config.JWT_EXPIRY_HOURS),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)


def _user(person: dict) -> dict:
    """g.user for a people.who result. id / cities = the Direct row's, kept for existing code and the frontend."""
    d = person["direct"]
    return {
        "id": d["id"] if d else None,
        "email": person["email"],
        "name": person["name"],
        "role": "admin" if people.is_admin(person) else "member",
        "cities": (d["cities"] or []) if d else [],
        "person": person,
    }


def _public_user(user: dict) -> dict:
    """What the frontend gets: g.user without the raw person, plus the pages they may open, the level on each (access: read / full)
    and the text to show when they try to change something on a page they may only read (read_only)."""
    viewer = g.get("view_by")   # set by bearer_email while a super admin views as this person
    return {**{k: v for k, v in user.items() if k != "person"}, "pages": access.pages(user["person"]),
            "access": access.levels(user["person"]), "read_only": config.VIEWING_READ_ONLY if viewer else config.READ_ONLY_TEXT,
            "super_admin": (viewer or user["email"]).lower() in config.SUPER_ADMINS, "viewing_as": bool(viewer),
            "token_approver": access.approves_tokens(user["person"])}


NO_ACCESS = "No Supply CRM access for this email. Ask an admin to add you, or to switch you back on, on the Users page."


@bp.post("/google")
def google_login():
    body = request.get_json(silent=True) or {}
    token = body.get("id_token")
    if not token:
        return jsonify({"error": "missing id_token"}), 400
    if not config.GOOGLE_OAUTH_CLIENT_ID:
        return jsonify({"error": "server not configured for Google OAuth"}), 500

    try:
        info = id_token.verify_oauth2_token(
            token, google_requests.Request(), config.GOOGLE_OAUTH_CLIENT_ID
        )
    except ValueError as e:
        return jsonify({"error": f"invalid id_token: {e}"}), 401

    return _signed_in(info)


@bp.get("/google/client")
def google_client():
    """What the login page needs for Forms' Google client; {} while it isn't set up: then the page uses the plain Google button."""
    return jsonify({"client_id": config.GOOGLE_OAUTH_CLIENT_ID, "scope": " ".join(forms_google.SCOPES)} if forms_google.configured() else {})


@bp.post("/google/code")
def google_code():
    """Sign-in through Forms' Google client: {code} from Google's redirect to our /login page. Also keeps the person's Gmail and Calendar
    permission, which the forms' mails and Transaction Management's staff mails are sent with (forms/google.py)."""
    code = (request.get_json(silent=True) or {}).get("code")
    if not code or not forms_google.configured():
        return jsonify({"error": "Google sign-in is not set up"}), 400
    tokens = forms_google.exchange(code, config.FRONTEND_ORIGIN.rstrip("/") + "/login")
    if not tokens:
        return jsonify({"error": "Google didn't accept this sign-in. Please try again."}), 401
    try:
        info = id_token.verify_oauth2_token(tokens["id_token"], google_requests.Request(), config.GOOGLE_OAUTH_CLIENT_ID)
    except ValueError as e:
        return jsonify({"error": f"invalid id_token: {e}"}), 401
    return _signed_in(info, tokens)


def _signed_in(info: dict, tokens: dict | None = None):
    """Google says who it is: our own rules, then our token."""
    email = (info.get("email") or "").lower()
    if not email or not info.get("email_verified"):
        return jsonify({"error": "email not verified"}), 401
    if not email.endswith("@" + config.ALLOWED_EMAIL_DOMAIN):
        return jsonify({"error": f"only @{config.ALLOWED_EMAIL_DOMAIN} accounts allowed"}), 403

    # Anyone with an active row in any user table gets in; unknown emails are refused, not auto-provisioned.
    person = people.who(email)
    if not person:
        return jsonify({"error": NO_ACCESS}), 403
    user = _user(person)

    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            log_activity(
                cur,
                actor_user_id=user["id"],  # NULL for someone with no Direct row
                actor_email=email,
                entity_type="auth",
                entity_id=email,
                action="login",
                metadata={"ip": request.remote_addr, "ua": request.headers.get("User-Agent"), "app": "supplycrm"},
            )
    finally:
        conn.close()
    out = {"token": _issue_jwt(user), "user": _public_user(user)}
    if tokens and person["forms"] and not forms_google.remember(email, tokens):
        out["google_missing"] = True        # they left Gmail unticked: signed in, but no form mail can go out from their account
    return jsonify(out)


READS = ("GET", "HEAD", "OPTIONS")


def bearer_email():
    """(email, None) from the request's bearer token, or (None, the refusal). Also used by direct/api/auth.py and cp/auth.py.
    "View as": a super admin (config.SUPER_ADMINS, still active) sending `X-View-As: <email>` is that person for this request,
    read only: their email comes back, g.view_by = the super admin's, and anything but GET / HEAD / OPTIONS is refused (403)."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None, (jsonify({"error": "missing bearer token"}), 401)
    try:
        payload = jwt.decode(auth[len("Bearer "):], config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        return None, (jsonify({"error": "token expired"}), 401)
    except jwt.InvalidTokenError:
        return None, (jsonify({"error": "invalid token"}), 401)
    email = payload["email"]  # tokens from before Dec 2026 have sub = Direct id, but all carry email
    viewed = request.headers.get("X-View-As", "").strip().lower()
    if not viewed or viewed == email.lower():
        return email, None
    if email.lower() not in config.SUPER_ADMINS or not people.who(email):
        return None, (jsonify({"error": "Only a super admin can view as someone else"}), 403)
    if request.method not in READS:
        return None, (jsonify({"error": config.VIEWING_READ_ONLY}), 403)
    g.view_by = email.lower()
    return viewed, None


def require_auth(*allowed_roles: str):
    """Decorator: require a valid JWT and (optionally) one of allowed_roles ("admin" = people.is_admin, else "member").

    The person is read from the database on every request (people.who), so a deactivated or removed person is
    refused at once. It says nothing about what they may open or change: every page's route uses require_page.
    On success, sets `g.user = {id, email, name, role, cities, person}`.
    """
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            email, refused = bearer_email()
            if refused:
                return refused
            person = people.who(email)
            if not person:
                if g.get("view_by"):   # the person viewed as, not the super admin's own session
                    return jsonify({"error": f"{email} has no active account"}), 403
                return jsonify({"error": "this account is no longer active"}), 401
            g.user = _user(person)
            if allowed_roles and g.user["role"] not in allowed_roles:
                return jsonify({"error": "forbidden"}), 403
            return fn(*args, **kwargs)
        return wrapper
    return deco


def require_page(page: str):
    """Decorator: a valid JWT (require_auth) and the page's level (access.level): a read needs "read", anything else "full"."""
    def deco(fn):
        @wraps(fn)
        def check(*args, **kwargs):
            level = access.level(g.user["person"], page)
            if level is None:
                return jsonify({"error": "You don't have access to this page"}), 403
            if level != "full" and request.method not in READS:
                return jsonify({"error": config.READ_ONLY_TEXT}), 403
            return fn(*args, **kwargs)
        return require_auth()(check)
    return deco


@bp.post("/dev-login")
def dev_login():
    """Local-dev bypass of Google sign-in. Off unless DEV_LOGIN_EMAIL is set, and only
    for requests from this machine. Issues a normal JWT for that active person."""
    if not config.DEV_LOGIN_EMAIL or request.remote_addr not in ("127.0.0.1", "::1"):
        return jsonify({"error": "not found"}), 404
    person = people.who(config.DEV_LOGIN_EMAIL)
    if not person:
        return jsonify({"error": f"DEV_LOGIN_EMAIL {config.DEV_LOGIN_EMAIL} is not an active person"}), 403
    user = _user(person)
    return jsonify({"token": _issue_jwt(user), "user": _public_user(user)})


@bp.get("/me")
@require_auth()
def me():
    return jsonify({"user": _public_user(g.user)})


@bp.get("/people")
@require_auth()
def everyone():
    """Everyone a super admin may view as (people.everyone). Also answers while they view as someone."""
    if (g.get("view_by") or g.user["email"]).lower() not in config.SUPER_ADMINS:
        return jsonify({"error": "forbidden"}), 403
    return jsonify({"people": people.everyone()})
