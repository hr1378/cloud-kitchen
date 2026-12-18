"""Email + password auth issuing opaque bearer tokens.

Simplest viable scheme: token is a random 256-bit string; only its SHA-256
hash is stored. No JWT dependency, instant revocation via `revoked` flag.
"""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from werkzeug.security import check_password_hash, generate_password_hash

from ..extensions import db
from ..models import AuthToken, User

TOKEN_TTL_DAYS = 30
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _utcnow():
    return datetime.now(timezone.utc)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def register(email: str, password: str) -> tuple[User, str]:
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise AuthError("INVALID_EMAIL", "Valid email required")
    if len(password or "") < 8:
        raise AuthError("WEAK_PASSWORD", "Password must be at least 8 characters")
    if db.session.scalar(select(User).where(User.email == email)):
        raise AuthError("EMAIL_TAKEN", "An account with this email already exists", 409)

    user = User(email=email, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.flush()
    token = _issue_token(user)
    db.session.commit()
    return user, token


def login(email: str, password: str) -> tuple[User, str]:
    email = (email or "").strip().lower()
    user = db.session.scalar(select(User).where(User.email == email))
    if user is None or not check_password_hash(user.password_hash, password or ""):
        raise AuthError("BAD_CREDENTIALS", "Invalid email or password", 401)
    if not user.is_active:
        raise AuthError("ACCOUNT_DISABLED", "Account disabled", 403)
    token = _issue_token(user)
    db.session.commit()
    return user, token


def _issue_token(user: User) -> str:
    raw = secrets.token_urlsafe(32)
    db.session.add(AuthToken(
        user_id=user.id,
        token_hash=_hash(raw),
        expires_at=_utcnow() + timedelta(days=TOKEN_TTL_DAYS),
    ))
    return raw


def resolve_token(raw: str | None) -> User | None:
    """Bearer token -> User, or None. Touches last_used_at."""
    if not raw:
        return None
    token = db.session.scalar(
        select(AuthToken).where(AuthToken.token_hash == _hash(raw))
    )
    if token is None or token.revoked:
        return None
    if token.expires_at and token.expires_at < _utcnow():
        return None
    now = _utcnow()
    last_used = token.last_used_at
    if last_used is None:
        token.last_used_at = now
        db.session.commit()
    else:
        if last_used.tzinfo is None:
            last_used = last_used.replace(tzinfo=timezone.utc)
        if now - last_used >= timedelta(minutes=5):
            token.last_used_at = now
            db.session.commit()
    return token.user


def logout(raw: str | None) -> None:
    if not raw:
        return
    token = db.session.scalar(select(AuthToken).where(AuthToken.token_hash == _hash(raw)))
    if token:
        token.revoked = True
        db.session.commit()


def bearer_token() -> str | None:
    """Extract `Authorization: Bearer <token>` from the current request."""
    from flask import request
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:].strip()
    # EventSource can't set headers — allow ?token= for SSE endpoints only
    if request.endpoint and request.endpoint.startswith("api_v1.realtime"):
        return request.args.get("token")
    return None
