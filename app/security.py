import base64
import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Optional

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, models as m
from .db import get_db

COOKIE = "ss_session"
ADMIN_COOKIE = "ss_admin_session"


# ---------- passwords (scrypt from the standard library) ----------
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        _, s, h = stored.split("$")
        salt, want = base64.b64decode(s), base64.b64decode(h)
        got = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(got, want)
    except Exception:
        return False


DUMMY_HASH = hash_password("not-a-real-password")  # keeps login timing similar for unknown users


# ---------- client address and rate limits ----------
def client_ip(request: Request) -> str:
    if config.TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


_hits: dict = defaultdict(deque)


def limit(name: str, key: str, max_hits: int, window_s: int) -> None:
    """Allow max_hits per window_s for (name, key). Raises 429 beyond that."""
    q = _hits[(name, key)]
    cutoff = time.monotonic() - window_s
    while q and q[0] < cutoff:
        q.popleft()
    if len(q) >= max_hits:
        raise HTTPException(429, "Too many attempts. Please wait a few minutes and try again.")
    q.append(time.monotonic())


def reset_limits() -> None:
    _hits.clear()


# ---------- sessions ----------
def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: m.User, hours: int) -> str:
    token = secrets.token_urlsafe(32)
    db.add(m.SessionRow(token_hash=_h(token), user_id=user.id, expires_at=m.now() + timedelta(hours=hours)))
    return token


def set_cookie(response: Response, token: str, hours: int) -> None:
    response.set_cookie(COOKIE, token, max_age=hours * 3600, httponly=True, samesite="lax",
                        secure=config.COOKIE_SECURE, path="/")


def clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/")


def set_admin_cookie(response: Response, token: str, hours: int) -> None:
    response.set_cookie(ADMIN_COOKIE, token, max_age=hours * 3600, httponly=True, samesite="lax",
                        secure=config.COOKIE_SECURE, path="/")


def clear_admin_cookie(response: Response) -> None:
    response.delete_cookie(ADMIN_COOKIE, path="/")


def current_user(request: Request, db: Session = Depends(get_db)) -> Optional[m.User]:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    row = db.get(m.SessionRow, _h(token))
    if not row or row.expires_at < m.now():
        return None
    user = db.get(m.User, row.user_id)
    return user if user and user.is_active else None


def end_session(db: Session, request: Request) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        row = db.get(m.SessionRow, _h(token))
        if row:
            db.delete(row)


def current_admin_user(request: Request, db: Session = Depends(get_db)) -> Optional[m.User]:
    token = request.cookies.get(ADMIN_COOKIE)
    if not token:
        return None
    row = db.get(m.SessionRow, _h(token))
    if not row or row.expires_at < m.now():
        return None
    user = db.get(m.User, row.user_id)
    return user if user and user.is_active and user.role == "admin" else None


def end_admin_session(db: Session, request: Request) -> None:
    token = request.cookies.get(ADMIN_COOKIE)
    if token:
        row = db.get(m.SessionRow, _h(token))
        if row:
            db.delete(row)


def login_required(user: Optional[m.User] = Depends(current_user)) -> m.User:
    if not user or user.role == "admin":
        raise HTTPException(401, "Please log in")
    return user


def patient_required(user: m.User = Depends(login_required)) -> m.User:
    if user.role != "patient":
        raise HTTPException(403, "This is for patients")
    return user


def doctor_required(user: m.User = Depends(login_required)) -> m.User:
    if user.role != "doctor":
        raise HTTPException(403, "This is for doctors and health workers")
    return user


def admin_ip_ok(request: Request) -> bool:
    return not config.ADMIN_IP_ALLOWLIST or client_ip(request) in config.ADMIN_IP_ALLOWLIST


def admin_required(request: Request, admin: Optional[m.User] = Depends(current_admin_user)) -> m.User:
    if not admin_ip_ok(request):
        raise HTTPException(404, "Not found")  # do not reveal that an admin area exists
    if not admin:
        raise HTTPException(401, "Admin login required")
    return admin
