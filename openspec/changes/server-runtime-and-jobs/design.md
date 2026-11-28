# Design

## Context

See proposal.md for the motivation. Current code, as mapped before this change:

- `database.py`: three tables created with `CREATE TABLE IF NOT EXISTS`, no schema version, a new
  `aiosqlite` connection per call, foreign keys never enabled. `auto_restart` is unused.
- Install: `POST /servers/{id}/install` fires `_run_install` in an executor without keeping the
  future; SteamCMD runs with `+force_install_dir … +login anonymous +app_update <id> validate +quit`
  from its own folder; success is `rc == 0`; state lives in `_install_state`, a dict the first
  status poll after completion pops. `manage.py install-game` has its own copy (2 h timeout, no
  `CREATE_NO_WINDOW`). Nothing parses SteamCMD's output or checks the disk.
- Processes: `core/process_manager.py` keeps `ProcessState` in memory, pipes stdout only when the
  driver `uses_stdout()` (all three game drivers return `False`, so their console goes to
  `DEVNULL`), tails the game's log file from its end, maps three NTSTATUS codes, and discards the
  buffer when the process exits. `_kill_tree` has a latent `UnboundLocalError`. Nothing persists a
  pid, so after a panel restart games are invisible and Start launches a second copy.
- No lock of any kind exists; the browser disables buttons with JavaScript only.
- The service is WinSW 2.12 running `run.py` as LocalSystem; panel logging has no timestamps.
- Constraints: Windows Server (Core included), Python 3.14; new dependencies only when they carry
  their weight (see D1), with Windows x64 / cp314 wheels, locked by hash and audited; Windows
  PowerShell 5.1 is not involved. SteamCMD's exact strings must come from recorded real output
  (analysis §4.2.5).

## Goals / Non-Goals

**Goals:**
- One durable source of truth (SQLite) for server state and jobs, shared by the panel and
  `manage.py`.
- An install pipeline whose success is decided by evidence on disk, testable without SteamCMD
  through recorded output.
- Game processes independent of the panel's lifetime, with exit codes and output still captured.

**Non-Goals:**
- An async job queue with workers or priorities: at most one job per server, started immediately.
- Streaming state to the browser (SSE) and the new UI: change 3. The existing pages poll as today.
- Graceful stop (console commands, Ctrl+C) and auto-restart: change 7. Stop stays a tree kill.
- Making backups, restores and Workshop downloads jobs: they only check the lock.

## Decisions

### D1. SQLAlchemy Core and Alembic, synchronous engine (owner's decision)
The owner chose maintainability and engine portability over zero dependencies: the schema is
declared with SQLAlchemy Core (`Table` objects in `core/db_schema.py`), queries use Core
expressions, and the schema is versioned with Alembic. `database.py` keeps its public functions
(same names and results), so routers and `manage.py` do not change; each also gets a synchronous
form used by job threads and the CLI.
- **Synchronous engine** (`sqlite` + the standard `sqlite3` driver), with the async functions
  running the sync ones in `asyncio.to_thread`. This avoids `greenlet` (a C extension the asyncio
  extension needs) and lets job threads (D4) use the database without the event loop.
  `aiosqlite` is removed.
