# Tasks

## 1. The build on Steam (`game-updates` "The panel checks each Steam game for an update")

- [x] 1.1 Download the official SteamCMD into the scratchpad (never the repository) and record `+login anonymous +app_info_update 1 +app_info_print 2278520 +quit`, and the same for an app ID that does not exist. Store them trimmed in `tests/fixtures/steamcmd/` with a note of when and how they were recorded. Extend `tests/fakes/fake_steamcmd.py` and `cases.json` so a scenario can answer `+app_info_print` with a recorded file and an exit code.
- [x] 1.2 Write failing unit tests:
  - `game_updates.parse_build` gives the public branch's build from the recorded output;
  - the unknown app's output, an output without `branches`/`public`, and a non-number build raise `CheckFailed` with the last lines;
  - `read_manifest` gives `build_id` from the recorded manifests;
  - pending is only `latest > installed`.

  Verify they fail; implement; verify they pass.
- [x] 1.3 Write failing integration tests with the fake SteamCMD:
  - `fetch_build` runs exactly the D1 arguments and returns the build;
  - a non-zero exit is a `CheckFailed`;
  - a hung session is ended by the stall guard;
  - the session's lines go to `data/jobs/game-check-<server>.log`.

  Verify they fail; implement (on the runner of `steamcmd_job`); verify they pass, and that the existing install job tests still pass.

## 2. Storage

- [x] 2.1 Write the failing migration test for `0007` (the columns, `auto_update_game = 1` for existing and new servers, records kept, `.bak`). Verify it fails; add the migration, the schema, the settings allowed by `update_instance_settings_sync`, (new servers get `auto_update_game = 1` from the column default); verify it passes.

## 3. The check (`game-updates`)

- [x] 3.1 Write failing tests for `game_updates.check(server)` and `check_one_due(now, ...)` with a fake clock:
  - a newer build is pending (scenario "Newer build on Steam");
  - the same build is up to date (scenario "Up to date");
  - a server with a job, any active job, a non-Steam server or one not installed is not checked (scenario "Install running");
  - at most one server per tick;
  - due after 24 h;
  - a failure stores the reason and keeps no pending update (scenario "Steam not reachable");
  - SteamCMD not detected is recorded.

  Verify they fail; implement, including the scheduler tick call; verify they pass.
- [x] 3.2 Write failing API tests in EN and ES:
  - the server page shows pending (both builds), up to date (with time) or failed (with reason);
  - the dashboard card shows only pending (scenario "Notice on the dashboard and the server page");
  - Check now runs the check and answers the new status, or 409 while a job runs;
  - after an update job changes the manifest's build, the notice is gone (scenario "Updated by hand").

  Verify they fail; implement D3 (view, routes, templates, texts); verify they pass with the i18n, shared-components and no-text-outside-catalog tests.

## 4. Disk space (`disk-space`)

- [x] 4.1 Write failing unit tests for `core/disk.py` with an injected usage function:
  - the drives of the three folders, merged by drive, with their uses;
  - the nearest existing parent of a folder not created yet;
  - low below 10 GB or below 10 % and not otherwise.

  Verify they fail; implement; move `nearest_existing` from `routers/settings` and keep the Settings tests passing.
- [x] 4.2 Write failing tests:
  - Install / Update with less than 2 GB free is refused and starts no job (scenario "Games drive full");
  - the dashboard and the System page show the warning, naming each drive once with its uses and free space, in EN and ES (scenarios "Backups drive almost full", "Enough space").

  Verify they fail; implement D6; verify they pass.

## 5. The maintenance (`server-maintenance`, `game-updates` "The maintenance can install game updates")

- [x] 5.1 Write failing integration tests for `maintenance.run` with the mock game and the fake SteamCMD:
  - a running server with a pending update and the setting on is stopped, backed up, updated by an `update` job that succeeds, running again, with `done_updated` and both builds (scenario "Pending game update");
  - the setting off backs up and restarts without an update job, and the notice stays (scenario "Turned off");
  - a failing update job still restarts the game, with `update_failed` and the reason (scenario "Game update fails");
  - a backup that fails leaves no update installed and restarts the game, with `backup_failed` (scenario "Backup fails before an update");
  - an update refused for lack of space (under 2 GB) restarts the game with `update_failed` and that reason;
  - a failed fresh check does not stop the maintenance;
  - no update without that maintenance's backup.

  Verify they fail; implement D4; verify they pass with the existing maintenance tests.
- [x] 5.2 Write failing API tests: the Maintenance card shows the game updates setting only for Steam servers, saves it, and new Steam servers have it on (scenarios "Default for a new server", "Game updates setting"); the new results render in EN and ES. Verify they fail; implement D5 and the texts; verify they pass.

## 6. The deploy tool (`deploy-tool` "Updating says running games keep running")

- [x] 6.1 Write a failing Pester test that the update warning with running games says they keep running and does not ask to stop them. Verify it fails; change `Invoke-InstallOrUpdate`; verify it passes with PSScriptAnalyzer and the ASCII check.

## 7. Docs and release notes

- [x] 7.1 Update the docs and the skill:
  - `docs/games.md`: game updates, the notice, the maintenance setting;
  - `docs/deploy.md`: running games keep running when updating;
  - `docs/architecture.md`: game update check, disk space;
  - the hub-core skill: the daily SteamCMD run, at most one per tick, never while any job runs; disk checks go through `core/disk.py`.

  Verify `docs-check`.
- [x] 7.2 Add the user-visible effects to `CHANGELOG.md` under Unreleased. Check whether `AGENTS.md` needs a change. Verify `docs-check` and `openspec validate --all --strict`.
- [x] 7.3 Run the full pytest suite with `--cov` and the Pester suite. Verify all pass and coverage meets the ratchet.

## Workflow follow-up

- Archive after CI passes. Tick any task verified by CI in the archive PR.
- After the merge, publish it as 1.1.0 (docs/releasing.md) if the owner wants it on the server, and check there that Enshrouded's page shows its build status after a day.
