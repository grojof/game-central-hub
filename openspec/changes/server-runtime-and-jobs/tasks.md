# Tasks

## 1. Recorded SteamCMD output and a fake SteamCMD

- [x] 1.1 Record real SteamCMD output on the development machine into `tests/fixtures/steamcmd/` (with a README saying how and when each was captured, SteamCMD version, local paths anonymised): first run of a freshly extracted SteamCMD with `+quit`, install of app 1007 (with and without `validate`), the same app already up to date, an app that needs a licence with anonymous login, an invalid app id, and a copy of the resulting `appmanifest_1007.acf`; verify every file is ASCII/UTF-8 text with no user name or machine path left (D14).
- [x] 1.2 Write `tests/fakes/fake_steamcmd.py` (replays a fixture in one burst with its exit code like the real buffered stdout, consumes one scenario run per invocation, appends live lines to `logs/content_log.txt`, grows the install folder, writes a manifest and the server executable, can hang and spawn a child) and its own tests; verify with `pytest tests/integration/test_fake_steamcmd.py` (D14).

## 2. Database versioning (`panel-database`)

- [x] 2.1 Write failing tests with a version-1 database fixture holding users, servers and backups: scenarios "Database from before versioning", "Upgrade an existing installation" (records unchanged, `.bak` copy made), "Current database", "Upgrade step fails" (a deliberately failing step leaves version and data intact) and "Rolled-back panel" (version above the newest refused, file unchanged); verify they fail for the expected reason.
- [x] 2.2 Add SQLAlchemy 2.1.8, Alembic 1.20.1 and Mako 1.4.3 to `requirements.in` and remove `aiosqlite`; regenerate both locks, verify a clean hashed install, `pip check` and `pip-audit`, and update `THIRD_PARTY_NOTICES.md`, `docs/dependencies.md`, `AGENTS.md` (library table) and the README stack line (D1).
- [x] 2.3 Move `database.py` to SQLAlchemy Core (schema in `core/db_schema.py`, same public functions plus sync forms, `autocommit=False` connections with foreign keys and timeout) and add `migrations/` with revisions `0001` (pre-versioning schema) and `0002` (`server_runtime`, `jobs`, partial unique index), run from code with the `.bak` copy, WAL, stamping of pre-versioning files and the two error types (D1, D2); verify the tests from 2.1 pass and the existing suite still passes.
- [x] 2.4 Write failing tests and wire `DatabaseVersionError` / `DatabaseUpgradeError` into `main.py` lifespan, `run.py` and `manage.py` as a clear stop with exit code 2, and make `manage.py` migrate before use (scenario "manage.py first after an update"); verify the tests pass.

## 3. Messages, exit reasons, state machine and driver contract

- [x] 3.1 Write failing unit tests for the English message catalog `core/messages.py` (every key used in `core/` and `routers/` exists, placeholders match parameters, a rendered message from a stored key+params) and implement it (D15); verify the tests pass.
- [x] 3.2 Write failing unit tests for `core/exit_codes.py`: `-1` and `4294967295` give the same reason, the NTSTATUS table of D9, unknown codes in decimal and hexadecimal (scenarios "Game exits with -1", "Game cannot load a DLL", "Unknown exit code"); implement it; verify the tests pass.
- [x] 3.3 Write failing unit tests for the state machine (every allowed transition of D10 and a forbidden one raising; lazy creation as `not_installed` for Steam drivers and `stopped` for generic — scenario "New server"); implement `core/runtime.py` state storage and transitions; verify the tests pass.
- [x] 3.4 Add `server_executable` to `GameDriver` and the three game drivers, with a test that it is the file each driver starts, and document it in the `game-hub-driver` skill. Removing `get_install_command`/`get_update_command` and `uses_stdout` moves to the tasks that replace their callers (8.1 and 8.3, and 6.2), so nothing breaks in between; verify `pytest tests/unit/test_driver_contract.py` passes.

