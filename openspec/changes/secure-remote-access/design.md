# Design

## Context

See proposal.md for the motivation. Facts it relies on:

- **Uvicorn 0.46.0.** It applies `uvicorn.middleware.proxy_headers.ProxyHeadersMiddleware` in the
  server when `proxy_headers=True` (the default), trusting `FORWARDED_ALLOW_IPS` or `127.0.0.1`.
  Because that happens in the server, `TestClient` never sees it.
- **`main.py`** adds `AuthMiddleware` (a `BaseHTTPMiddleware`). The live pages stream Server-Sent
  Events.
- **`routers/errors.py`** registers a handler for `Exception`. Starlette answers it from its outer
  `ServerErrorMiddleware`, outside the user middleware, so a user middleware never sees a 500.
- **The login lockout** keys on `request.client.host` (`routers/auth.py`).
- **`setup/update-panel.ps1`** checks that the updated panel answers on `127.0.0.1:<port>`, which
  still works with `app.host: 127.0.0.1`.

## Goals / Non-Goals

**Goals:**
- Behind a proxy on the same machine, the panel sets secure cookies, sees the real client, and
  sends the headers a site on the internet should send.
- Nothing changes for the operator on the local network.

**Non-Goals:**
- Running games under a limited account, the panel's own account, and two-factor authentication
  (proposal, out of scope).

## Decisions

### D1. The proxy headers inside the app, trusting 127.0.0.1 only

- `main.py` adds `ProxyHeadersMiddleware(app, trusted_hosts="127.0.0.1")` last, so it is the
  outermost user middleware and runs before `AuthMiddleware` and the headers middleware.
- `run.py` passes `proxy_headers=False` to `uvicorn.run`, so the server does not apply it a second
  time, and `FORWARDED_ALLOW_IPS` no longer matters.
- Tests drive it with `TestClient(app, client=("127.0.0.1", 50000))` and with another address.
- The guide's `Caddyfile` forwards to `127.0.0.1:9090` explicitly, so the proxy connects over IPv4
  and its address is the trusted one. `::1` is not trusted: one address, one rule.
- **Alternative: keep Uvicorn's server-level setting and pin `forwarded_allow_ips="127.0.0.1"` in
  `run.py`.** Rejected: it would work, but no test could cover it through the app.

### D2. Secure cookies by scheme

`secure=request.url.scheme == "https"`. After D1, the scheme is HTTPS only when the local proxy says
so. It applies to the session and language cookies, and to the session cookie deleted at logout, so
the browser matches the same cookie.

### D3. Security headers on every answer

- **The headers middleware** is a pure ASGI middleware, not `BaseHTTPMiddleware`, so it never
  buffers the SSE streams. It wraps `send` and adds:
  - on every answer: `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`,
    `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors 'none'`;
  - when the scheme is HTTPS: `Strict-Transport-Security: max-age=31536000`, with no
    `includeSubDomains`, since DuckDNS names are shared.

  It does not overwrite a header an answer already has.
- **The unexpected-error page** (`routers/errors.py`) adds the same headers through a shared
  function, since it is answered outside the user middleware.
- **`frame-ancestors 'none'` only, not a full Content-Security-Policy.** A full policy would have to
  cover htmx and the inline attributes of the templates, which is work for no gain on a panel with
  no user-generated content.
- **Alternative: only document Caddy's `header` directive.** Rejected: the panel would be correct
  only if the guide was followed, and the headers cost nothing on the local network.

### D4. The guide

The guide is `docs/remote-access.md`, a how-to with frontmatter, linked from the README map.
1. **Do not open 9090 to the internet.**
2. **Tailscale** (recommended): install it on the server and on the devices, then open
   `http://<server>:9090`. No port is opened.
3. **Cloudflare Tunnel with Access** (alternative).
4. **Caddy:**
   - download it from its official site;
   - install it as a service with its own `caddy` service command, or with the panel's WinSW
     approach;
   - the `Caddyfile`, with `basic_auth` and `reverse_proxy 127.0.0.1:9090`;
   - `app.host: 127.0.0.1`;
   - the router (443 and 80), the DuckDNS name, and how to check it works.
5. **CGNAT.**
6. **What is protected and what is not.** The panel and the games still run as LocalSystem, so the
   two passwords are the barrier.

## Risks / Trade-offs

- [The guide becomes the barrier: an operator could open 9090 directly] → `SECURITY.md` and the
  guide say it is unsupported. The panel cannot tell, but `app.host: 127.0.0.1` makes it explicit.
- [HSTS fixes HTTPS for a year in the browsers that saw it] → It is sent only over HTTPS, and
  without `includeSubDomains`. Going back to HTTP for that name means the operator clears it in the
  browser; the guide says so.
- [A process on the same machine can forge forwarded headers] → Anything running there already has
  more rights than the panel's users.

## Security

- **Inputs.** Forwarded headers are read only from `127.0.0.1`. Everything else is unchanged.
- **Cookies.** `Secure` behind HTTPS, as well as `HttpOnly` and `SameSite=Lax` as before.
- **Headers.** No framing, no MIME sniffing, no referrer to other sites, and HSTS over HTTPS.

## Migration Plan

Nothing to migrate. After the update, every answer carries the headers. Cookies change only for
requests coming through an HTTPS proxy. Rolling back removes the headers and the `Secure` flag.

## Windows Server Core and PowerShell 5.1

No PowerShell or installer changes. Caddy runs on Server Core; the guide installs it from the
command line.
