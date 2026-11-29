# Design

## Context

Facts from the inventory of the current panel (main at `912d2f2`):

- Seven Jinja templates (1516 lines, `server_detail.html` alone 765 with ~370 lines of inline
  JS); every HTML fragment returned by a route is an f-string in `routers/*.py`. About 250
  user-visible strings, Spanish and English mixed; `<html lang="es">` everywhere.
- `core/messages.py` holds 59 English keys with `{name}` placeholders (job results, crash
  reasons, states, refusals); results are stored as `{"key", "params"}` JSON and rendered with
  `messages.render()` (English only). A unit test keeps English ASCII and checks that every key
  the code uses exists. `manage.py` renders the same catalog to its console.
- htmx 1.9.12 is used lightly: ~45 attributes, no `hx-on`, `hx-boost` or extensions, three
  event listeners (`htmx:afterSwap`, `htmx:beforeRequest`, `htmx:afterRequest` reading
  `evt.detail.xhr.responseText`), `htmx.process()` twice. Eleven actions use `fetch()` directly.
- Errors: some routes return 409/400 HTML that htmx 1.9 never swaps, `backups._msg` answers 200
  to keep htmx swapping, mods answer JSON `{"error"}`, `_get_instance_or_404` raises a bare
  `Exception` (unhandled 500), config save silently replaces bad numbers by the default. The auth
  middleware answers every unauthenticated request with a 302 to `/login`, which htmx follows and
  swaps into status badges.
- Auth: one `users` table (id, username, hashed_password, created_at); bcrypt; session token =
  itsdangerous-signed user id in an HTTP-only `session` cookie; no lockout; no password change in
  the UI; the default admin is created from `app.default_admin_password` (`admin`); `manage.py
  secure` (run by `deploy.ps1`) sets a real password and a new `secret_key`.
- htmx 4 (official repo, tags `v4.0.0` 2026-08-28, `v4.0.1` 2026-11-01, `v4.0.2` 2026-11-18) is a
  rewrite: `fetch` instead of XHR, explicit attribute inheritance, colon event names
  (`htmx:after:swap`), `hx-disable` renamed to `hx-ignore` and `hx-disabled-elt` to `hx-disable`,
  4xx/5xx responses swapped by default (`noSwap: [204, 304]`), `HX-Redirect`, `HX-Retarget` and
  `HX-Reswap` honoured for every status (read in `dist/htmx.js` 4.0.1, lines 590-660), request
  headers `HX-Request`, `HX-Source`, `HX-Current-URL`. The release ships `dist/htmx.min.js` and
  an `upgrade-check.py` script.

## Goals / Non-Goals

**Goals:**

- One translation mechanism for every web text, with English as the source and tests that make
  an untranslated or broken text impossible to merge.
- One server-side way to refuse an action, so the status code, the message and where it appears
  are decided in one place, for htmx and `fetch` requests alike.
- htmx 4 vendored, pinned by hash, with every existing behaviour kept.
- Login hardening that needs no new infrastructure (no external store, no e-mail).
- Real browser tests for the behaviours that only exist in the browser.

**Non-Goals:**

- Replacing the inline `fetch()` scripts with htmx or redesigning pages (change 3b).
- Server-side session storage or "log out everywhere" beyond the password change.
- Translating `manage.py` output: it keeps rendering the English catalog.

## Decisions

### D1. Catalog files: one TOML file per language under `locales/`

`locales/en.toml` (source) and `locales/es.toml`, flat dotted keys grouped in tables, read with
the standard library's `tomllib` at start and cached:

```toml
[_meta]
name = "Español"

[job.failed]
not_downloaded = "SteamCMD terminó, pero el juego no está en la carpeta de instalación. ..."

[backup.restored]          # a plural entry: a table whose keys are CLDR plural categories
one = "Restaurado {count} archivo."
other = "Restaurados {count} archivos."
```