## 4. Jobs and the lock (`game-install-jobs`)

- [x] 4.1 Write failing tests for `core/jobs.py`: create/update/finish records with progress and result (scenario "Job outcome survives a panel restart" by reopening the database), a second active job on the same server refused with the active job named, a job on another server allowed, and the lock holding across two OS processes (scenarios "Second install from the panel", "Other servers are not blocked"); verify they fail for the expected reason.
- [x] 4.2 Implement job records, `JobBusyError`, owner identity, progress throttling and the cancel event registry (D3, D4); verify the tests from 4.1 pass.
- [x] 4.3 Write failing tests and implement job-log files `data/jobs/<id>.log` (and the run-log path `data/runs/<server>/<start>.log`) in `core/logfiles.py` with one timestamped line per output line, flushed per line, and retention cleanup (scenarios "Log after a failed install", "Old logs are removed"); verify the tests pass.

## 5. Verified SteamCMD install

- [x] 5.1 Write failing unit tests for output parsing against the fixtures of 1.1: success (installed / already up to date), failure reason, content-log phase lines filtered by app id; the KeyValues manifest reader (`StateFlags`, `BytesToStage`); and progress = bytes on disk / `BytesToStage` capped at 99 %; verify they fail.
- [x] 5.2 Implement the parser and manifest reader in `core/steamcmd_job.py` with every pattern tied to a fixture (D5.4, D5.5); verify the tests from 5.1 pass.
- [x] 5.3 Write failing job-level tests with the fake SteamCMD: "SteamCMD exits with 0 without downloading", "Complete install", "Executable missing after a reported success", "Server already up to date", "Fresh SteamCMD updates itself" (self-update runs before the download), "Update does not validate", "Repair validates", "Progress is visible while downloading"; verify they fail.
- [x] 5.4 Implement the job sequence: self-update, download command with `validate` only when needed, `stdin` closed, verification of success line + manifest + executable (D5.1-D5.5), and the same manifest + executable check as the `installed` input of `runtime.initial_state` (so an existing installation starts as stopped after the upgrade); verify the tests from 5.3 pass.
- [x] 5.5 Write failing tests for classification and retries: "Game needs a Steam account" (permanent, one run, message), "Unrecognised failure" (generic message, last lines), "Session cut off once" (retried and succeeds, retry in the log), "Permanent failure is not retried", "Retries exhausted"; implement the table and back-off (D5.6); verify the tests pass.
- [x] 5.6 Write failing tests for "Long silent download is not a stall" and "SteamCMD hangs" (watchdog with a short test timeout kills SteamCMD and the process it started) and "Cancel a running install" (process gone, job cancelled, new job allowed); implement the watchdog (reset by content-log lines, folder growth or stdout, D5.3) and cancellation with the fixed tree kill; verify the tests pass.

## 6. Detached games and output capture (`server-lifecycle`)

- [x] 6.1 Write failing integration tests: the mock server started through `core.launcher` from a child "panel" process survives when that process tree is killed the way WinSW does (scenario "Panel process killed"); the launcher reports pid, create_time and exe; a launch whose executable does not exist returns the reason (scenario "Executable cannot be launched"); verify they fail.
- [x] 6.2 Implement `core/launcher.py` and `core/game_process.launch()` with the creation flags of D6 and the console file; verify the tests from 6.1 pass. (Starting games through it and removing `uses_stdout` from the drivers happens in 6.4-6.5, where start goes through the state machine.)
- [x] 6.3 Write failing integration tests for watching a non-child process: exit code read through the Windows API, stop of a verified process recorded as stopped (scenario "Stop a running server"), and identity checks refusing a process whose create_time or exe differ (scenario "Process id reused by another program"); implement D7 and fix the `_kill_tree` `UnboundLocalError`; verify the tests pass.
- [x] 6.4 Write failing tests for run logs and crash capture with real processes: console and game-log lines with timestamps in the run log, "Log file the game recreates", "Game fails within a second", "Game exits with -1" (state crashed, reason, last 50 lines stored), "Log of a crashed run"; implement the tailer, drain on exit and persistence (D8) in `core/game_runs.py`, launching games through `core.game_process`; verify the tests pass.
- [x] 6.5 Write failing tests and implement start/stop through the state machine with the per-server lock: "Start an installed server", "Start a server that is not installed", "Start an already running server" (two concurrent requests, one process), "Start during an install"; verify the tests pass.

