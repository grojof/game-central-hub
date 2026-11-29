## 1. Efficient reading (`core/tail.py`)

- [x] 1.1 Write failing unit tests for `last_lines` (reads from the end in blocks, at most its byte limit counted through a wrapped file object, the "earlier lines not loaded" flag, CRLF, invalid UTF-8 shown as replacement characters, a missing file) (scenarios "Large log", "Binary garbage"); verify they fail for the right reason.
- [x] 1.2 Implement `last_lines` and the level classification moved from `routers/servers.py` (`_log_level_class`) in `core/tail.py`; verify 1.1 passes.
- [x] 1.3 Write failing unit tests for `Follower` (appended data only, nothing read when the size did not change, truncation and replacement with a new identity restart at 0, a partial last line kept until complete, lines over 8 KiB cut with a mark, a burst above 1 MiB skipped to the last 64 KiB with the bytes skipped reported) (scenarios "Log rotated", "Burst of output"); verify they fail.
- [x] 1.4 Implement `Follower`, make `core/game_runs.py` use it instead of `_Tail` (its run log tests keep passing) and delete `_Tail`; verify 1.3 and `tests/integration/test_game_runs*` pass.

## 2. Load log and downloads

- [x] 2.1 Write failing API tests for Load log with `source=game|console` and `lines` clamped to 50-2,000 (last lines of a 50 MB file within the byte limit, "appears after the first start" message when missing, 422 for another source, the console output of a generic server) (scenarios "Generic server", "No output yet", "Large log"); verify they fail.
- [x] 2.2 Rework `GET /servers/{id}/logs` on `last_lines` with a partial template instead of the f-string; verify 2.1 and the existing log tests pass.
- [x] 2.3 Write failing API tests for downloads: game log and console output (`/console/download`), `?download=1` on the run and job logs (attachment name `<slug>-<source>-<YYYYMMDD-HHMM>.log`, slug fallback `server-<id>`, bytes equal to the file, a file growing during the download sends its starting size, `no-store`), 404 with the message for a missing log, another server's job, a path outside the allowed folders resolved through a symlink, 409 for a file locked against reading (scenarios "Download the game log", "Download a job log", "Missing log", "Another server's job"); verify they fail.
- [x] 2.4 Implement the snapshot file response (D8), the path confinement helper and the download routes; switch the run and job text views to it; add the Download buttons to the console toolbar, the crash report and the job result; verify 2.3 passes.

## 3. Live state and progress (`live-updates`)

- [x] 3.1 Check the FastAPI `EventSourceResponse` and Starlette streaming and disconnect behaviour behind `BaseHTTPMiddleware` against their current documentation (Context7 IDs in AGENTS.md, or the official docs) and record the source in the PR; verify with a throwaway spike that a client close frees the generator within the keep-alive interval. (Done: Context7 is not available in this session, so the source is the installed FastAPI 0.136.1, Starlette 1.10.0 and uvicorn 0.46.0 code; spike results are recorded in design.md Risks.)
- [x] 3.2 Write failing unit tests for `LiveRegistry` (4 per session, 32 in total, a slot released on close even when the generator is cancelled) (scenario "Too many connections"); verify they fail, then implement it; verify they pass.
- [x] 3.3 Write failing API tests for `GET /servers/{id}/events` and `GET /events` (first snapshot on connect; an event only when the rendered state or job changes, the state changed in the database between reads; figures at most every 5 s for a running server; keep-alive while nothing changes; 401 without a session, 404 for an unknown server, 503 above the limit; `event: session` and end after the password is changed elsewhere) (scenarios "Nothing changes", "Figures of a running game", "No session", "Unknown server", "Session ends while connected", "Live connection without a session"); verify they fail.
- [x] 3.4 Implement `routers/live.py` (D2, D4) with the stream loop, change detection by rendered HTML, figures timer, session re-check at keep-alive, disconnect check and the registry; figures sent inside the status fragment, a state change at once and a figures-only change at most every 5 s; verify 3.3 passes.
- [x] 3.5 Add `liveUpdates()` to `static/js/panel.js` (D3: swap by target, `panel:status` for the page buttons, close on hidden tab and reopen with a fresh snapshot, probe on error with 401 to login and 503 or network errors to polling at 5 s / 2 s with the delayed-updates note and backoff retries); remove the `hx-trigger` polling from the dashboard and server page; add the texts in both catalogs; verify with the browser tests of 3.6.
- [x] 3.6 Write browser tests in Edge: a start through the API appears on the server page and the dashboard within 2 s with no request to the polling routes; a crash reaches the dashboard card; install progress from a job advanced by the test; with the stream answering 503 the page polls and shows the note, and goes live again when the stream is allowed (scenarios "Started from another browser", "A crash reaches the dashboard", "Install progress from the command line", "Connection refused", "Connection back"); verify they pass.
- [x] 3.7 Write a failing integration test that starts `run.py` against a temporary config, opens a stream, sends Ctrl+Break to its process group and expects the process to exit within 10 s (scenario "Service stops with pages open"), plus an API test that a closed client frees its slot (scenario "Browser closed"); add `timeout_graceful_shutdown=5` in `run.py`; verify they pass.

