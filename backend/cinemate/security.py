"""Password hashing (Argon2id), JWT session tokens, rate limiting and input sanitising."""
from __future__ import annotations

import re
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, Request

from .config import ACCESS_TOKEN_MINUTES, JWT_ALGORITHM, RATE_LIMIT_MULTIPLIER, SECRET_KEY

_ph = PasswordHasher()  # Argon2id, OWASP-recommended parameters by default
COOKIE_NAME = "cinemate_session"


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")


def create_token(user_id: int, token_version: int, minutes: int = ACCESS_TOKEN_MINUTES) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "tv": token_version, "iat": now, "exp": now + timedelta(minutes=minutes)}
    return jwt.encode(payload, SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        return None


PASSWORD_RE = re.compile(r"^(?=.*[A-Za-z])(?=.*\d).{8,128}$")
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.]{3,30}$")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(s: str | None, max_len: int) -> str:
    """Strip control characters and trim. HTML is never rendered raw by the client (React escapes),
    so we store user text verbatim rather than mangling it with entity encoding."""
    if not s:
        return ""
    return _CTRL.sub("", s).strip()[:max_len]


class RateLimiter:
    """In-process sliding-window limiter (single-node MVP; swap for Redis when scaling out)."""

    def __init__(self) -> None:
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window: float) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                retry = int(window - (now - q[0])) + 1
                raise HTTPException(429, "Çok fazla istek. Lütfen biraz sonra tekrar deneyin.", headers={"Retry-After": str(retry)})
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def rate_limit(bucket: str, limit: int, window: float = 60.0):
    def dep(request: Request) -> None:
        limiter.check(f"{bucket}:{client_ip(request)}", limit * RATE_LIMIT_MULTIPLIER, window)
    return dep
