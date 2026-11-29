# Design

## Context

See proposal.md for the motivation. The current state that shapes the approach:

- **State.** The state of a server lives in SQLite (`server_runtime`, `jobs`). It changes from
  three places: the routes, the game watcher threads (`core/game_runs.py`) and `manage.py`, which
  is another process. An in-process notification alone would therefore miss changes.
- **Polling.** Pages poll `/servers/{id}/controls` and `/api/stats/{id}` every 5 s, and the
  install progress box polls `/servers/{id}/install/status` every 2 s while a job runs. The
  fragments are partial templates (`server_controls.html`, `server_live.html`,
  `install_progress.html`).
- **Output files.** A run already writes two files: the captured console
  (`<data>/runs/<id>/<run>.console.log`) and the run log. `game_runs._Tail` already follows a file
  by offset, and handles truncation and re-creation.
- **Load log.** `GET /servers/{id}/logs` reads the whole game log (`read_text`) and keeps the last
  N lines, and builds its HTML in an f-string.
- **Run and job logs.** `/runs/latest` and `/jobs/{job}/log` read the whole file into a
  `PlainTextResponse`.
- **Libraries.** FastAPI 0.136.1 ships `fastapi.sse.EventSourceResponse` and `ServerSentEvent`.
  The vendored htmx 4.0.1 has no SSE support; that is a separate extension.
- **Middleware.** `AuthMiddleware` is a `BaseHTTPMiddleware`.
- **Shutdown.** The service is WinSW running `run.py`. WinSW stops it with Ctrl+C and kills it
  after 15 s. Uvicorn waits for open connections before it runs the lifespan shutdown, with no
  timeout configured.
- **Browsers** allow 6 HTTP/1.1 connections per host. Each open stream takes one.

## Goals / Non-Goals

**Goals:**
- One live connection per page for state, figures and progress. One more for the console, only
  while it is live.
- Zero file reads for the console while nobody watches it. Bounded reads and bounded memory while
  someone does.
- No new dependency and no new vendored file.
- The service stops promptly with pages open.

**Non-Goals:**
- Push from the routes or the watcher threads into the streams. A 1 s check of the stored state is
  enough at this scale. A notifier can be added later without changing the specs.
- Live settings or system pages.
- Sending input to the game.

## Decisions

### D1. Server-Sent Events, with FastAPI's SSE helpers and the browser's `EventSource`

The streams are `GET` endpoints answering `text/event-stream`:
- `GET /events`: every card on the dashboard;
- `GET /servers/{id}/events`: the server page;
- `GET /servers/{id}/console/stream?source=game|console`: the live console.

Events carry the same server-rendered partials the polling routes return, so there is one renderer
per fragment.

The endpoints return a `StreamingResponse` (`text/event-stream`, `Cache-Control: no-cache`,
`X-Accel-Buffering: no`). They format events with `fastapi.sse.format_sse_event` and
`KEEPALIVE_COMMENT`, and send the keep-alive from their own loop.

FastAPI's `yield` endpoints with `response_class=EventSourceResponse` are not used. With them the
generator starts after the headers are sent, so a 401, 404 or 503 could no longer be answered;
here the checks run before the response is returned. This was checked against the installed
FastAPI 0.136.1 source.

*Alternatives considered:*
- **WebSocket**, extending the existing `/ws/logs`. Rejected: the data only flows one way,
  `EventSource` reconnects by itself, and a WebSocket needs its own session handling outside the
  middleware.
- **The htmx SSE extension.** Rejected: one more vendored file to pin and verify, and its htmx 4
  API is new. The page needs a few lines of `EventSource` code in `panel.js`.
- **Keep polling and shorten the intervals.** Rejected: more requests for the same result, and
  still no live console.
- **Long polling.** Rejected: more complex than SSE, for no benefit.

### D2. What the page streams send, and when

Each stream loop wakes every 1 s.
- **State and progress.** It reads the stored rows (`server_service.runtime_row`, the active or
  last job) and renders the partials. It sends an event only when the rendered HTML differs from
  the last one sent on that stream. Events:
  - `status` on the server page: `server_controls.html` (state, next step and figures);
  - `card-<id>` on the dashboard: `server_live.html`;
  - `job`: `install_progress.html`.
