# Tasks

## 1. Environment for the game's process (D2)

- [x] 1.1 Write the failing tests:
  - in `core/launcher.py` and `core/game_process.py`, a real child Python process launched with
    `env={"GAME_SECRET": "abc123"}` writes its environment to a file. It sees `GAME_SECRET` and the
    launcher's environment, both through the direct path and the WMI path;
  - the WMI launch file is gone afterwards;
  - without `env`, the child inherits the environment unchanged;
  - invalid names or values are a launch error.

  Scenarios: "Variables reach the game", "Launched through Windows (WMI)", "Games without
  variables".
- [x] 1.2 Add `env` to the launch spec and merge it in the launcher, and verify the tests of 1.1
  pass.
- [x] 1.3 Write the failing test in `tests/integration/test_game_runs.py`: a driver whose
  `get_start_environment` gives `GAME_SECRET=abc123` starts a game that sees it, the run log has
  `GAME_SECRET` but not `abc123`, and an invalid environment is a launch failure. Scenario: "Values
  are never logged".
- [x] 1.4 Add `get_start_environment` to `GameDriver` (default `{}`), call it in `game_runs.start`,
  and log the names only. Verify the tests of 1.3 and the existing `test_game_runs.py` pass.
- [x] 1.5 Write the failing tests:
  - the launcher deletes a WMI spec file as soon as it has read it;
  - `reconcile` removes `launch-*.json` files left in the run log folders.

  Then implement both, and verify the tests pass. Scenario: "Launched through Windows (WMI)".
- [x] 1.6 Write the failing tests:
  - migration 0008 adds `server_runtime.run_env` and its downgrade drops it
    (`test_database_migrations.py`);
  - a start with an environment stores it as the run's environment;
  - stopping or crashing clears it.

  Then add the migration, bump `SCHEMA_HEAD` to "0008", store and clear `run_env` in `game_runs`,
  and verify the tests and the existing migration tests pass. Requirement: "Environment variables a
  driver gives reach the game".

## 2. The game's own close request (D3)

- [x] 2.1 Write the failing integration tests in `tests/integration/test_graceful_stop.py`, with the
  mock game (`--on-break save|ignore`) and a fake driver whose `request_close` is controlled by the
  test:
  - accepted, and the game exits: no Ctrl+Break, and the log says "own way" and "closed by itself";
  - returning False or raising: Ctrl+Break follows, and the log says it was not accepted;
  - accepted, but the game stays: ended by force at the grace period;
  - a 3 s request with a 5 s grace and a game that never exits: forced at about 5 s from the stop,
    not 8;
  - the request receives the environment the game was started with;
  - a driver with no request of its own (base class, `None`): Ctrl+Break, as today.

  Scenarios: "Game with its own close request", "Its own close request fails", "Its own request
  accepted but the game stays", "The grace period counts from the start of the stop".
- [x] 2.2 Add `request_close` to `GameDriver` (returns `None`) and keep the run's close request on
  `_Run`. Make `_stop_watched` use it, with the grace period counted from the start of the stop.
  Verify the tests of 2.1 and the existing stop, restart, maintenance and reconcile tests pass.
- [x] 2.3 Write the failing tests in `tests/integration/test_reconcile.py`:
  - a game started before a panel restart and then stopped is asked with the stored environment;
  - a server left stopping whose request is no longer accepted gets no Ctrl+Break, and is ended by
    force only after the grace period.

  Scenarios: "Stopped after a panel restart", "Panel restarted in the middle of a stop". Implement
  it in `reattach`, and verify the tests pass.

## 3. Bellwright driver: start, environment and settings (D1, D4, D5)

- [x] 3.1 Write the failing tests in `tests/unit/test_bellwright_driver.py`:
  - the start command: defaults, Max players (whole numbers only), empty name or world, ports,
    values that try to add arguments or quotes, a missing binary, and the log path;
  - the contract (`test_driver_contract.py`, `test_driver_prerequisites.py`), and `stop_grace_s`
    being 120;
  - the environment: a free port on 127.0.0.1, a 64-character secret, both new at every start; the
    password only when set; none of them in the command.

  Scenarios: "Start command", "Player limit set", "Player limit that is not a whole number", "Server
  program missing", "Console shows the game's log", "Password and admin connection in the
  environment", "No join password", "Fresh values at every start", "Grace period".
- [x] 3.2 Complete `drivers/bellwright.py`: attributes, schema, `get_start_command`,
  `get_start_environment` and `get_log_path`. Add the Spanish translations of the driver texts.
  Verify the tests of 3.1, `test_driver_texts.py` and `test_i18n_catalogs.py` pass.
