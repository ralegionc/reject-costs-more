"""Sign in with GitHub (OAuth 2.0 authorization-code flow) and a signed session cookie (JWT)."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .db import SessionLocal
from .models import User

AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
API_URL = "https://api.github.com"
SESSION_COOKIE = "rcm_session"
STATE_COOKIE = "rcm_oauth_state"
SESSION_DAYS = 30

router = APIRouter(prefix="/api/auth")


def enabled() -> bool:
    return bool(config.GITHUB_CLIENT_ID and config.GITHUB_CLIENT_SECRET and config.SESSION_SECRET)


def _secure() -> bool:
    return config.PUBLIC_URL.startswith("https://")


def make_session(user_id: int) -> str:
    exp = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    return jwt.encode({"sub": str(user_id), "exp": exp}, config.SESSION_SECRET, algorithm="HS256")


def read_session(token: str | None) -> int | None:
    if not token or not config.SESSION_SECRET:
        return None
    try:
        return int(jwt.decode(token, config.SESSION_SECRET, algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def get_session():
    with SessionLocal() as session:
        yield session


def optional_user(request: Request, session: Session = Depends(get_session)) -> User | None:
    user_id = read_session(request.cookies.get(SESSION_COOKIE))
    return session.get(User, user_id) if user_id else None


def current_user(user: User | None = Depends(optional_user)) -> User:
    if not user:
        raise HTTPException(401, "Sign in first.")
    return user


@router.get("/login")
def login():
    if not enabled():
        raise HTTPException(503, "Sign-in is not configured on this server.")
    state = secrets.token_urlsafe(24)
    query = urlencode({
        "client_id": config.GITHUB_CLIENT_ID,
        "redirect_uri": f"{config.PUBLIC_URL}/api/auth/callback",
        "scope": "user:email",
        "state": state,
    })
    response = RedirectResponse(f"{AUTHORIZE_URL}?{query}")
    response.set_cookie(STATE_COOKIE, state, max_age=600, httponly=True, secure=_secure(), samesite="lax")
    return response


@router.get("/callback")
async def callback(request: Request, code: str = "", state: str = "", session: Session = Depends(get_session)):
    if not enabled():
        raise HTTPException(503, "Sign-in is not configured on this server.")
    expected = request.cookies.get(STATE_COOKIE)
    if not code or not state or not expected or not secrets.compare_digest(state, expected):
        raise HTTPException(400, "Sign-in expired or was tampered with. Try again.")

    async with httpx.AsyncClient(timeout=15) as client:
        token_resp = await client.post(TOKEN_URL, headers={"Accept": "application/json"}, data={
            "client_id": config.GITHUB_CLIENT_ID, "client_secret": config.GITHUB_CLIENT_SECRET,
            "code": code, "redirect_uri": f"{config.PUBLIC_URL}/api/auth/callback",
        })
        access_token = token_resp.json().get("access_token")
        if not access_token:
            raise HTTPException(400, "GitHub did not accept the sign-in.")
        headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/vnd.github+json"}
        profile = (await client.get(f"{API_URL}/user", headers=headers)).json()
        emails = (await client.get(f"{API_URL}/user/emails", headers=headers)).json()

    primary = next((e["email"] for e in emails if isinstance(e, dict) and e.get("primary") and e.get("verified")),
                   None)
    user = session.scalars(select(User).where(User.github_id == profile["id"])).first()
    if not user:
        user = User(github_id=profile["id"], login=profile["login"])
        session.add(user)
    user.login, user.email = profile["login"], primary or user.email
    session.commit()

    response = RedirectResponse(f"{config.PUBLIC_URL}/")
    response.set_cookie(SESSION_COOKIE, make_session(user.id), max_age=SESSION_DAYS * 86400, httponly=True,
                        secure=_secure(), samesite="lax")
    response.delete_cookie(STATE_COOKIE)
    return response


@router.get("/me")
def me(user: User | None = Depends(optional_user)):
    return {"enabled": enabled(), "user": {"login": user.login, "has_email": bool(user.email)} if user else None}


@router.post("/logout")
def logout():
    response = RedirectResponse(f"{config.PUBLIC_URL}/", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response
