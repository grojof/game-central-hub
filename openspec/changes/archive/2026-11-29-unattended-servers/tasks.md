# Tasks

## 1. Clean stop (`server-lifecycle` "Stopping a server")

- [x] 1.1 Spike in the scratchpad: launch a Python test game with the panel's launcher flags (`CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW`, stdin null, output to a file). From a separate process with no console, check that `AttachConsole` plus `GenerateConsoleCtrlEvent(CTRL_BREAK_EVENT, pid)` reaches its `SIGBREAK` handler. Record the result in design.md Risks; if it does not work, stop and propose another way before going on.
- [x] 1.2 Add `--on-break save|ignore` to `tools/mock_server.py` (prints "saving" and exits 0, or ignores the signal). Write failing unit tests for `core/console_signal` (the helper command: the panel's Python, `-I`, no window, the pid as an integer; a non-zero helper exit gives False). Verify they fail; implement; verify they pass.
- [x] 1.3 Write failing integration tests with the real mock:
  - with `--on-break save`, stop ends with the game closing by itself before the grace period, no kill, and "closed by itself" in the run log;
  - with `--on-break ignore` and `stop_grace_s` shortened, the game and its child are killed after the grace period, with "ended by force";
  - after a panel restart (an unwatched game), the same two paths work;
  - the server is stopped, never crashed.

  Scenarios: "Stop a running server", "Game that closes when asked", "Game that ignores the request". Verify they fail.
- [x] 1.4 Implement D1: `GameDriver.stop_grace_s`, `_graceful_stop` in `game_runs` for watched and unwatched games, and the restart wait in `routers/servers._restart`. Verify 1.3 and the existing game run and stop tests pass.

## 2. Storage

- [x] 2.1 Write the failing migration test for `0006`:
  - the maintenance columns with their defaults on existing servers;
  - `auto_restart = 1` for existing servers and as the new default;
  - `server_runtime.restart_note`;
  - records kept, and the `.bak` copy.

  Verify it fails; add the migration, the schema columns and the runtime encoding of `restart_note`; verify it passes.

## 3. Automatic restart (`server-lifecycle`)

- [x] 3.1 Write failing unit tests for the crash guard (3 crashes within 10 minutes with a fake clock gives up; older crashes are forgotten). Write failing integration tests with the mock and the delay shortened:
  - a crash with restart on is running again, and the note says when and why;
  - a crash loop stays crashed with the gave-up note;
  - with restart off, it stays crashed;
  - after an operator stop, there is no restart;
  - an operator action during the delay wins;
  - a manual start or stop clears the note.

  Scenarios: "Crash with automatic restart on", "Crash loop", "Automatic restart off", "Stopped by the operator". Verify they fail.
- [x] 3.2 Implement D2: the `on_crash` hook, `server_service.auto_restart` with the guard and the delay, the start through the same path as the route, the `restart.*` texts in both catalogs, and the note in the controls fragment. Verify 3.1 and the i18n tests pass.
- [x] 3.3 Write failing integration tests for the panel start: a game that ended while the panel was down is started again with the `restart.after_panel` note; a game still running is re-attached and not duplicated; restart off means it stays crashed (scenarios "Machine restarted by Windows Update", "Panel restarted while the game kept running"). Verify they fail; implement D3 in the lifespan; verify they pass.

## 4. Maintenance (`server-maintenance`)

- [x] 4.1 Write failing unit tests for `scheduler.due` and `next_run` with a fake clock:
  - inside, before and after the slot;
  - the 60-minute window;
  - already run today;
  - turned off;
  - a slot at 00:00;
  - the DST skipped and repeated hours.

  Scenarios: "Panel back 20 minutes late", "Panel back hours late", "Two ticks in the same minute", "Maintenance turned off". Verify they fail; implement the pure functions of D4; verify they pass.
- [x] 4.2 Factor the manual backup creation into `server_service.create_backup(inst, cfg, is_auto)` (the existing manual backup tests must keep passing). Write failing unit tests for the prune selection (only `is_auto`, oldest first, beyond `keep_auto_backups`; manual, uploaded and imported never). Scenarios: "Eighth automatic backup", "Keep fewer". Verify they fail; implement D6; verify they pass.
- [x] 4.3 Write failing integration tests for `maintenance.run` with the mock:
  - a running server is stopped cleanly, gets an `is_auto` backup, is running again and is pruned;
  - a stopped server is only backed up;
  - an active job skips it, with the skipped result;
  - a backup failure (read-only backups folder) still restarts the game, with the failed result and reason;
  - `last_maintenance_at` is written before the run.

  Scenarios: "Running game at its maintenance time", "Stopped game", "Job running at the maintenance time", "Backup disk full". Verify they fail.
- [x] 4.4 Implement D5 and the scheduler loop of D4 started in the lifespan, off while `GAMEHUB_UNATTENDED` is `0` (as in the whole test suite), and the `maintenance.*` texts in both catalogs. Verify 4.3, and that a test with the loop enabled and a fake clock runs one due maintenance once.

## 5. Server page (`server-maintenance` "Maintenance settings and results on the server page")

- [x] 5.1 Write failing API tests:
  - the Maintenance card shows the defaults for a new server (scenario "Default for a new server"), the next run and the last result;
  - saving 04:30 and keep 3 stores them and shows the next run at 04:30 (scenario "Change the time");
  - 25:00 or keep 0 answers 422 naming the field in EN and ES and saves nothing (scenario "Invalid values");
  - the automatic restart checkbox saves;
  - the Backups tab marks automatic backups in text and not manual ones (scenario "Automatic backup marked").

  Verify they fail.
- [x] 5.2 Implement D7 and D8: `partials/maintenance.html` with the shared components, the route, the badge, and the texts in both catalogs. Verify 5.1, the i18n, shared-components and no-text-outside-catalog tests pass.
- [x] 5.3 Add the server page with the Maintenance card to the browser phone-width and keyboard-focus tests. Verify they pass in Edge.

## 6. Docs and release notes

- [x] 6.1 Update the docs:
  - `docs/games.md`: stop, automatic restart, maintenance;
  - `docs/backups.md`: automatic backups, retention and disk use;
  - `docs/architecture.md`: the scheduler, clean stop and restart;
  - the hub-core skill: scheduler, `on_crash`, never Ctrl+Break outside `console_signal`;
  - the game-hub-driver skill: `stop_grace_s`.

  Verify `docs-check`.
- [x] 6.2 Add the user-visible effects to `CHANGELOG.md`, including the new defaults for existing servers. Check whether `AGENTS.md` needs a change. Verify `docs-check` and `openspec validate --all --strict`.
- [x] 6.3 Run the full pytest suite with `--cov` and the Pester suite. Verify all pass and coverage meets the ratchet.

## Workflow follow-up

- The owner checks on the real server whether Enshrouded, Windrose and Conan close by themselves on Stop (the run log says "closed by itself" or "ended by force"), and tells whether a game's grace period should change.
- Archive after CI passes. Tick any task verified by CI in the archive PR.
