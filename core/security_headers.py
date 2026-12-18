"""Security headers on every answer, and the panel behind a proxy on the same machine (spec
panel-security, change secure-remote-access D1-D3).

``ProxyHeadersMiddleware`` (Uvicorn's, added in main.py as the outermost middleware) turns
``X-Forwarded-For`` and ``X-Forwarded-Proto`` into the request's client and scheme, but only for
requests from 127.0.0.1: a proxy such as Caddy on the same machine. ``SecurityHeadersMiddleware``
adds the headers below; the unexpected-error page, which Starlette answers outside the user
middleware, adds them through ``add_to``.
"""

from __future__ import annotations

from collections.abc import MutableMapping

TRUSTED_PROXY = "127.0.0.1"
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",                               # no framing: clickjacking
    "Content-Security-Policy": "frame-ancestors 'none'",     # the same, for current browsers
}
HSTS = ("Strict-Transport-Security", "max-age=31536000")     # over HTTPS only; no includeSubDomains


def for_scheme(scheme: str) -> dict[str, str]:
    """The headers an answer gets for a request made over ``scheme``."""
    headers = dict(HEADERS)
    if scheme == "https":
        headers[HSTS[0]] = HSTS[1]
    return headers


def add_to(headers: MutableMapping[str, str], scheme: str) -> None:
    """Add the headers that an answer does not already have."""
    for name, value in for_scheme(scheme).items():
        if name not in headers:
            headers[name] = value


def is_https(request) -> bool:
    """The request came over HTTPS (behind the local proxy, after ProxyHeadersMiddleware)."""
    return request.url.scheme == "https"


class SecurityHeadersMiddleware:
    """Pure ASGI, so streamed answers (the live pages' Server-Sent Events) are never buffered."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        extra = [(name.lower().encode("latin-1"), value.encode("latin-1"))
                 for name, value in for_scheme(scope.get("scheme", "http")).items()]

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                present = {name.lower() for name, _ in message.get("headers", [])}
                message = {**message, "headers": [*message.get("headers", []),
                                                  *(item for item in extra if item[0] not in present)]}
            await send(message)

        await self.app(scope, receive, send_with_headers)
