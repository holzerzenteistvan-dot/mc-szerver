from __future__ import annotations

import hashlib
import hmac
import time
from collections import defaultdict, deque
from typing import Deque

from fastapi import HTTPException, Request, status

from core.config import settings

SESSION_COOKIE = "partner_admin_session"
SESSION_TTL_SECONDS = 12 * 60 * 60
_LOGIN_ATTEMPTS: dict[str, Deque[float]] = defaultdict(deque)


def _signature(expires_at: int) -> str:
    secret = settings.admin_password.encode("utf-8")
    message = str(expires_at).encode("ascii")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def create_session_token() -> str:
    expires_at = int(time.time()) + SESSION_TTL_SECONDS
    return f"{expires_at}.{_signature(expires_at)}"


def verify_session_token(token: str) -> bool:
    try:
        expires_raw, provided_signature = token.split(".", 1)
        expires_at = int(expires_raw)
    except (ValueError, AttributeError):
        return False
    if expires_at < int(time.time()) or expires_at > int(time.time()) + SESSION_TTL_SECONDS + 60:
        return False
    return hmac.compare_digest(provided_signature, _signature(expires_at))


def check_login_rate_limit(client_ip: str) -> None:
    now = time.monotonic()
    attempts = _LOGIN_ATTEMPTS[client_ip]
    while attempts and now - attempts[0] > 15 * 60:
        attempts.popleft()
    if len(attempts) >= 5:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Túl sok sikertelen belépési kísérlet. Próbáld újra 15 perc múlva.",
        )


def record_login_attempt(client_ip: str) -> None:
    _LOGIN_ATTEMPTS[client_ip].append(time.monotonic())


def clear_login_attempts(client_ip: str) -> None:
    _LOGIN_ATTEMPTS.pop(client_ip, None)


def require_admin(request: Request) -> bool:
    if not settings.admin_password:
        raise HTTPException(status_code=503, detail="Az adminfelület jelszava nincs beállítva.")

    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()
        if hmac.compare_digest(supplied, settings.admin_password):
            return True

    cookie = request.cookies.get(SESSION_COOKIE, "")
    if verify_session_token(cookie):
        return True

    raise HTTPException(status_code=401, detail="A művelethez adminisztrátori belépés szükséges.")