## 4. Live console (`server-console`)

- [x] 4.1 Write failing API tests for `GET /servers/{id}/console/stream` (last lines then appended lines as JSON `lines` events with levels; `missing` before the file exists; `skipped` after a burst; following a replaced file; 422 for another source; the 30-minute cap ending with `paused` and reason `limit`, shortened by a test setting; 401, 404 and 503 as the other streams) (scenarios "Going live", "Log rotated", "Burst of output", "No output yet"); verify they fail.
- [x] 4.2 Implement the console stream on `Follower` in `routers/live.py` (0.5 s reads, sources of D7, path confinement); verify 4.1 passes.
- [x] 4.3 Write a failing API test that wraps the file opener of `core/tail.py` and asserts it is never called for a server whose page and status stream are open while no console is live, while the game log grows (scenario "Nobody watching"); verify it passes with the implementation of 4.2 (no change expected) or fix what opens the file.
- [x] 4.4 Rebuild the console toolbar (source selector with only the sources the server has, Load log, Live toggle with its reduced-motion-safe dot, filters, Clear, Download) and the client in `panel.js` (append escaped text nodes, keep 2,000 lines, pause on `visibilitychange`, `pagehide` and 10 minutes without activity, with the paused line and its reason; resume on Live); add the texts in both catalogs; verify with 4.5.
- [x] 4.5 Write browser tests in Edge: Live shows lines appended by the test within 2 s; an emulated hidden tab pauses it and the stream closes; inactivity pauses it with the timer shortened through a test hook; more than 2,000 lines keep 2,000 in the page; the filters work on live lines (scenarios "Going live", "Tab hidden", "Idle page", "Burst of output"); verify they pass.

## 5. Removal of the WebSocket and the old process manager

- [x] 5.1 Replace the two WebSocket cases in `tests/api/test_auth.py` with stream cases (401 without a session); remove `routers/logs.py`, its include in `main.py`, the unused import in `routers/servers.py`, `core/process_manager.py`, `tests/integration/test_process_manager.py`, `tests/unit/test_process_state.py`, the old tree-kill case in `tests/integration/test_process_watch.py` and the cleanup reference in `tests/conftest.py`; verify `grep process_manager` finds nothing outside the archive and the affected tests pass.

## 6. Documentation and release notes

- [x] 6.1 Update `docs/architecture.md` (live updates, the console reading and its limits, downloads, shutdown timeout; remove the WebSocket), `docs/games.md` (the console, Live and its pausing, downloads) and the `hub-core` skill (streams: session, limits, shutdown, never read a whole log; use `core/tail.py`); run `docs-check`; verify it passes.
- [x] 6.2 Add the user-visible effects to `CHANGELOG.md`; check `AGENTS.md` needs no change; verify `docs-check` and `openspec validate --all --strict`.

## 7. Final checks

- [x] 7.1 Run the full suite as CI does (`pytest --cov`, browser tests included; raise `fail_under` if coverage grew), `pip-audit`, `openspec validate --all --strict` and `docs-check`; verify all pass locally and that every CI workflow on the PR passes. (Done: 868 passed with `pytest --cov`, coverage 82.76% and the ratchet raised to 82; pip-audit clean; validate and docs-check pass; CI changes, python, powershell and specs pass on the PR; installer-e2e does not apply to this PR.)
- [x] 7.2 Run the real panel locally with mock servers in Edge: watch a start, a crash and an install arrive live, follow the console, pause it by hiding the tab, download each log; stop the panel with a page open and confirm it exits quickly and leaves no processes; record the checks in the PR. (Done: 12 of 12 checks against the real panel in Edge, recorded in the PR; the service stopped in 5.3 s with a live page open; no leftover processes.)

## Workflow follow-up

- Owner tests the update on the production server (live state, console, downloads).
- Archive the change (`openspec archive panel-live`) in a follow-up PR once the server test passes.
- htmx 4.0.2 update when it is eligible (2026-12-02), as its own small change.
