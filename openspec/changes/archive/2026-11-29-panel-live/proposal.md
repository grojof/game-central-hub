# Proposal

## Why

The panel still learns what happens by asking every few seconds: each open page polls the
server's state every 5 s and an install's progress every 2 s. A change therefore shows up late,
and the requests keep coming even when nothing changes. The console is not live. **Load log**
reads the game's whole log file to show its last lines, which gets slower as the file grows. A
generic server has no game log, so it shows nothing even though its output is captured. The run
and job logs open as text in the browser and cannot be saved as files. A WebSocket for a live log
exists, but no page uses it. It is tied to the old process manager, which no longer runs the games
(`analysis/2026-11-28-redesign.md` §2.2 "no live console", §4.4 "one SSE stream per server
page").

The owner asked for this last part of change 3, in their words: "el log quiero que se pueda ver en
vivo pero de forma condicional ya que no quiero que esté consumiendo lectura sin necesidad, quiero
que sea eficiente y tener la opción de descargar el log".

## What Changes

- **State and progress arrive by themselves.** The dashboard and the server page each open one
  Server-Sent Events stream. It pushes the server's state with its next step, the CPU and memory
  figures and the install progress as soon as they change, instead of every page asking every few
  seconds. Changes made from outside the page (another browser, `manage.py`, a crash) show up the
  same way.
  - If a stream cannot open or drops, the page falls back to the current polling. It says so
    quietly and goes back to live when the stream returns.
  - Streams need a valid session. They end when the session expires, when the service stops and
    when the browser leaves.
  - The number of open streams is bounded, so a forgotten tab cannot hold the service.
- **The console is live only when asked.** A **Live** button follows the server's output:
  - It starts from the last lines and then adds new lines as they are written.
  - It pauses by itself when the tab is hidden, after a while without activity on the page and
    when leaving the page, and says it is paused. **Live** resumes it.
  - While nobody watches, the panel reads nothing.
  - Reading is efficient: the last lines are read from the end of the file without reading all of
    it, then only the new bytes. Each step reads a bounded amount, and the page keeps a bounded
    number of lines. A file that is replaced or emptied is followed. Very long lines are cut with a
    mark.
- **Two sources for the console:** the game's own log file (when the driver declares one) and the
  game's console output that the panel already captures, so a generic server has a console too.
  **Load log** keeps working for a quick look and uses the same efficient reading.
- **Downloads.** The game log, the console output, the last run log and each job log can be
  downloaded as files, named after the server, the source and the date. They are sent from disk as
  they are, without loading them in memory, and only from the folders where the panel keeps them.
  The run and job log links keep opening as text in the browser, and are now also sent without
  being read whole.
- **BREAKING (internal):** the unused `/ws/logs/{id}` WebSocket is removed, and with it
  `core/process_manager.py`: since change 2, games are launched and watched by `core/game_runs.py`,
  and nothing else uses that module. No page or tool uses them; the live console replaces the
  WebSocket.
- Out of scope:
  - sending commands to the game (RCON, console input), which stays out until a game needs it;
  - game profiles (change 5);
  - the htmx 4.0.2 update (eligible on 2026-12-02, separate);
  - live updates on the settings and system pages: the system page keeps its 3 s refresh, which
    only runs while it is open.

## Capabilities

### New Capabilities

- `live-updates`: how the dashboard and the server page receive state, figures and install
  progress as they change. Covers the stream, the fallback to polling, and the session, shutdown
  and limit rules.
- `server-console`: following a server's output on request: when reading starts and stops, how it
  reads, the two sources, and downloading the game, console, run and job logs.

### Modified Capabilities

- `panel-auth`: "Access requires a session". The exception for "the log WebSocket checks the
  session itself" becomes "live streams check the session themselves, and end when it expires".

## Impact

- **Code:**
  - new `routers/live.py`, with the event streams for the dashboard, the server page and the
    console, and the downloads;
  - `core/tail.py`, the efficient file reading, extracted from `core/game_runs._Tail` and extended
    to read from the end;
  - `static/js/panel.js`, with the stream helper, the fallback, pausing and the line limit;
  - `templates/dashboard.html`, `templates/server_detail.html` and the console partials;
  - `routers/servers.py`, where **Load log** gets the same reading and the run and job logs are
    sent from disk;
  - `run.py`, which adds a graceful-shutdown timeout so a stopping service does not wait for open
    streams;
  - removal of `routers/logs.py`, `core/process_manager.py` and their tests.
- **APIs:**
  - new `GET /events`, `GET /servers/{id}/events`, `GET /servers/{id}/console/stream` and
    `GET /servers/{id}/console/download`;
  - `?download=1` on `/servers/{id}/runs/latest` and `/servers/{id}/jobs/{job}/log`;
  - removed `/ws/logs/{id}`.
- **Dependencies:** none new. FastAPI 0.136 includes `EventSourceResponse`. The browser's own
  `EventSource` is used, so no htmx extension is added.
- **Docs:**
  - `docs/architecture.md` (live updates, console reading);
  - `docs/games.md` (the console and downloads);
  - the `hub-core` skill (streams: session, shutdown, limits; never read a whole log);
  - CHANGELOG.