- **Figures.** They travel inside the same fragment. A change of state or reason is sent at once; a
  change only in the figures is sent at most every 5 s (`_Throttle`). This avoids a second template
  and a second event, and meets "Only changes are sent" the same way.
- **Keep-alive.** A comment every 15 s (`KEEPALIVE_COMMENT`). That is also when the session is
  checked again.
- **Change detection by comparing rendered HTML** is simple and exact. A page receives the first
  snapshot as soon as it connects, so a reconnect never shows stale data.

*Alternative:* hashing the rows instead of the HTML. Rejected: rendering is cheap at this scale,
and comparing the output also catches changes in language or texts.

### D3. Client: `liveUpdates()` in `static/js/panel.js`, with the fallback built in

- The markup no longer polls by itself. `liveUpdates({url, targets, fallback})` opens an
  `EventSource` and swaps each event's HTML into its target by id (then `htmx.process`). It emits
  `panel:status` so the page script can enable or disable its buttons as it does today.
- **Hidden tab.** The stream closes when the tab is hidden (`visibilitychange`). When the tab is
  visible again it reopens and gets a fresh snapshot. This frees connections, which matters
  because of the browser's 6-per-host limit, and frees server work.
- **On `error`.** The stream closes and the page asks the fallback URLs once with `act()`, through
  the existing polling routes:
  - 401 follows `HX-Redirect` to the login page, as today;
  - 503, or a network error, switches to polling at the old intervals (5 s state, 2 s active job),
    shows the "delayed updates" note, and tries the stream again with backoff (5, 10, 20, 40, 60 s
    and then every 60 s).
- **Fallback routes.** `/servers/{id}/controls`, `/api/stats/{id}` and `/install/status` stay as
  they are. They are both the fallback and what the action buttons return.

### D4. Limits, session and disconnect

- **Registry.** An in-memory `LiveRegistry` counts the open streams: at most 4 per session (the
  key is the session token's user and version) and 32 in total. Above that the answer is 503 and
  nothing is sent.
- **Session.** It is checked at open: 401 if invalid, 404 if the server does not exist. The
  endpoint is under `AuthMiddleware`, so the usual 401 path applies; streams send `HX-Request`-like
  handling through the client probe in D3. At every keep-alive the session is checked again with
  `auth_utils.session_user`. If it is no longer valid (expired, or `session_version` bumped by a
  password change), the stream sends `event: session` and ends. The page then calls the probe,
  which redirects to the login page.
- **Disconnect.** Each loop iteration checks `await request.is_disconnected()`. Writes to a dead
  connection fail at the next keep-alive at the latest. Either way the generator's `finally`
  releases the registry slot.
- **Console time cap.** A console stream also ends after 30 minutes (`event: paused`, reason
  `limit`) whatever the page does. This guards against a client that never pauses.

### D5. Shutdown

`run.py` passes `timeout_graceful_shutdown=5` to `uvicorn.run`. On Ctrl+C (WinSW) uvicorn stops
accepting connections, waits up to 5 s, then cancels the open stream tasks. Their `finally` blocks
close files and release slots, and the lifespan shutdown runs. That is well inside WinSW's 15 s, so
the service stops cleanly instead of being killed.

*Alternative:* an `app.state.stopping` event checked by the streams. Rejected: uvicorn waits for
connections before the lifespan shutdown, so nothing would ever set it in time.

### D6. Efficient reading: `core/tail.py`

`core/tail.py` holds the reading code; `game_runs._Tail` moves here.

- **`last_lines(path, n, max_bytes=256 KiB)`** reads blocks of 64 KiB backwards from the end until
  it has `n` complete lines or has read `max_bytes`. It returns the lines and whether it stopped at
  the byte limit (shown as "earlier lines not loaded").
- **`Follower(path, start="end"|"start")`**
  - It keeps the offset and the file's identity (`st_ino`, falling back to the creation time on
    Windows when `st_ino` is 0) and the last size.
  - **`read_new(max_bytes=64 KiB)`** does one `stat`. If the size has not changed it reads nothing.
    If the file shrank or was replaced, it restarts at 0. Otherwise it reads at most `max_bytes`
    from the offset.
  - It returns the complete lines read and keeps a partial last line, up to 8 KiB; beyond that the
    line is cut with a `[…]` mark.
  - If more than 1 MiB is pending, it skips to the last 64 KiB and reports the bytes skipped.
