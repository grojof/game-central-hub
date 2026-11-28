# Proposal

## Why

A game server can be reported as installed when SteamCMD downloaded nothing, can be started in
the middle of an installation, and disappears from the panel without a word when it crashes or
when the panel restarts. That is exactly what happened with Enshrouded on the production server
(`analysis/2026-11-28-redesign.md` §1): the panel trusts SteamCMD's exit code, keeps every state
in memory, has no locks and throws away the game's output. With the test harness in place
(change 1), this change makes installs and the server lifecycle durable and verifiable, so the UI
redesign (change 3) can show real states instead of guesses (§2.1, §4.1, §4.2, §6 change 2).

## What Changes

- **Persistent server state.** Each server has a stored state (not installed, installing,
  stopped, starting, running, stopping, crashed) with the reason of the last stop, kept in the
  database and shown by the panel. It survives a panel or service restart.
- **Jobs with one-at-a-time locking.** Installs and updates become jobs recorded in the database
  (queued, running, succeeded, failed, cancelled, interrupted), with progress, a result message
  and a persistent log. Only one job can be active per server, enforced by the database, so the
  panel and `manage.py` can never run two SteamCMD sessions on the same server. Start, backup,
  restore and delete are refused on the server while a job is active, not only greyed out in the
  browser. A running job can be cancelled.
- **Verified SteamCMD installation.** An install counts as successful only when SteamCMD reports
  the app fully installed or already up to date, the app's manifest says it is fully installed and
  the game's executable exists; the exit code is only a hint. SteamCMD's self-update is completed
  before the download starts, `validate` is used only on the first install or an explicit repair,
  known failures get a plain-language message (no licence, invalid app, disk), and transient
  failures are retried a bounded number of times. Every exact SteamCMD string the code relies on is
  taken from recorded real output.
- **Crash capture.** The game's console output and its log file are always captured from the
  start of the run, flushed when the process exits, and the last lines, the exit code and a
  plain-language reason (including `-1`, the Enshrouded case) are stored with the server.
- **Games outlive the panel (decision 1).** Game processes are launched detached from the panel's
  process tree, so restarting or updating the panel does not kill them. On start the panel
  reconciles: it re-attaches to games that are still running (checking process id, creation time
  and executable), records the ones that ended while it was away, marks jobs whose owner process
  died as interrupted, and stops orphaned SteamCMD processes it started.
- **Timestamped, persistent logs.** Every job and every game run writes a timestamped log under
  the data folder, with a retention limit; the panel's own log lines carry timestamps.
- **Database schema versioning.** The database records its schema version and upgrades itself in
  place on start, keeping existing users, servers and backups.
- Drivers declare their server executable; `validate` is no longer forced on updates.

**Out of scope**: the new interface, htmx 2, live status/console streams and the English/Spanish
UI (`panel-ui-redesign`, change 3; this change only adapts the existing pages to show the new
states, job progress and crash reason). Every new message is written in English, the source
language, in one catalog of message keys that the later translation system (`panel-i18n`) will
translate; the existing Spanish texts stay until change 3; graceful stop with console
commands, automatic restart after a crash and schedules (change 7); "ready" detection per game and
game profiles (change 5); Steam accounts other than anonymous (decision 3); moving backups,
restores and Workshop downloads into the job system (they are only blocked while a job runs).

**Operator impact**: the panel tells the truth about each game server. An install that did not
really download the game ends as failed, with the reason and what to do, instead of "OK". While a
server installs, it cannot be started, backed up or restored by accident. If a game crashes, the
panel keeps the reason and the last lines it printed. Restarting or updating the panel no longer
stops the games. On the first start after updating, the panel upgrades its database by itself;
existing servers, users and backups are kept.

## Capabilities

### New Capabilities

- `server-lifecycle`: the stored state of each game server and how it changes — start and stop,
  crash capture with exit reason and last lines, run logs, survival across panel restarts and
  reconciliation when the panel starts.
- `game-install-jobs`: installs and updates as jobs — one active job per server shared by the
  panel and `manage.py`, verified SteamCMD installation, error classification and retries,
  cancellation, job logs, and which actions are refused while a job runs.
- `panel-database`: how the panel's database is versioned and upgraded in place without losing
  data.

### Modified Capabilities

None. `deploy-tool` keeps its requirements (package contents); `manage.py install-game` changes
behaviour as part of `game-install-jobs`.

## Impact

- **Code**: new `core/jobs.py` (job records, lock, runner), `core/steamcmd_job.py` (verified
  install: self-update, `app_update`, output parsing, manifest check, classification, retries),
  `core/runtime.py` (state machine, reconciliation, run logs) and `core/exit_codes.py`;
  `core/process_manager.py` launches games detached with console output to a file and tails it;
  `database.py` moves to SQLAlchemy Core with Alembic migrations (`migrations/`), keeping its functions, and gains the `server_runtime` and `jobs` tables;
  `routers/servers.py` (install, status, start/stop/restart, delete), `routers/backups.py`
  (refuse while a job runs) and `manage.py install-game` use them; `main.py` reconciles on start
  and adds timestamps to logging; `drivers/base.py` gains `server_executable` and the
  `validate`-only-when-needed install command; the three game drivers declare their executable.
  Existing templates show the stored state, job progress and last crash.
- **Dependencies**: adds SQLAlchemy 2.1.8, Alembic 1.20.1 and Mako 1.4.3 (MIT, locked by hash); removes
  `aiosqlite`.
- **Data**: `data/jobs/<id>.log` and `data/runs/<server-id>/<timestamp>.log`, with retention.
  `hub.db` gets two tables and a schema version.
- **Tests**: recorded SteamCMD output under `tests/fixtures/steamcmd/`; unit tests for parsing,
  classification, the state machine and migrations; integration tests with real processes for
  detached launch, survival of the parent's death, re-attach and crash capture.
- **Docs**: `docs/architecture.md`, `docs/games.md` (states, failure reasons), `docs/deploy.md`
  (`manage.py install-game`), the `hub-core` and `game-hub-driver` skills, `CHANGELOG.md`.
- **Existing installations**: the first start after updating migrates `hub.db`; servers start in
  "stopped" (or re-attached if their game is running); no game files are touched.
