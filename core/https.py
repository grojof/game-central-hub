"""The panel's own HTTPS requests (spec panel-security "Outgoing HTTPS trusts what Windows trusts";
change update-safety D3).

Certificates are verified by Windows through ``truststore``: the chain goes to the same check a
Windows browser does, which fetches a root the store does not hold yet. Python's own
``ssl.create_default_context()`` only reads the roots already in the store, and a fresh Windows
Server holds few, so Detect and the update check failed there with "unable to get local issuer
certificate". Verification is never turned off and no certificate bundle is shipped.

Every HTTPS request of the panel goes through ``urlopen`` here (tests check that no other module
opens one): Detect (core.connection), the update check and download (core.updates) and the
SteamCMD download (core.steamcmd_manager).
"""

from __future__ import annotations

import ssl
import urllib.request

import truststore


def context() -> ssl.SSLContext:
    """A client context that verifies the server's certificate and name the way Windows does."""
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def urlopen(url: str, headers: dict | None = None, timeout: float = 10.0):
    """Open ``url`` over HTTPS with Windows' certificate verification; the caller reads and closes."""
    request = urllib.request.Request(url, headers=headers or {})
    return urllib.request.urlopen(request, timeout=timeout, context=context())  # noqa: S310 (callers pass fixed https URLs)
