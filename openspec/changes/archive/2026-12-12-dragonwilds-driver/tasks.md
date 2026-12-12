# Tasks

## 1. Driver skeleton and contract

- [x] 1.1 Add `tests/fixtures/dragonwilds/DedicatedServer.ini`: the file the real server generated on
  its first start, byte for byte (CRLF, `;METADATA` line, generated names, empty `OwnerId`). Add its
  entry to the fixtures index if `tests/unit/test_fixtures.py` requires one, and verify that test
  passes.
- [x] 1.2 Write the failing tests:
  - the contract tests (`test_driver_contract.py`, `test_driver_prerequisites.py`,
    `test_driver_texts.py`) pick up a `dragonwilds` driver: app 4019830, the shipping binary as
    `server_executable`, and the prerequisites `vc_runtime`, `app_compat`, `media_foundation` and
    `dsound`;
  - the log path is `RSDragonwilds/Saved/Logs/RSDragonwilds.log`;
  - `stop_grace_s` is 60.

  Scenarios: "Console shows the game's log", "Waiting time". See them fail because the driver does
  not exist.
- [x] 1.3 Create `drivers/dragonwilds.py`: class attributes, `get_log_path`, the config schema (D7),
  and English ASCII texts. Add the Spanish translations of the driver texts to `locales/es.toml`,
  and verify the tests of 1.2 pass.

## 2. Settings file (D3)

- [x] 2.1 Write the failing tests in `tests/unit/test_dragonwilds_driver.py`:
  - read the fixture;
  - save a new server name and keep `ServerGuid`, `bAllowSendingCrashDumps` and the `;METADATA`
    line byte for byte, with CRLF;
  - create the file and its section when missing;
  - read a UTF-16 file with a BOM;
  - write UTF-8 without a BOM, keeping "ñ";
  - strip line breaks from values;
  - an undecodable file: reading it returns `{}`, and saving it is refused with
    `game.config.unreadable` and leaves the bytes unchanged.

  Scenarios: "Read the file the game wrote", "Save keeps what the panel does not manage", "First save
  creates the file", "Unreadable file".
- [x] 2.2 Implement `read_config_file` and `write_config_file` with the line-based editor, and verify
  the tests of 2.1 pass.
- [x] 2.3 Add an API test: saving the configuration form with platform `Steam` is refused with
  `server.config.invalid_choice`, which already works for select fields. Verify it passes. Scenario:
  "Platform outside the list".

## 3. Start command, Owner ID and admin password (D1, D4)

- [x] 3.1 Write the failing tests:
  - the command is the shipping binary with `RSDragonwilds -log -Port=7777 -BeaconPort=8888`, and
    the configured ports when they are set;
  - a missing binary raises `game.not_installed`;
  - no Owner ID in the file or the config raises `game.dragonwilds.owner_missing`;
  - an Owner ID only in the config is written into the file;
  - `AdminPassword` from the config is written into a file that lacks it.

  Scenarios: "Start command", "Ports changed by the operator", "Server program missing", "No Owner
  ID", "Owner ID only in the saved configuration", "Written back before the start".
- [x] 3.2 Implement `get_start_command`. Add `game.dragonwilds.owner_missing` to `locales/en.toml`
  and `locales/es.toml` (what is missing, where the Player ID is, and to enter it in the
  Configuration tab). Verify the tests of 3.1 and `test_i18n_catalogs.py` pass.
- [x] 3.3 Add an integration test through `game_runs` with a faked launcher: starting a server
  without an Owner ID does not launch, and the server's last reason is the missing Owner ID message.
  Verify it passes. Scenario: "No Owner ID".

## 4. Password fields the game strips (D5)

- [x] 4.1 Write the failing API tests on the configuration form:
  - Dragonwilds: with a saved admin password and a game file without one, saving with the field
    empty keeps it;
  - Enshrouded: a password removed from its file by hand is still not brought back (characterises
    today's behaviour).

  Scenarios: "Empty field after the game removed it", "Other games are not affected".
- [x] 4.2 Add `panel_kept_fields` to `GameDriver` (default `()`) and use it in
  `routers/servers.py` `save_config`. Set it to `("AdminPassword",)` in the driver. Verify the tests
  of 4.1 pass.
- [x] 4.3 Document `panel_kept_fields` in the `game-hub-driver` skill (contract table) and in
  `docs/adding-drivers.md`. Verify docs-check passes.

## 5. How to connect (D2)

- [x] 5.1 Write the failing tests in `tests/unit/test_driver_connection.py`:
  - the default ports are UDP 7777 "game" and UDP 8888 "beacon";
  - a saved game port of 70000 is shown as 7777.

  Also one firewall integration test: a start opens both ports for the shipping binary. Scenarios:
  "Default ports", "Invalid port value".
- [x] 5.2 Implement `get_connection`, and verify the tests of 5.1 pass.

## 6. Backups and restore (D6)

- [x] 6.1 Write the failing tests:
  - the backup paths are the saves folder, the settings file and the moderation list;
  - a backup of a synthetic install holds those files;
  - a restore of a ZIP with only `MyWorld.sav` places it in `RSDragonwilds/Saved/SaveGames/`;
  - a ZIP with only `notes.txt` is refused with `backup.restore.nothing_recognised`;
  - a `.sav` inside folders is placed by file name only.

  Scenarios: "Backup contents", "A world brought from single-player", "Other loose files".
- [x] 6.2 Implement `get_backup_paths` and `restore_fallback_path`, and verify the tests of 6.1 pass.

## 7. Docs and changelog

- [x] 7.1 Update `docs/games.md`:
  - the table row and the connection row (players use the server list, both ports to forward);
  - a "RuneScape: Dragonwilds" section covering:
    - where the Player ID is;
    - that the admin password is kept by the panel;
    - the world name and how to bring a single-player world (ZIP of the `.sav`, World name = file
      name);
    - checking after the first session that the world kept its progress after Stop;
    - App Compatibility on Server Core.

  Update the frontmatter tags too. Verify docs-check passes.
- [x] 7.2 Add the user-visible entry to `CHANGELOG.md` under Unreleased, and verify docs-check
  passes.

## 8. Verification

- [x] 8.1 Run the driver against the real installation in the scratch folder:
  - build the command with `get_start_command` from a saved configuration (placeholder Owner ID, an
    admin password, a server name with "ñ", ports 17777/18888);
  - launch it with `core.game_process.launch`;
  - check in the game's log that it listens on 17777 and 18888, loads the configured world and is
    password-protected when a world password is set;
  - stop it with `send_break` and check it closed by itself.

  Record the result in the pull request. Then delete the scratch installation.
- [x] 8.2 Run locally the tests of the code changed in groups 1-6. Then check that CI passes on the
  pull request: the full pytest suite with `--cov`, Pester and installer-e2e. Also check that
  `openspec validate --all --strict` and docs-check pass.

## Workflow follow-up

- After the owner's squash merge: archive the change (sync `dragonwilds-server` into
  `openspec/specs`), and tick 8.2 in the archive pull request.
- The owner checks on a real server, with players, that the world keeps its progress after Stop and
  after the nightly maintenance.
