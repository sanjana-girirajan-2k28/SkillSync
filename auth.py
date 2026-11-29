"""Google OAuth and signed browser-session helpers."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Optional

import requests
from dotenv import load_dotenv
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

import models

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

SESSION_COOKIE = "skillsync_session"
STATE_COOKIE = "skillsync_oauth_state"
SESSION_TTL = 60 * 60 * 24 * 14
GOOGLE_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"


def configured() -> bool:
    return all(os.getenv(k) for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "SESSION_SECRET"))


def any_oauth_setting() -> bool:
    return any(os.getenv(k) for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"))


def redirect_uri(request: Request) -> str:
    return os.getenv("GOOGLE_REDIRECT_URI") or str(request.url_for("google_callback"))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _sign(payload: str) -> str:
    secret = os.getenv("SESSION_SECRET")
    if not secret:
        raise HTTPException(503, "Login is not configured. Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and SESSION_SECRET.")
    return _b64(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())


def make_session(account_id: int) -> str:
    payload = _b64(json.dumps({"sub": account_id, "exp": int(time.time()) + SESSION_TTL},
                              separators=(",", ":")).encode())
    return f"{payload}.{_sign(payload)}"


def read_session(token: Optional[str]) -> Optional[int]:
    if not token:
        return None
    try:
        payload, signature = token.split(".", 1)
        if not hmac.compare_digest(signature, _sign(payload)):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if int(data["exp"]) < int(time.time()):
            return None
        account_id = int(data["sub"])
        return account_id if account_id > 0 else None
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


def cookie_secure(request: Request) -> bool:
    configured_value = os.getenv("COOKIE_SECURE")
    if configured_value is not None:
        return configured_value.lower() in {"1", "true", "yes"}
    return request.url.scheme == "https"


def login_redirect(request: Request) -> RedirectResponse:
    if not configured():
        raise HTTPException(503, "Google login is not configured. Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, and SESSION_SECRET.")
    state = secrets.token_urlsafe(32)
    response = RedirectResponse(
        GOOGLE_AUTHORIZE
        + "?response_type=code"
        + "&client_id=" + requests.utils.quote(os.environ["GOOGLE_CLIENT_ID"], safe="")
        + "&redirect_uri=" + requests.utils.quote(redirect_uri(request), safe="")
        + "&scope=openid%20email%20profile"
        + "&state=" + requests.utils.quote(state, safe="")
        + "&prompt=select_account",
        status_code=302,
    )
    response.set_cookie(STATE_COOKIE, state, max_age=600, httponly=True, secure=cookie_secure(request),
                        samesite="lax", path="/")
    return response


def google_callback(request: Request, db: Session, code: str, state: str) -> RedirectResponse:
    expected_state = request.cookies.get(STATE_COOKIE)
    if not expected_state or not hmac.compare_digest(state, expected_state):
        raise HTTPException(400, "Google sign-in state did not match. Please try again.")
    try:
        token_response = requests.post(
            GOOGLE_TOKEN,
            data={"code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"],
                  "client_secret": os.environ["GOOGLE_CLIENT_SECRET"], "redirect_uri": redirect_uri(request),
                  "grant_type": "authorization_code"},
            headers={"Accept": "application/json"}, timeout=15,
        )
        token_response.raise_for_status()
        access_token = token_response.json().get("access_token")
        if not access_token:
            raise ValueError("Google did not return an access token.")
        profile_response = requests.get(GOOGLE_USERINFO, headers={"Authorization": f"Bearer {access_token}"},
                                        timeout=15)
        profile_response.raise_for_status()
        profile = profile_response.json()
    except (requests.RequestException, ValueError) as exc:
        raise HTTPException(502, f"Google sign-in failed: {type(exc).__name__}. Please try again.") from None

    subject, email = profile.get("sub"), profile.get("email")
    if not subject or not email or profile.get("email_verified") is not True:
        raise HTTPException(401, "Google did not provide a verified email address.")
    account = db.query(models.Account).filter_by(google_sub=subject).one_or_none()
    if account is None:
        account = db.query(models.Account).filter_by(email=email.lower()).one_or_none()
    if account is None:
        account = models.Account(google_sub=subject, email=email.lower(), name=profile.get("name") or email,
                                 picture=profile.get("picture"))
        db.add(account)
    else:
        account.google_sub = subject
        account.email = email.lower()
        account.name = profile.get("name") or email
        account.picture = profile.get("picture")
    db.commit()
    db.refresh(account)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(SESSION_COOKIE, make_session(account.id), max_age=SESSION_TTL, httponly=True,
                        secure=cookie_secure(request), samesite="lax", path="/")
    response.delete_cookie(STATE_COOKIE, path="/", httponly=True, secure=cookie_secure(request), samesite="lax")
    return response


def current_account(request: Request, db: Session) -> Optional[models.Account]:
    if not configured():
        return None
    account_id = read_session(request.cookies.get(SESSION_COOKIE))
    if account_id is None:
        return None
    return db.get(models.Account, account_id)