## 7. Reconciliation on start

- [x] 7.1 Write failing tests for reconciliation: "Game still running after a panel restart" (re-attached, stoppable, new output in the run log), "Game ended while the panel was down", "Process id reused by another program", "Panel restarted during an install" (job interrupted, fake SteamCMD killed, state recomputed), "Install from manage.py still running" (owner alive, job kept); verify they fail.
- [x] 7.2 Implement reconciliation in the lifespan before serving requests (D11); verify the tests from 7.1 pass and that the panel starts normally on an empty database.

## 8. Panel and manage.py integration

- [x] 8.1 Write failing API tests for the install routes: install/update/repair create jobs, a busy server answers with the busy message and starts nothing, status reads the job record after a restart, cancel works (scenarios "Second install from the panel", "Install in progress", "Installed game"); implement the routes through `core/server_service.py` and remove `_install_state` and `_run_install` (D13); verify the tests pass.
- [x] 8.2 Write failing API tests for actions refused during a job: "Start during an install" (request made from an old page), "Restore during an install", "Delete during an install", plus backup and mod download; switch the start/stop/restart routes to `core.game_runs`, remove `uses_stdout` from the drivers (the console is always captured), and implement the checks in `routers/servers.py` and `routers/backups.py`; verify the tests pass.
- [x] 8.3 Write failing CLI tests and make `manage.py install-game` use the job runner (through `core/server_service.py`) with `--repair`, then remove the drivers' `get_install_command`/`get_update_command` (D12) with `git grep` showing no callers left (scenario "Install from manage.py while the panel installs": non-zero exit, busy message, no SteamCMD); verify the tests pass.
- [x] 8.4 Update the existing templates to show the stored state, job progress/result with a cancel button and the last crash reason and lines with a link to the run log (existing language and style); verify with API tests on the rendered HTML and by running the panel locally against the mock server.
- [x] 8.5 Write a failing test and add timestamps to the panel's log format in `main.py` and `manage.py` (scenario "Service log"); verify the test passes.

## 9. CI, documentation and changelog

- [ ] 9.1 Extend `tests/e2e/Test-InstallerE2E.ps1`: create a generic server running `tools/mock_server.py`, start it through the panel's HTTP API, restart the service, and check the game keeps its pid and the panel shows it running (scenario "Panel service restarted"); verify `installer-e2e` passes on the PR.
- [x] 9.2 Update `docs/architecture.md` (states, jobs, detached games, logs), `docs/games.md` (states and failure reasons with what to do), `docs/deploy.md` (`manage.py install-game`, `--repair`, busy errors), the `hub-core` skill (jobs, lock, launcher, reconciliation rules) and `CHANGELOG.md`; verify `docs-check` passes.

## 10. Integration check

- [ ] 10.1 Run locally the full pytest suite (including `integration`), Pester, `pip-audit`, `openspec validate --all --strict` and `docs-check`, and a manual run of the panel: install app 1007 with the real SteamCMD into a temporary folder through the panel (job succeeds, manifest verified), start and crash the mock server, restart the panel with the mock server running (re-attached); verify everything passes and the repository `config.yaml` is unchanged.

## Workflow follow-up

- Deploy to the production server with `deploy.bat` and check Enshrouded: install job verified, start, and on a crash the stored reason and last lines.
- Archive the change after CI and review pass (`openspec archive server-runtime-and-jobs`).
