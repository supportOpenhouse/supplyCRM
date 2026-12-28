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
    """What the frontend gets: g.user without the raw person, plus the pages they may open (access.can)
    and, for someone who may only look, the text to show when they try an action (read_only)."""
    return {**{k: v for k, v in user.items() if k != "person"}, "pages": access.pages(user["person"]),
            "read_only": config.MEMBERS_READ_ONLY if user["role"] != "admin" else ""}


NO_ACCESS = "No Supply CRM access for this email. CP staff: ask an admin to add your email to the CP portal."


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
    return jsonify({"token": _issue_jwt(user), "user": _public_user(user)})


def bearer_email():
    """(email, None) from the request's bearer token, or (None, the 401 answer). Also used by direct/api/auth.py."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None, (jsonify({"error": "missing bearer token"}), 401)
    try:
        payload = jwt.decode(auth[len("Bearer "):], config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        return None, (jsonify({"error": "token expired"}), 401)
    except jwt.InvalidTokenError:
        return None, (jsonify({"error": "invalid token"}), 401)
    return payload["email"], None  # tokens from before Dec 2026 have sub = Direct id, but all carry email


def require_auth(*allowed_roles: str):
    """Decorator: require a valid JWT and (optionally) one of allowed_roles ("admin" = people.is_admin, else "member").

    The person is read from the database on every request (people.who), so a deactivated or removed person is
    refused at once. While config.MEMBERS_READ_ONLY is set, only admins get past a request that isn't a read.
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
                return jsonify({"error": "this account is no longer active"}), 401
            g.user = _user(person)
            if allowed_roles and g.user["role"] not in allowed_roles:
                return jsonify({"error": "forbidden"}), 403
            if config.MEMBERS_READ_ONLY and g.user["role"] != "admin" and request.method not in ("GET", "HEAD", "OPTIONS"):
                return jsonify({"error": config.MEMBERS_READ_ONLY}), 403
            return fn(*args, **kwargs)
        return wrapper
    return deco


def require_page(page: str):
    """Decorator: a valid JWT (require_auth) and access.can(person, page), else 403."""
    def deco(fn):
        @wraps(fn)
        def check(*args, **kwargs):
            if not access.can(g.user["person"], page):
                return jsonify({"error": "You don't have access to this page"}), 403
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
