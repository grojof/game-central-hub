# Tasks

## 1. Trusting only a local proxy (D1)

- [ ] 1.1 Write the failing API tests with `TestClient(app, client=(...))`:
  - failed logins from 127.0.0.1 with `X-Forwarded-For: 203.0.113.7` lock 203.0.113.7;
  - the same headers from another address are ignored, both for the address and for the scheme.

  Scenarios: panel-security "Login attempts behind the proxy", "A forged header from the network".
- [ ] 1.2 Add `ProxyHeadersMiddleware(trusted_hosts="127.0.0.1")` to `main.py` as the outermost
  middleware, and verify the tests of 1.1 and the existing auth and lockout tests pass.
- [ ] 1.3 Write a test that `run.py` calls `uvicorn.run` with `proxy_headers=False` even with
  `FORWARDED_ALLOW_IPS=*` (mocking `uvicorn.run`), then change `run.py`, and verify it passes.
  Scenario: "The environment cannot widen the trust".

## 2. Secure cookies (D2)

- [ ] 2.1 Write the failing API tests:
  - a login from 127.0.0.1 with `X-Forwarded-Proto: https` sets a session cookie with `Secure`,
    `HttpOnly` and `SameSite=Lax`;
  - a login over plain HTTP from the network does not set `Secure`;
  - the same for the language cookie;
  - logging out behind the proxy deletes the cookie with `Secure`.

  Scenarios: "Behind the local HTTPS proxy", "Local network", "Logging out behind the proxy".
- [ ] 2.2 Set `secure=` from the scheme in `routers/auth.py` (login and logout) and
  `routers/language.py`, and verify the tests of 2.1 and the existing language tests pass.

## 3. Security headers (D3)

- [ ] 3.1 Write the failing API tests:
  - a page, a static file and an htmx partial over plain HTTP carry the four headers and no HSTS;
  - over HTTPS through the proxy, HSTS too;
  - the unexpected-error page carries the headers;
  - a live (SSE) stream still delivers events and carries the headers.

  Scenarios: "A page over plain HTTP", "A page over HTTPS", "Error pages too", "Live updates keep
  working".
- [ ] 3.2 Implement the pure ASGI headers middleware in `main.py` and the shared function used by
  `routers/errors.py`. Verify the tests of 3.1 and the existing live, browser-free API and error
  tests pass.

## 4. Docs and changelog

- [ ] 4.1 Write `docs/remote-access.md` (D4) with frontmatter, and link it from the README map.
  Verify docs-check passes.
- [ ] 4.2 Update the docs, and verify docs-check passes:
  - `SECURITY.md`: HTTPS behind a local proxy, following the guide, is now a supported setup;
  - `docs/configuration.md`: `app.host` behind a proxy;
  - `docs/architecture.md`: the middleware order and why;
  - the hub-core skill.
- [ ] 4.3 Add the user-visible entry to `CHANGELOG.md` under Unreleased, and verify docs-check
  passes.

## 5. Verification

- [ ] 5.1 Check it with a real Caddy, downloaded to the scratch folder (never committed):
  - run it on the developer's PC in front of the panel, on a local HTTPS address with Caddy's
    internal certificate (`tls internal`, no router or domain needed);
  - check: login, `Secure` cookie, headers with HSTS, the live console streaming, the lockout
    locking the client and not 127.0.0.1, and `basic_auth` asked first;
  - delete it afterwards and record the result in the pull request.
- [ ] 5.2 Run locally the tests of the code changed in groups 1-3. Then check that CI passes on the
  pull request: the full pytest suite with `--cov`, Pester, and installer-e2e if it applies.
  `openspec validate --all --strict` and docs-check pass.

## Workflow follow-up

- After the owner's squash merge: archive the change (sync the `panel-security` delta), and tick 5.2
  in that pull request.
- Then start `limited-game-account`: design, probes on GitHub's machines for its open points, an
  independent review, and the owner's approval.