- **Decoding.** Lines are decoded as UTF-8 with `errors="replace"` and classified (error, warning,
  info) by the existing `_log_level_class` rules, moved into `core/tail.py`.
- **The console stream.** It calls `read_new()` every 0.5 s and sends `lines` events as JSON
  (`[[level, text], …]`, plus `skipped` when bytes were skipped). The page appends them as escaped
  text and keeps at most 2,000 lines, dropping the oldest.
- **Load log** (`GET /servers/{id}/logs?source=&lines=`) uses `last_lines`, and is rendered from a
  partial template.

*Alternatives considered:*
- **Watching the file with OS notifications** (`ReadDirectoryChangesW` or a library such as
  `watchfiles`). Rejected: a new dependency, a thread per watcher, and unreliable on some
  filesystems. One `stat` per 0.5 s per open console is negligible.
- **Reading through the game watcher's existing tail.** Rejected: it follows only while the panel
  started the run, and it feeds the run log, not the page.

### D7. Console sources and the page

- **The two sources.** `game` is the driver's `get_log_path(install_path)`. `console` is the
  `console_log` of the server's runtime row (the last run).
- **The source selector.** It lists only the sources the server can have: `console` for every
  server, plus `game` when the driver declares a log.
- **No file yet.** A missing file answers `event: missing` on the stream, or the "appears after the
  first start" message in Load log.
- **The console toolbar.** Source selector, **Load log**, **Live** (a toggle with a pulsing dot that
  respects reduced motion), filters, **Clear**, **Download**.
- **Pausing.** The page closes the console stream:
  - on `visibilitychange` to hidden;
  - on `pagehide`;
  - after 10 minutes without `pointerdown`, `keydown`, `wheel` or `touchstart` on the page.

  It then shows a "Paused — press Live to continue" line with the reason.

### D8. Downloads

- **The response.** `GET /servers/{id}/console/download?source=game|console`, and `?download=1` on
  `/runs/latest` and `/jobs/{job}/log`, answer with a snapshot response:
  - it takes the file size at the start;
  - it streams exactly that many bytes in 64 KiB chunks;
  - its headers are `Content-Disposition: attachment; filename="<slug>-<source>-<YYYYMMDD-HHMM>.log"`
    and `text/plain; charset=utf-8`.

  The slug is the server name as ASCII letters, digits and hyphens, or `server-<id>`. The text
  views of the run and job logs use the same snapshot response without the attachment header.
- *Why not `FileResponse`:* a log still being written grows after its `Content-Length` was sent,
  and Starlette fails a response longer than its declared length.
- **A locked file.** If the game holds the file with a sharing mode that refuses reading, the
  answer is a 409 refusal: "the game has the log locked, try again or stop the server".

### D9. Removing the WebSocket and `core/process_manager.py`

- **Removed:** `routers/logs.py`, the router include in `main.py`, the unused import in
  `routers/servers.py`, `core/process_manager.py`, and the tests of the module itself
  (`tests/integration/test_process_manager.py`, `tests/unit/test_process_state.py`, the old
  tree-kill case in `test_process_watch.py`).
- **Cleanup.** The cleanup in `tests/conftest.py` stops referring to it.
- **Auth tests.** The two WebSocket cases in `tests/api/test_auth.py` become stream cases (401
  without a session).

### D10. Testing

- **Unit** (`core/tail.py`), on files written by the test:
  - `last_lines` reads at most its byte limit, checked by counting the bytes read through a
    wrapped file object;
  - following appended data, a truncation, a replaced file (new identity), and a burst above the
    skip threshold;
  - long lines, invalid UTF-8, CRLF, and a missing file.