- [x] 3.3 Write the failing API tests:
  - saving World name and Max players, then the start command uses them;
  - an empty password field keeps the saved password;
  - the form shows an empty Max players field, not "None".

  Scenarios: "Saved and used at the next start", "Join password kept when the field is empty",
  "Empty player limit shown empty". Fix the number field's value in
  `templates/server_detail.html`, and verify the tests pass.

## 4. Bellwright's admin connection (D4)

- [x] 4.1 Add `tests/fixtures/bellwright/admin-exchange.json`, with the recorded lines of the real
  server (the hello, the replies to `status`, `saveworld` and `shutdown`, and the unknown-command
  reply), and its README.
- [x] 4.2 Write the failing tests against a fake listener on `127.0.0.1` (a random port, in a thread)
  that replays the fixture:
  - `request_close` sends the secret, then `shutdown`, and returns True on `ok`;
  - it returns False on a closed port, a bad hello, a refusal (`ok: false`), and a run environment
    without the port or secret;
  - it returns True when the command was sent and no answer came, within 10 s;
  - lines over 64 KB are refused.

  Scenarios: "Accepted", "No admin connection", "Refused", "Sent but no answer".
- [x] 4.3 Implement `_admin_command` and `request_close`, and verify the tests of 4.2 pass.

## 5. How to connect and backups (D5)

- [x] 5.1 Write the failing tests:
  - the connection is UDP 7777 "game" and UDP 27265 "ping" and nothing else, and an invalid port
    falls back to its default;
  - a start opens both ports in the firewall for the shipping binary, through the firewall fake;
  - the backup holds the three save files;
  - a restore of a loose `Valley_auto.sav` places it in the saves folder;
  - `notes.txt` gives an empty plan.

  Scenarios: "Default ports", "Invalid port value", "Backup contents", "A world brought from
  single-player", "Other loose files".
- [x] 5.2 Implement `get_connection`, `get_backup_paths` and `restore_fallback_path`, and verify the
  tests of 5.1 pass.

## 6. Docs and changelog

- [x] 6.1 Update the docs, and verify docs-check passes:
  - `docs/games.md`:
    - the table and connection rows;
    - a "Bellwright" section covering the steps to add it, the fields, why Stop uses the admin
      connection, the server code in the log, the password limitation, backups, bringing a
      single-player world (file `<World name>_auto.sav`) and Server Core;
    - the tags;
  - `README.md` (table and diagram) and `THIRD_PARTY_NOTICES.md`.
- [x] 6.2 Document the two hooks, and verify docs-check passes:
  - `docs/adding-drivers.md`: the hooks table, the Stop section and the reference list;
  - `docs/architecture.md`: its Stop paragraph;
  - `.claude/skills/game-hub-driver/SKILL.md`: secrets in the environment, never the command line;
    rule 9 (own close request); the contract table; the reference list;
  - the "Stopping a game" row of `.claude/skills/hub-core/SKILL.md`;
  - the `stop_grace_s` comment in `drivers/base.py`.
- [x] 6.3 Add the user-visible entry to `CHANGELOG.md` under Unreleased, and verify docs-check
  passes.

## 7. Verification

- [x] 7.1 Run the driver against the real installation, in the scratch folder at a path with a space
  and "ñ":
  - build the command and the environment from a saved configuration (name with a space, a comma, a
    quote and "ñ"; world; Max players 6; ports 17850/27265; a password);
  - launch with `core.game_process.launch(..., env=...)`;
  - check in the log the name, the world, the ports, `max_players: 6` through `status`, the admin
    listener, and that the save lands in `Bellwright/Saved/SaveGames`;
  - search the whole game log and the console log for the secret and the password (they must not
    appear);
  - stop with `request_close` and check "world saved" and exit code 0.

  Record it in the pull request, then delete the scratch installation.
- [ ] 7.2 Run locally the tests of the code changed in groups 1-5, then check that CI passes on the
  pull request: the full pytest suite with `--cov`, Pester and installer-e2e (if it applies).
  `openspec validate --all --strict` and docs-check pass.

## Workflow follow-up

- After the owner's squash merge: archive the change (sync `bellwright-server` and the
  `server-lifecycle` delta), tick 7.2 in that pull request, and publish the version if the owner
  asks.
- The owner checks with players:
  - the join password is asked;
  - Stop keeps the world's progress;
  - the server shows in the browser with its ping.
