import hmac
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable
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


class LoginLimiter:
    """Failed logins per (address, username) and per address, in sliding windows (design D12).

    5 failures for one username from one address within 15 minutes lock that pair for 15
    minutes; more than 20 failures from one address, whatever the usernames, lock the address.
    In memory, bounded (oldest entries evicted), thread-safe; a restart clears it (accepted by
    the spec). The clock is injectable so tests move time instead of sleeping.
    """

    USERNAME_LIMIT = 5
    ADDRESS_LIMIT = 20
    WINDOW = 15 * 60
    LOCK = 15 * 60

    def __init__(self, clock: Callable[[], float] = time.monotonic, max_keys: int = 10_000):
        self._clock, self._max = clock, max_keys
        self._failures: OrderedDict[tuple, deque] = OrderedDict()   # ("user", addr, name) / ("addr", addr)
        self._locks: OrderedDict[tuple, float] = OrderedDict()      # same keys -> locked until
        self._mutex = threading.Lock()

    @staticmethod
    def _keys(address: str, username: str) -> tuple[tuple, tuple]:
        return ("user", address, username.strip().lower()), ("addr", address)

    def _record(self, key: tuple, now: float) -> int:
        times = self._failures.pop(key, None) or deque()
        while times and times[0] <= now - self.WINDOW:
            times.popleft()
        times.append(now)
        self._failures[key] = times                 # most recent at the end
        while len(self._failures) > self._max:
            self._failures.popitem(last=False)
        return len(times)

    def _lock(self, key: tuple, now: float) -> None:
        self._locks.pop(key, None)
        self._locks[key] = now + self.LOCK
        while len(self._locks) > self._max:
            self._locks.popitem(last=False)

    def _remaining(self, key: tuple, now: float) -> float | None:
        until = self._locks.get(key)
        if until is None:
            return None
        if until <= now:
            del self._locks[key]
            return None
        return until - now

    def locked(self, address: str, username: str) -> float | None:
        """Seconds until a login for ``username`` from ``address`` is allowed again, or None."""
        with self._mutex:
            now = self._clock()
            remaining = [r for r in (self._remaining(k, now) for k in self._keys(address, username)) if r]
            return max(remaining) if remaining else None

    def failed(self, address: str, username: str) -> str | None:
        """Record a failed login. Returns "username" or "address" when it starts a lock."""
        with self._mutex:
            now = self._clock()
            user_key, address_key = self._keys(address, username)
            started = None
            if self._record(user_key, now) >= self.USERNAME_LIMIT and self._remaining(user_key, now) is None:
                self._lock(user_key, now)
                started = "username"
            if self._record(address_key, now) > self.ADDRESS_LIMIT and self._remaining(address_key, now) is None:
                self._lock(address_key, now)
                started = "address"
            return started

    def succeeded(self, address: str, username: str) -> None:
        """A correct login clears that username's failures for the address (not the address's)."""
        with self._mutex:
            user_key, _ = self._keys(address, username)
            self._failures.pop(user_key, None)
            self._locks.pop(user_key, None)

    def tracked(self) -> int:
        with self._mutex:
            return len(self._failures) + len(self._locks)


login_limiter = LoginLimiter()


MIN_PASSWORD_LENGTH = 8


def check_new_password(new: str, again: str, *, current_hash: str | None, default_password: str) -> dict | None:
    """The first rule a new password breaks, as a message, or None (spec panel-auth "New passwords
    follow the same rules everywhere"). Shared by the panel and ``manage.py secure``."""
    from core.messages import message   # late: core.messages loads the catalogs

    if len(new) < MIN_PASSWORD_LENGTH:
        return message("password.too_short", count=MIN_PASSWORD_LENGTH)
    if hmac.compare_digest(new.encode("utf-8"), str(default_password).encode("utf-8")):
        return message("password.same_as_default")
    if current_hash and verify_password(new, current_hash):
        return message("password.same_as_current")
    if not hmac.compare_digest(new.encode("utf-8"), again.encode("utf-8")):
        return message("password.mismatch")
    return None


def create_session_token(user_id: int, session_version: int = 0) -> str:
    """A signed token naming the user and the account's session version (design D10)."""
    return _serializer.dumps([user_id, session_version], salt="session")


def verify_session_token(token: str) -> tuple[int, int] | None:
    """``(user_id, session_version)`` of a valid, unexpired token, else None. Tokens of the
    previous format (a bare user id) are not accepted: every browser logs in again once."""
    try:
        value = _serializer.loads(token, salt="session", max_age=_session_max_age)
    except (BadSignature, SignatureExpired):
        return None
    if (isinstance(value, list) and len(value) == 2
            and all(isinstance(part, int) and not isinstance(part, bool) for part in value)):
        return value[0], value[1]
    return None


async def session_user(token: str | None) -> dict | None:
    """The user a session cookie belongs to, if the token is valid and its version is current."""
    found = verify_session_token(token) if token else None
    if not found:
        return None
    user = await database.get_user_by_id(found[0])
    return user if user and user["session_version"] == found[1] else None


async def optional_user(request: Request) -> dict | None:
    """The logged-in user on a public route (where the middleware does not load it), or None."""
    user = getattr(request.state, "user", None)
    if user:
        return user
    return await session_user(request.cookies.get("session"))


async def get_current_user(request: Request) -> dict:
    """FastAPI dependency — returns user dict or raises redirect stored in request state."""
    return request.state.user
