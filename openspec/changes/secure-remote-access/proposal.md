# Proposal

## Why

The owner wants to reach the panel from outside the local network and asked whether it is safe to
open. Today it is not, and `SECURITY.md` says so: the panel is designed for the local network or a
VPN only.

The usual way to open it is a reverse proxy on the same machine that adds HTTPS: Caddy, with a free
certificate and the DuckDNS name the owner asked about. Caddy then encrypts the password and the
session on the internet, but the panel does not yet do its part:
- **Cookies.** The session cookie is not marked HTTPS-only (`routers/auth.py`), so a browser could
  send it over plain HTTP.
- **Headers.** There are no security headers: nothing stops another site from framing the panel
  (clickjacking), and nothing tells the browser to use HTTPS only (HSTS).
- **Trusting the proxy.**
  - Uvicorn 0.46.0 (installed) takes the client address and the scheme from `X-Forwarded-For` and
    `X-Forwarded-Proto` when they come from `127.0.0.1`, which is what the login lockout needs
    behind a proxy.
  - However, the machine's `FORWARDED_ALLOW_IPS` variable can widen that trust, the panel does not
    pin it, and `TestClient` never exercises it.
- **Nothing documents** how to put the panel behind a proxy, or the safer alternatives.

The owner decided (2026-12-18):
- **No two-factor authentication:** the server holds nothing sensitive.
- **Running games under a limited account is its own change,** `limited-game-account`. An
  independent review of a joint plan showed that part needs more work than this one.

## What Changes

- **Secure cookies.** The session and language cookies get `Secure` when the request came over HTTPS
  through the proxy on the same machine. Over plain HTTP on the local network they work as today.
- **Security headers on every answer, error pages included:**
  - `X-Content-Type-Options: nosniff`;
  - `Referrer-Policy: same-origin`;
  - `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors 'none'`;
  - over HTTPS only, `Strict-Transport-Security: max-age=31536000`.
- **Trusting the local proxy, and only it.** The panel takes the forwarded address and scheme only
  from `127.0.0.1`, whatever the environment says. The login lockout then locks the real client
  behind the proxy, and a forged header from the network is ignored.
- **A new guide, `docs/remote-access.md`:**
  - why opening port 9090 directly is not supported;
  - the recommended option, a VPN (Tailscale), with no port opened;
  - Cloudflare Tunnel;
  - Caddy as a Windows service, with:
    - a three-line `Caddyfile` with a second password (`basic_auth`) before the panel's login,
      forwarding to `127.0.0.1:9090`;
    - the DuckDNS name, and ports 443 and 80 on the router;
    - `app.host: 127.0.0.1`, so 9090 is unreachable from the network;
  - the CGNAT caveat;
  - what this protects and what it does not: the panel still runs as LocalSystem, see
    `limited-game-account`.
- **Docs:** `SECURITY.md` (HTTPS behind a local proxy, following the guide, becomes a supported
  setup), `docs/configuration.md`, `docs/architecture.md`, the README map and `CHANGELOG.md`.

Out of scope:
- **Running games under a limited account** (`limited-game-account`).
- **The panel's own service account.**
- **Two-factor authentication.**
- **Installing Caddy from the installer.** It is a third-party binary; the project never ships them.
- **CSRF tokens:** `SameSite=Lax` already keeps the session cookie off cross-site posts.

## Capabilities

### New Capabilities
(none)

### Modified Capabilities
- `panel-security`: added requirements for cookies over HTTPS, trusting only a local proxy, and
  security headers on every answer.

## Impact

- **`main.py`:**
  - Uvicorn's `ProxyHeadersMiddleware` inside the app, as the outermost middleware, trusting
    `127.0.0.1`;
  - a pure ASGI headers middleware.
- **`routers/errors.py`:** the headers on the unexpected-error page, which Starlette answers
  outside the user middleware.
- **`run.py`:** the server's own proxy handling is turned off, so the environment cannot widen the
  trust.
- **`routers/auth.py`, `routers/language.py`:** the `Secure` flag, also when the session cookie is
  deleted at logout.
- **Tests:** API tests with `TestClient` from `127.0.0.1` and from another address, and a test of
  `run.py`.
- **No migration, no new dependency, no binary, no installer change.** On the local network nothing
  changes for the operator except the new headers.
