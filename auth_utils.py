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


async def get_current_user(request: Request) -> dict:
    """FastAPI dependency — returns user dict or raises redirect stored in request state."""
    return request.state.user