- **Real transactions**: `connect_args={"autocommit": False, "timeout": 5}` (Python 3.12+, the
  SQLAlchemy SQLite dialect's recommended mode), so DDL is wrapped in `BEGIN … COMMIT` and a
  failed migration rolls back. A `connect` listener sets `PRAGMA foreign_keys=ON` (toggling the
  driver's autocommit as the dialect documentation shows). WAL is enabled when migrating, so the
  panel and `manage.py` can read while the other writes.
- **Alembic run from code** at start (`main.py` lifespan, `run.py`, `manage.py`), never by hand:
  `migrations/` holds `env.py` and the revisions; `Config` is built in code with the shared
  connection in `config.attributes["connection"]` and `transaction_per_migration=True`. Revision
  `0001` is the schema every panel created before versioning; `0002` adds `server_runtime` and
  `jobs`. A database with the old tables but no `alembic_version` is stamped `0001` and upgraded;
  a new file is upgraded from empty.
- **Before upgrading** an existing file, it is copied with SQLite's backup API to
  `hub.db.<revision>.bak`. A revision the scripts do not know (a newer panel) raises
  `DatabaseVersionError` without touching the file; a failing revision raises
  `DatabaseUpgradeError` and leaves the database at the previous revision. Both become the same
  kind of clear stop as `ConfigError` (exit code 2 in `run.py` and `manage.py`). How Alembic reports
  an unknown revision is checked by a test, not assumed (the documentation does not specify it).
- Versions pinned: SQLAlchemy 2.1.8 (the newest release at least two weeks old), Alembic 1.20.1,
  Mako 1.4.3 (Alembic's template engine); all MIT, with Windows cp314 or pure-Python wheels.
- *Rejected*: hand-written migrations on `PRAGMA user_version` (the first plan: no dependencies,
  but a home-grown mechanism to maintain and no engine portability); the SQLAlchemy ORM (sessions
  and lazy loading add implicit state for five simple tables; it can be layered on the same
  `Table` objects later); the asyncio engine (needs `greenlet`, and job threads would need the loop).

### D2. Tables
Revision `0002` adds:
- `server_runtime(server_id PK → server_instances ON DELETE CASCADE, state, pid, pid_create_time,
  exe, run_log, started_at, last_exit_code, last_exit_at, last_reason, last_lines_json, updated_at)`.
  Missing rows are created lazily as `not_installed` (Steam drivers) or `stopped` (generic).
- `jobs(id PK, server_id → server_instances ON DELETE CASCADE, kind, status, created_at,
  started_at, ended_at, progress, result_text, log_path, attempt, owner_pid, owner_create_time,
  owner_kind)` with `CREATE UNIQUE INDEX jobs_one_active ON jobs(server_id) WHERE status IN
  ('queued','running')`.
Existing servers get no `server_runtime` row in the migration; the lazy rule plus the manifest
check (D5) decide their first state, so the migration never guesses.

### D3. The database is the lock
Creating a job is an `INSERT` with status `queued`; the partial unique index makes a second active
job on the same server fail with `IntegrityError`, which becomes `JobBusyError` carrying the active
job. This works across processes (panel and `manage.py`) without file locks. Start, restart,
backup, restore and delete check for an active job in the same transaction that changes state.
Inside the panel, one `asyncio.Lock` per server serialises start/stop/restart so two concurrent
requests cannot both launch a game.
- *Rejected*: a lock file per server (stale after a crash, needs its own recovery) and an
  in-memory lock only (does not cover `manage.py`, lost on restart).

### D4. Job runner
`core/jobs.py` creates, updates and finishes job records and runs a job's work in a thread.
The panel calls it through `run_in_executor` and keeps the task in a registry with a
`threading.Event` for cancellation; `manage.py install-game` calls the same function
synchronously and prints the lines. Progress is written to the database at most every 2 s. Owner
identity is `(pid, psutil create_time, 'panel'|'cli')`. Processes are started with `Popen` and
reader threads, as the `hub-core` skill requires (no asyncio subprocesses on Windows).

### D5. Verified SteamCMD install (`core/steamcmd_job.py`)
The recordings in `tests/fixtures/steamcmd/` (see its README) settled several points: SteamCMD's
stdout is fully buffered when piped (every line arrives when it exits), its non-result lines are
in the Windows display language, a self-update run exits 7 and the next one 0, failures exit 8,
and two sessions from one SteamCMD folder work side by side.

1. **Self-update first**: run `steamcmd +quit` until a run exits 0 (at most 3 runs; exit 7 means
   "updated, relaunching"). Completion is decided by the exit code, never by text, because the
   text is localised.
2. **Download**: `steamcmd +@ShutdownOnFailedCommand 1 +@NoPromptForPassword 1
   +force_install_dir <dir> +login anonymous +app_update <id> [validate] +quit`, `cwd` = SteamCMD's
   folder, `stdin` = `DEVNULL` (the current "type quit" heuristic goes; `+quit` and
   `ShutdownOnFailedCommand` end the session). `validate` only when the job kind is `install` and
   no complete manifest exists yet, or kind `repair`.
3. **Live progress and liveness** cannot come from stdout. While SteamCMD runs, a monitor thread
   samples every 2 s: new lines of SteamCMD's `logs/content_log.txt` for this app id (phase:
   downloading, verifying, committing; appended to the job log), the bytes in the install folder
   and the manifest's `BytesToStage` (the total, written when the update starts). Progress =
   bytes on disk / `BytesToStage`, capped at 99 % until the result is known. The stall watchdog
   (20 min) resets on any of: a new content-log line for the app, growth of the install folder, or
   stdout data. Stdout is read continuously anyway (it must not block) and parsed for the result.
4. **Parse** with patterns defined in one module, each backed by a recorded fixture and all on
   English lines only: the success line (`Success! App '<id>' fully installed.` / `already up to
   date.`), the failure line (`ERROR! Failed to install app '<id>' (<reason>)`), and content-log
   phase lines (`AppID <id> App update changed : …`).
5. **Verify**: `steamapps/appmanifest_<id>.acf` parsed as Valve KeyValues (a small tokenizer for
   quoted keys/values and braces, no dependency) must have `StateFlags` `4`, and the driver's
   `server_executable` must exist. All three conditions are required; the exit code is logged only.
6. **Classify**: a table maps recorded failure reasons to `permanent`, each with a message
   (`No subscription`: the game needs a Steam account that owns it; `Missing configuration`: the
   app id does not exist or has no server for Windows), or `transient`; a session that ends without a
   success or failure line is `transient` (the self-update relaunch case). Transient → retry, at
   most 3 attempts, waiting 10 s then 30 s; permanent or unknown failure line → fail at once.
   A failure reason that has not been recorded is reported as unknown, never guessed.
- *Rejected*: trusting the exit code (the original bug); `+app_status` after install (another
  SteamCMD session per job; the manifest is the same information, already on disk).

### D6. Games are launched detached
WinSW stops a service by killing the process and its descendants, found through their parent
process id. A game started directly by the panel is a descendant, so it dies with every panel
restart. The panel therefore starts a short-lived launcher (`python -m core.launcher`, the venv's
own interpreter) with `CREATE_NO_WINDOW`; the launcher starts the game with
`CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB | CREATE_NO_WINDOW`, its stdout and stderr
redirected to a per-run console file and stdin to `NUL`, writes `{pid, create_time, exe}` as JSON to
its own stdout and exits. The game's parent is then a process that no longer exists, so it is not a
descendant of the panel. If breakaway is denied (the panel runs inside a job that forbids it, as on
GitHub's Windows runners: found in CI), the panel starts the launcher through WMI
(`Win32_Process.Create` via PowerShell's `Invoke-CimMethod`, available on Server Core): WMI creates it
as a child of its own service, outside the panel's job, and the launcher starts the game from there
(spec and result through files). Only if both fail does the launch fail, with the reason. Both paths
run in CI: the direct one in the service-based end-to-end test, the WMI one in the pytest job.
- *Rejected*: starting games as children (the current behaviour, dies with the panel); WMI as the
  only path (about a second slower per start and an extra PowerShell process; kept as the
  fallback); starting the game inside the job when breakaway is denied (it would silently die with
  the panel, breaking decision 1); a separate supervisor service per game (an installer and service
  change, out of scope).

### D7. Watching processes the panel did not start directly
Because the game is not the panel's child, its exit code comes from the Windows API: the panel opens
the process with `OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION)` through `ctypes`,
waits on the handle in a watcher thread and reads `GetExitCodeProcess`. For a fresh launch the handle comes from the launcher itself: it duplicates its own process handle into the panel (`DuplicateHandle`, the same limited rights), so a game that exits within a second is never lost — a dead process that nobody holds a handle to disappears with its exit code. This works both right after
a launch and after re-attaching. A process is "ours" only if pid, `create_time` (to 10 ms) and
executable path all match the stored values (`psutil`), which also guards against pid reuse after a
reboot. Stop kills the game and its descendants (the existing tree kill, with the `UnboundLocalError`
fixed) and marks the stop as requested, so the exit is recorded as stopped, not crashed.

### D8. Output capture and run logs
Each run has `data/runs/<server-id>/<YYYYmmdd-HHMMSS>.log`. A tailer thread follows two sources —
the console file (D6) and the driver's game log file — and appends each line to the run log with a
local ISO-8601 timestamp and the source, to the in-memory buffer the WebSocket uses, and to a deque of
the last 50 lines. The game log is followed from the start of this run: if the file at launch is the
same file (same file id from `os.stat`) its current size is the starting offset; if it is created,
recreated (file id changes) or truncated afterwards, it is read from the beginning. When the process
exits the tailer drains both files before the exit is recorded, so a failure in the first second is
kept. On exit the panel stores exit code, time, reason and the last 50 lines in `server_runtime`.
Retention: logs older than 30 days are deleted when the panel starts.
- *Rejected*: piping stdout to the panel (the pipe breaks when the panel restarts, and a full pipe
  can block the game).

### D9. Exit reasons (`core/exit_codes.py`)
Exit codes are normalised to unsigned 32-bit (so `-1` and `4294967295` are the same code) and
mapped to a reason key: the three NTSTATUS codes already known, plus `0xC000007B` (wrong
architecture or damaged DLL), `0xC0000409` (stack buffer overrun), `0xC00000FD` (stack overflow),
`0xC000013A` (closed with Ctrl+C or the console), `0xFFFFFFFF` (the game reported its own error:
check its configuration and last lines), and `1` (generic error). Unknown codes show decimal and
hexadecimal. Reason keys map to messages through the catalog of D15.

### D10. State machine (`core/runtime.py`)
States and allowed transitions:
`not_installed → installing`, `installing → stopped | not_installed`, `stopped|crashed → starting`,
`starting → running | crashed | stopping`, `running → stopping | crashed`, `stopping → stopped`,
`stopped|crashed → installing` (update/repair), `stopped → not_installed` (reconciliation finds the game files gone). Any other transition raises `InvalidTransition`. Transitions are a single `UPDATE … WHERE state IN (<allowed origins>)`, so concurrent requests from the panel and `manage.py` cannot both succeed. A job
puts the server in `installing` and, when it ends, the manifest check decides `stopped` or
`not_installed`. The generic driver has no Steam app: its servers start in `stopped` and never
enter `installing`.

### D11. Reconciliation on panel start
In the lifespan, after migrations and before serving requests:
1. Jobs `queued`/`running` whose owner process is gone (pid + create_time) become `interrupted`;
   SteamCMD processes whose command line contains that server's install folder are tree-killed;
   the server's state is recomputed from the manifest.
2. Servers in `starting`/`running`/`stopping` whose process matches (D7) are re-attached: watcher
   and tailer restart on the stored console file and the game log; otherwise they become
   `crashed` with "ended while the panel was not running" and the exit code unknown.
3. Old job and run logs are deleted (D8).

### D12. Driver contract
`GameDriver` gains `server_executable: str | None` (relative to the install folder). The install
command is built by `core/steamcmd_job.py` from `steam_app_id`; `get_install_command` and the
unused `get_update_command` are removed. Drivers whose start command needs the executable keep
checking it there. `uses_stdout()` is removed: the console is always captured (D8).

### D13. Panel and `manage.py` integration
- `routers/servers.py`: install/update/repair create a job (409-style message when busy), status
  reads the job record, a cancel route sets the job's cancel event, start/stop/restart/delete go
  through `core/runtime.py`, mod download checks the lock. `_install_state` is removed.
- `routers/backups.py`: backup, upload-restore and restore refuse when a job is active.
- Templates: the existing pages show the stored state, job progress and result with a cancel
  button, and the last crash (reason and last lines) with a link to the run log. No new design.
- `manage.py install-game`: same runner, `--repair`, exits non-zero with the busy message.
  `create-server`/`restore` respect the lock.
- `main.py`: migrations, reconciliation, and logging format
  `%(asctime)s %(levelname)s %(name)s %(message)s` with ISO-8601 dates.

### D15. Operator messages: English source strings in one catalog
English is the source language of every user-facing text (project rule); translations come later
with `panel-i18n` (change 3). Every message this change introduces — job results and failure
reasons, exit reasons, refusals ("an install is in progress"), state names — is defined once in
`core/messages.py` as a stable key with an English template and named parameters
(`{executable}`, `{code}`, `{job}`), and code stores and passes **keys and parameters**, never
finished sentences. The database stores the key and its parameters (`last_reason` and
`result_text` as JSON `{"key": …, "params": {…}}`), so a stored crash reason can be rendered in
whatever language the viewer uses once translations exist. A unit test checks that every key used
in the code exists in the catalog and that every template's placeholders match its parameters.
The existing Spanish pages keep their current texts until change 3 translates the whole UI, so for
a while new messages appear in English next to older Spanish ones.
- *Rejected*: writing the new messages in Spanish like the current pages (they would have to be
  rewritten as source strings later) and adopting gettext/Babel now (the translation system and
  its workflow are decided in change 3; a key catalog moves to it without touching call sites).

### D14. Testing approach
- **Recorded SteamCMD output** in `tests/fixtures/steamcmd/*.txt`, captured on the development
  machine with a real SteamCMD: first run of a fresh SteamCMD (self-update), install of a small
  anonymous app (Steamworks SDK Redist, app 1007), the same app already up to date, an app that
  needs a licence with anonymous login, and an invalid app id. A failure that cannot be reproduced
  safely (disk full) is not added to the classification table until it is recorded.
- **Fake SteamCMD**: a Python script run with `sys.executable` that replays a fixture with its exit
  code, optionally writes a manifest, sleeps or hangs, so the job runner is tested end to end with
  real processes and the stall watchdog with a short timeout.
- **Detached launch**: an integration test starts the mock server through the launcher from a child
  "panel" process, kills that process tree the way WinSW does, and checks that the game survives,
  that re-attach accepts it and that a different process with a reused pid is rejected.
- The `installer-e2e` workflow is extended: create a generic server running
  `tools/mock_server.py`, start it through the panel's HTTP API, restart the service, and check the
  game has the same pid and the panel shows it running.
- Migrations: a version-1 database fixture with data is upgraded and compared; a failing step leaves
  it untouched; a newer version is refused.

## Security

- **Processes as LocalSystem**: games still run as LocalSystem (decision 2). The launcher passes an
  argument list, never a shell string; the executable path comes from the driver and the install
  folder, not from free text in a request.
- **Pid reuse**: re-attaching or stopping requires pid, creation time and executable to match, so the
  panel can never adopt or kill an unrelated process (D7).
- **Process handles**: opened with `SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION` only; stopping
  uses `psutil` on a verified process.
- **SteamCMD**: anonymous login only (decision 3), so no credentials are passed or logged. The app
  id is an integer from the driver.
- **Logs**: job and run logs live under `paths.data`, like the database; they contain game output,
  which may include player names or IPs, so retention is bounded (30 days) and they are never served
  outside the authenticated panel.
- **Inputs**: job and server ids are integers checked against the database; cancel only affects
  the job of the server in the URL.

## Risks / Trade-offs

- [WinSW or Windows puts the panel in a job object that forbids breakaway, and games still die with
  the service] → D6 fails the launch with a clear reason instead of silently; the extended
  `installer-e2e` restarts the real service with a running game, so this is caught in CI on Windows
  Server.
- [A detached game cannot be stopped if its pid record is lost] → the record is written before the
  launcher returns and the server is `starting` until then; reconciliation also matches by install
  folder for a game whose record was not written.
- [SteamCMD changes its wording] → every pattern has a fixture; an unknown line fails safe (the job
  fails with the last lines, nothing is reported as installed).
- [WAL creates `hub.db-wal`/`-shm` files] → already ignored by Git (change 1); backups of `data/`
  must copy them or checkpoint first; documented.
- [Migration on a server with a locked database] → `busy_timeout` and one transaction per step; a
  failure keeps the previous version and the `.bak` copy.
- [Recording fixtures needs network and a SteamCMD download on the development machine] → done
  once in task 1.x; the files are committed, tests never touch the network.

## Migration Plan

1. Deploy as usual (`deploy.bat` or `setup-server.ps1`). On first start the panel copies `hub.db`
   to `hub.db.v1.bak`, upgrades it to version 2 and reconciles. Running games from the old version
   are children of the old panel and stop with it during the update, as they do today; from this
   version on they survive.
2. Servers get their state lazily: installed games (complete manifest) show as stopped.
3. Rollback: the deploy tool's rollback restores the previous app; the previous panel cannot open a
   version-2 database only if it checks versions, which it does not, and version 2 only adds tables,
   so the old panel keeps working with it. To return to exactly the old file, restore
   `hub.db.v1.bak`.

## Open Questions

- Whether SteamCMD on Windows needs more than one `+quit` run to finish a large self-update; the
  recorded first run answers it and only changes a constant (D5.1).