- **API** (`TestClient` streaming with a finite read):
  - the first snapshot, and change-only events (state changed in the database between reads);
  - 401 without a session, 404 for an unknown server, 503 above the per-session limit with the
    slot released after close;
  - the session revoked mid-stream;
  - console `missing` and `lines` events;
  - downloads: name, bytes equal to the file, 404 messages, another server's job, a path outside
    the allowed folders.
- **No reads without a viewer.** A test wraps the opener in `core/tail.py` and asserts it is never
  called for a server page whose console is not live.
- **Browser (Edge):**
  - a state change made through the API appears within 2 s without polling (no request to the
    fallback routes during the check);
  - the fallback with the stream endpoint forced to 503;
  - Live shows appended lines, pauses on a hidden tab (emulated `visibilitychange`) and on
    inactivity (the timer is shortened through a test hook), and the line cap holds.
- **Integration.** `run.py` with an open stream exits within 10 s after Ctrl+Break, sent to its
  process group.
- **Pseudo-language.** The pseudo-language test covers every new text.

## Risks / Trade-offs

- **[Checked]** `BaseHTTPMiddleware` and long-lived streams. A spike with uvicorn 0.46 and
  Starlette 1.10 (task 3.1) showed:
  - a stream behind the middleware stays open;
  - when the client closes, the generator is cancelled within 0.02 s, so its `finally` runs;
  - on Ctrl+Break with a stream open, uvicorn hangs without `timeout_graceful_shutdown`, and exits
    in 5.2 s with it, still running the lifespan shutdown.

  The API test of "Browser closed" keeps the disconnect case covered.
- **[Risk]** The 1 s checks with many open pages. → At most 32 streams. Each check is one indexed
  SQLite read plus a template render, which is negligible for a single-box panel.
- **[Risk]** The browser's per-host connection limit with several tabs. → Hidden tabs close their
  streams, there is at most one console stream per tab, and the per-session cap is 4.
- **[Risk]** A reverse proxy in front of the panel that buffers responses. → Streams send
  `Cache-Control: no-cache` and `X-Accel-Buffering: no`. If a proxy still buffers, the stream times
  out and the page falls back to polling and keeps working.
- **[Trade-off]** Up to 1 s of latency for changes, from the server-side check. That is well within
  the 2 s the spec allows.
- **[Trade-off]** The console shows only the last run's console output, not earlier runs. Earlier
  runs stay in their run logs, as today.

## Migration Plan

- **No database or configuration change.** An update with `setup-server.ps1` or `deploy.bat`
  replaces the files and restarts the service.
- **Server Core and PowerShell 5.1:** no new script, module or Windows feature. The WinSW service
  definition is unchanged; the 5 s graceful timeout sits inside its default 15 s stop timeout.
- **Rollback.** Installing the previous version restores polling. Nothing persisted by this change
  needs undoing.

## Security

- **Inputs.**
  - `source` is checked against `game` and `console`; anything else is a 422.
  - Server and job ids are integers, and a job must belong to the server (404 otherwise).
  - `lines` is clamped to 50–2,000.
- **Paths.** The service runs as LocalSystem, so every file sent or followed is resolved and must
  lie inside its allowed root, or it is refused with a 404 that never names the path:
  - the game log, inside the server's install folder;
  - the console and run logs, inside `<data>/runs/<id>`;
  - job logs, inside `<data>/jobs`.

  Symlinks are resolved before the check.
- **Output.** Log lines are sent as JSON text and inserted as text nodes, never as HTML. Partials
  are rendered by Jinja with autoescape.
- **Secrets.** Logs can contain what games print, such as start arguments. They were already
  readable by the logged-in operator; downloads add no wider access. Nothing is cached:
  `Cache-Control: no-store` on downloads and streams.
- **Exhaustion.** The connection caps (D4), bounded reads and the line caps (D6) and the console
  time cap keep one browser from tying up the service or its memory.

## Open Questions

- The exact caps (4 per session, 32 in total, 2,000 lines, 30 minutes) can be tuned during
  implementation without changing the specs.
