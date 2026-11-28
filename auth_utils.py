from urllib.parse import urlsplit

import bcrypt as _bcrypt
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from fastapi import Request

import database

_serializer: URLSafeTimedSerializer | None = None
_session_max_age: int = 86400


def init_auth(secret_key: str, session_expire_hours: int = 24):
    global _serializer, _session_max_age
    _serializer = URLSafeTimedSerializer(secret_key)
    _session_max_age = session_expire_hours * 3600


def safe_next(value: str | None) -> str:
    """``value`` if it is a path inside the panel, otherwise ``/`` (design D9: no open redirect).

    Accepted: starts with a single ``/``, no scheme or host, no backslash (browsers read ``/\\``
    as ``//``), no control or space characters, nothing percent-encoded into a slash or a
    backslash, and not the login or logout page.
    """
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/"
    if any(ch in value for ch in "\\") or any(ord(ch) < 0x21 or ord(ch) == 0x7F for ch in value):
        return "/"
    lowered = value.lower()
    if "%2f" in lowered or "%5c" in lowered:
        return "/"
    parts = urlsplit(value)
    if parts.scheme or parts.netloc or parts.path in ("/login", "/logout"):
        return "/"
    return value


def session_max_age() -> int:
    """Seconds a session stays valid (app.session_expire_hours). Used for the cookie too."""
    return _session_max_age


def hash_password(password: str) -> str:
    return _bcrypt.hashpw(password.encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    return _bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))


def create_session_token(user_id: int) -> str:
    return _serializer.dumps(user_id, salt="session")


def verify_session_token(token: str) -> int | None:
    try:
        return _serializer.loads(token, salt="session", max_age=_session_max_age)
    except (BadSignature, SignatureExpired):
        return None


async def optional_user(request: Request) -> dict | None:
    """The logged-in user on a public route (where the middleware does not load it), or None."""
    user = getattr(request.state, "user", None)
    if user:
        return user
    token = request.cookies.get("session")
    user_id = verify_session_token(token) if token else None
    return await database.get_user_by_id(user_id) if user_id else None


async def get_current_user(request: Request) -> dict:
    """FastAPI dependency — returns user dict or raises redirect stored in request state."""
    return request.state.user