- A key is either a text (or plural entry) or a group, never both; the only existing key that is
  also a prefix of others (`job.cancel`, next to `job.cancel.requested`) becomes
  `job.cancel.action`. A test enforces it.
- The English catalog moves out of `core/messages.py` into `locales/en.toml`; `core/messages.py`
  keeps the API (`message(key, **params)`, `dumps`, `loads`) and gains `render(msg, lang="en")`.
  English stays ASCII because `manage.py` prints it on Windows PowerShell 5.1 consoles; other
  languages are UTF-8.
- Languages are discovered from the files present; `en` is required. Adding a language is copying
  `en.toml`, translating it and setting `_meta.name` (documented in a translator's guide).
- Placeholders keep Python's `{name}` format already used by the catalog.

Alternatives: gettext `.po`/`.mo` with Babel's extraction (rejected by the owner: a compile step
and more pieces); JSON (no comments, hostile to translators); Python dict modules (translators
would edit code); Jinja's `i18n` extension (gettext-based, same objection).

### D2. One `t()` for templates, routes and scripts

- `core/i18n.py`: `t(lang, key, **params)`, `render(lang, msg)` for stored messages, plural
  selection with Babel's CLDR rules (`count` parameter), and the formatters of D3. A stored message
  with an unknown key renders the `message.unknown` text with its parameters (spec "Key removed by
  a later version").
- Jinja: a request-bound `t` global and `fmt_*` filters registered on one shared `Jinja2Templates`
  instance (today each router builds its own). The HTML fragments built in `routers/*.py` call
  `t(lang, ...)` with the request's language; their markup does not move to templates in this
  change, except where a fragment is rewritten anyway.
- Page scripts: each page includes `<script type="application/json" id="i18n">` with the `js.*`
  keys it needs, rendered by the server; `static/js/panel.js` exposes `t(key, params)` reading it.
  No translation logic runs in the browser beyond placeholder substitution; plurals needed by
  scripts are rendered server-side (the script asks for `count`-specific keys only through the
  server).
- Exceptions that carry operator text (`core/backup_manager.py`, `core/steamcmd_manager.py`)
  raise or return a `Message` instead of a string, so the route renders it in the reader's
  language.

### D3. Formatting with Babel

`babel` (pure-Python wheel) provides locale negotiation, CLDR plural rules and formatting:
`format_datetime(..., format="medium")`, `format_decimal`, `format_percent`. Sizes use binary
units (KiB → shown as `KB`, `MB`, `GB` with one decimal through `format_decimal`), matching what
the panel shows today. Timestamps stored by SQLite's `CURRENT_TIMESTAMP` are UTC and are converted
to the server's local time zone before formatting; timestamps written by the panel in ISO format
with offset keep theirs. Version: `babel==2.18.0` — 2.19.0 was published on 2026-11-24 and does not
yet meet the 14-day rule of D7; bump in a later change.

### D4. Game driver texts translated by derived keys

Driver files keep their English texts as the source (the `game-hub-driver` workflow stays one
file per game, and change 5 moves these texts into game profiles). Translations live in the
language files under derived keys: `driver.<driver_name>.description`,
`driver.<driver_name>.field.<key>.label|help|placeholder`, and
`driver.<driver_name>.field.<key>.option.<value>`. `t()` falls back to the driver's English text
for English. A test walks every registered driver and fails on a missing Spanish key (spec "Driver
texts without translation"). The few Spanish texts left in driver code (Conan's corpse option,
Enshrouded's "Custom" option and help texts, Enshrouded's "set aside" note, Conan's invalid mod id)
become English in the driver and Spanish in `es.toml`.

Alternative rejected: moving driver texts into `en.toml` — it splits a driver over two files for
the few months until profiles exist.

### D5. Language resolution and the selector

Order: the user's saved `users.language` → a `lang` cookie (set by the selector, used before
login and on the login page) → Babel's `negotiate_locale` over `Accept-Language` → `en`. A
dependency resolves it once per request into `request.state.lang`; `<html lang>` uses it.
`POST /language` (public, form field `lang`, return address `next`) validates the code against the
discovered languages (422 otherwise), saves it for a logged-in user, sets the cookie (one year,
`SameSite=Lax`, HTTP-only), and answers `303` to `next` (validated as in D9) or `HX-Refresh` for
background requests. The selector is a small form in the sidebar and on the login page.

### D6. One refusal path: `Refused` → alert

- `core/server_service.Refused(message, status)` (already used for 409s) becomes the only way a
  route refuses or fails an action. A FastAPI exception handler turns it into a response; routes
  stop building error HTML themselves. `backups._msg`'s 200-for-errors and the JSON `{"error"}`
  of mods go away. Missing servers raise `Refused(server.not_found, 404)`; config validation
  (number fields, required fields, select options) raises 422 naming the field.
- **Background requests** (header `HX-Request: true`, sent by htmx and by `panel.js` for every
  `fetch`) get the alert fragment (`templates/partials/alert.html`: message, optional "what to do",
  dismiss button) with `HX-Retarget: #alerts` and `HX-Reswap: afterbegin`, so the original target
  (status badges, a table row, the install box) is never overwritten by an error.
- **Full page requests** get `templates/error.html` with the message and a link to the dashboard.
- `#alerts` is one fixed-position region in `base.html` (`aria-live="assertive"`, `role="alert"`
  per error alert), outside every polled fragment — which is what keeps messages across refreshes
  (spec "Messages stay until dismissed"). Starting a new action clears earlier alerts
  (`htmx:before:request` listener and `panel.js`).
- `panel.js` provides `act(url, options)` for the remaining `fetch` actions: it sends
  `HX-Request`, follows `HX-Redirect`, inserts error bodies into `#alerts`, shows a "panel could not
  be reached" alert on network errors, and always re-enables the controls it disabled from the
  server's current state (`data-state` of the controls fragment). The 11 direct `fetch` calls move
  to it; server delete only navigates on success.
- Unexpected exceptions: an exception handler for `Exception` logs the traceback (logger
  `gamehub.errors`) and answers 500 with the `error.unexpected` message in the same two shapes.
  Before implementing, check Starlette's current handling of `Exception` handlers and
  `BaseHTTPMiddleware` (Context7 `/encode/starlette`): the handler runs in
  `ServerErrorMiddleware`, which re-raises after responding.

Alternative: a client-side `htmx:response:error` listener that moves error bodies into `#alerts`
— rejected because it duplicates logic per client (htmx and `fetch`) and the server-side headers
can be asserted by plain API tests.

### D7. htmx 4: vendored, pinned, verified

- `static/js/htmx.min.js` is `dist/htmx.min.js` of the newest 4.x release published at least 14
  days before it is vendored: today `v4.0.1` (SHA-256
  `a0abb04f2f45a1f89d1d4844023245537e5e6014c87b144553e0607b4cc32130`, equal to GitHub's release
  asset digest). `v4.0.2` (fixes a swap failure in Chrome 124-145 introduced by 4.0.1) becomes
  eligible on 2026-12-02; the last task re-checks and bumps if eligible.
- `static/js/vendor.json` records name, version, source URL and SHA-256; a unit test hashes the
  file against it; `THIRD_PARTY_NOTICES.md` is updated.
- Migration, file by file, with `dist/scripts/upgrade-check.py` of the same tag as the worklist
  (run with `python -I` from its own folder): `hx-disabled-elt` → `hx-disable`; event names to
  the colon form; `evt.detail.xhr.responseText` → `evt.detail.ctx.text`; check every inherited
  attribute (none expected: the inventory found attributes on the requesting elements) and that
  the settings form's SteamCMD button still sends what `dashboard.py` expects; the
  `htmx.process()` calls stay (same API).
- Config through `<meta name="htmx-config">`: defaults kept (`noSwap: [204, 304]`), so error
  fragments retargeted by D6 are swapped.
- The 14-day rule applies to every dependency this change adds (Babel 2.18.0, Playwright 1.65.2
  published 2026-11-14).

Alternative: htmx 2.0.11 (rejected by the owner: a second migration later, and error swapping
needs configuration).

### D8. Session expiry for background requests

`AuthMiddleware`: without a valid session, a background request (`HX-Request: true`) gets `401`
with `HX-Redirect: /login?next=<path of HX-Current-URL>`; htmx 4 and `panel.js` load it as a whole
page. A full page request keeps the `302` with `next` set to its own path. The login page passes
`next` through the form.

### D9. Safe return addresses

`next` is accepted only when it is a path inside the panel: starts with a single `/`, not `//` or
`/\`, no scheme or host after `urllib.parse.urlsplit`, no control characters. Anything else
becomes `/`. One function, used by login, the language selector and the expiry redirect.

### D10. Sessions carry a version

Token payload `[user_id, session_version]`; `users.session_version` (integer, default 0) is
compared on every request. Changing the password increments it and re-issues the current
browser's cookie, which ends every other session (spec "Changing the password from the panel").
`manage.py secure` increments it too. Tokens from the previous format (a bare id) are invalid, so
every browser logs in once after the update.

### D11. Mandatory password change

`users.must_change_password` (integer, default 0). It is set when the default admin is created and
whenever a login succeeds with a password equal to `app.default_admin_password`
(`hmac.compare_digest`), which covers installations still on `admin`. While it is set,
`AuthMiddleware` lets through only `/account/password`, `/logout`, `/language` and static files;
everything else redirects there (D8 shapes for background requests). `GET/POST /account/password`
renders a standalone page like the login page. Rules (spec "New passwords follow the same rules
everywhere") live in one validator used by this page, the settings form and `manage.py secure`
(which already enforces 8 characters and now also clears the flag).

### D12. Login rate limiting in memory

`auth_utils.LoginLimiter`: two sliding windows of failure timestamps, keyed by
`(client address, lower-cased username)` (5 in 15 min) and by client address (more than 20 in
15 min); a lock lasts 15 minutes from the failure that triggered it. A `threading.Lock` guards it;
the clock is injectable so tests advance time without sleeping; entries older than the window are
pruned on access and the number of tracked keys is capped (oldest evicted) so a flood cannot
exhaust memory. The client address is `request.client.host` (Uvicorn only honours forwarded
headers from 127.0.0.1 by default; the panel is not behind a proxy, decision 8). Unknown users are
checked against a fixed dummy bcrypt hash so both failures cost one bcrypt check. Locks and
refusals are logged with address and username. In memory is enough for one process; a restart
clearing the counters is accepted by the spec.

Alternative: storing failures in SQLite (survives restarts, but writes on every failure and adds a
table for a single-admin LAN panel).

### D13. Database migration `0003`

Adds to `users`: `language` (text, null), `must_change_password` (integer, not null, default 0),
`session_version` (integer, not null, default 0), through Alembic batch mode like `0002`. The
automatic `.bak` copy of `migrate()` applies (`hub.db.0002.bak`).

### D14. Testing

- Unit: catalog loading and structure (group/text clash, plural tables, `_meta`), completeness and
  placeholder parity between languages, every used key exists (templates scanned for `t('...')`,
  Python for `message("...")`/`t(..., "...")`, dynamic families enumerated), driver keys, plural
  selection and formatting in both languages, language negotiation, `next` validation, limiter
  windows with a fake clock, password rules, vendored htmx hash.
- API (TestClient): status codes and `HX-Retarget`/`HX-Redirect` headers for each refusal; 401 +
  `HX-Redirect` on expiry; forced change gate; session version; lockout; language endpoint;
  config validation 422. Existing tests that match Spanish texts switch to rendered catalog texts.
- "No text outside the catalog": a test-only pseudo language built from `en.toml` wraps every
  text in markers; each page and fragment is rendered with it and the visible text nodes and the
  `title`, `placeholder`, `aria-label`, `alt` and button `value` attributes must all be inside
  markers or be data (names, paths, numbers, game output). Inline scripts are checked to contain no
  user-facing string literal (they use `t()`).
- Browser (owner's decision): Playwright for Python driving the installed Microsoft Edge
  (`channel="msedge"`, headless) — no browser is downloaded or committed. `tests/browser/` with
  marker `browser` starts the real app in a subprocess with a temporary config and a mock driver on
  a free port. Cases: refusal alert shown and kept across a poll, controls re-enabled after a
  refused start and a failed install request, delete refused stays on the page, network error
  alert, expired session (cookie cleared) on poll and on action takes the whole page to login and
  back, forced password change, language switch. Waits use Playwright's auto-waiting and
  `expect_response` on the poll URL — no fixed sleeps. CI's `python` job runs them on
  `windows-latest` (Edge preinstalled); locally they fail with a clear message if Edge is missing.

## Security

- **Inputs:** `lang` is checked against the discovered languages; `next` per D9 (no open
  redirect); config values validated per field (D6); catalog texts are autoescaped by Jinja and by
  the fragment helpers (parameters are escaped, never the catalog markup itself; catalogs contain
  no HTML).
- **Secrets:** passwords never leave the server and are never logged; the default-password check
  uses constant-time comparison; failed-login logs carry the username and address, not the
  password. Session tokens stay signed with `secret_key`; the version makes a password change
  revoke stolen sessions.
- **Brute force:** D12 bounds online guessing to about 20 attempts per address per 15 minutes and
  5 per username per address; memory use is capped.
- **Processes:** nothing new runs as LocalSystem; browser tests run only in development and CI.
- **Supply chain:** htmx pinned by version and SHA-256 from the official release; Babel and
  Playwright pinned with hashes in the locks; Playwright is development-only and never installed on
  the server; no browser binary in the repository.
- **Cookies:** `session` stays HTTP-only and `SameSite=Lax`; not `Secure`, because the panel is
  served over plain HTTP on the local network (decision 8).

## Risks / Trade-offs

- [htmx 4 is three months old] → pinned and hash-checked; browser tests cover every htmx feature
  the panel uses; `v4.0.2` re-checked before archiving.
- [Pseudo-language test misses text built in JavaScript at runtime] → scripts may only produce
  text through `t()`, checked statically; browser tests run in Spanish for the main flows.
- [Every browser must log in once after the update (D10)] → stated in the CHANGELOG.
- [Edge missing or updated on the runner] → Playwright drives whatever Edge is installed; a
  failing launch fails the job loudly instead of skipping.
- [In-memory limiter resets on restart] → accepted (spec); an attacker restarting the service
  already controls the machine.
- [Translators editing TOML by hand] → the completeness test pinpoints the key; the guide shows a
  plural entry and placeholders.

## Migration Plan

1. Deploy as usual (`deploy.bat` → install or update). The installer adds `babel` from the lock.
2. On start the database upgrades to `0003` (copy kept as `hub.db.0002.bak`); users keep their
   passwords.
3. Every browser logs in again (new token format). If the admin still uses the default password,
   the panel asks for a new one; installations secured with `deploy.bat` (`manage.py secure`) are
   not asked.
4. The panel opens in Spanish for a Spanish browser; the selector switches it.

Rollback: install the previous commit with `deploy.bat`; that panel refuses the newer database
(`panel-database` "Newer databases are not touched"), so stop the service and restore
`C:\gamehub\data\hub.db.0002.bak` over `hub.db` first. No PowerShell script changes except one
ASCII line in `setup/deploy.ps1` that tells the operator the first login asks for a new password.
Windows Server Core is unaffected: no browser is needed on the server.

## Open Questions

- Whether `v4.0.2` is vendored depends on the date the vendoring task runs (D7); it does not change
  the approach.
