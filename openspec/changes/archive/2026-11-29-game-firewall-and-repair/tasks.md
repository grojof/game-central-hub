# Tasks

## 1. Firewall module (`game-firewall`)

- [x] 1.1 Check the `netsh` command of D1 for real on this machine as Administrator, if the session is elevated:
  - add a rule with a program path that contains a space and two UDP ports;
  - read it back with `netsh advfirewall firewall show rule name=... verbose`;
  - delete it;
  - confirm that delete answers 1 when nothing matches.

  Record the result in design.md Risks. If the session is not elevated, say so and rely on task 8.1.
- [x] 1.2 Write failing pytest `tests/unit/test_firewall.py` with a fake runner:
  - the rule names;
  - the exact add arguments (`dir=in action=allow enable=yes profile=any program=... protocol=... localport=a,b`);
  - grouping by protocol, deduplicated and sorted;
  - delete-then-add on every `ensure`;
  - a delete answering 1 is not a failure;
  - a failing add, or an exception, gives `failed` with the ports;
  - `remove` deletes both protocols and reports failure;
  - program resolution: absolute, relative to the install folder, on the PATH, missing.

  Add the autouse fixture that fails any test reaching the real runner, and a recording `firewall` fixture. Scenarios: "Game with two UDP ports", "Ports of two protocols", "Port changed between two starts", "Another program's rule", "Executable not found". Verify it fails.
- [x] 1.3 Implement `core/firewall.py` (D1, D2). Verify 1.2 passes, and that no other test reaches the real runner.

## 2. Starting, deleting and the notice

- [x] 2.1 Write the failing migration test for `0005` (`server_runtime.notice`, nullable, kept across the upgrade, with the `.bak` copy) in the pattern of `0004`. Verify it fails; add the migration and the column in `core/db_schema.py`; verify it passes.
- [x] 2.2 Write failing integration tests for `game_runs.start`:
  - the rules are ensured before the launch, with the driver's ports and the resolved executable;
  - a firewall failure still launches the game, writes the failure in the run log and stores the notice;
  - a later successful start clears it;
  - `firewall_enabled=False` makes no runner call and clears the notice;
  - Windrose gets no add call (only the removal of rules it no longer needs);
  - Enshrouded's `pre_start` makes no call.

  Scenarios: "Game with two UDP ports", "Game that declares no ports", "Rule cannot be created", "Later start succeeds", "Rule removed by hand", "Turned off". Verify they fail.
- [x] 2.3 Implement D3: add the `firewall_enabled` parameter, the call order, the notice in `server_runtime`, and the route passing `app.manage_firewall`. Remove `_ensure_firewall_rule` and the firewall part of `pre_start` from `drivers/enshrouded.py`. Verify 2.2 and the existing game run and driver tests pass.
- [x] 2.4 Write failing API tests for delete: the rules are removed; a removal failure still deletes the server and logs which rules; with management off, nothing is called (scenarios "Delete a server", "Removal fails", "Turned off"). Verify they fail; implement; verify they pass.

## 3. Notice, setting and connect block (UI)

- [x] 3.1 Write failing API tests:
  - the controls fragment shows the firewall notice, with the ports, an icon and text, in EN and ES, and no longer after a success;
  - Settings → Network shows the firewall checkbox on by default, and `POST /settings/firewall` saves `app.manage_firewall` and swaps the card with a saved message;
  - the connect block says the panel does not open the ports when management is off.

  Scenarios: "Rule cannot be created", "Later start succeeds", "Default", "Turned off". Verify they fail.
- [x] 3.2 Implement D4 and D5: the template changes, the route, and `firewall.*`, `settings.network.firewall*` and `connect.firewall.off` in both catalogs. Verify 3.1, the i18n tests, the shared-components test and the no-text-outside-catalog test pass.

## 4. Ports field and the generic driver (`server-connection`)

- [x] 4.1 Write failing unit tests for `drivers/base.parse_ports`:
  - valid lists in any case and spacing;
  - normalised output;
  - out-of-range numbers, unknown protocols and junk refused;
  - empty gives no ports.

  Write failing API tests: saving a generic server with `UDP 70000, SCTP 5` answers 422 naming the field, in both languages, and saves nothing; a valid value is stored normalised; the generic connection lists the ports; an empty field stays unknown with the new advice. Scenarios: "Invalid ports", "Generic server with ports", "Unknown connection". Verify they fail.
- [x] 4.2 Implement D6: the field type in `drivers/base.py`, the validation and form rendering in `routers/servers.py` and the config template, the generic driver's `ports` field with its texts (`core/driver_texts` keys in both catalogs), its `get_connection`, and the updated `connect.unknown`. Verify 4.1, `test_driver_texts` and the existing connection tests pass.

## 5. Repair (`game-install-jobs`)

- [x] 5.1 Write failing tests:
  - API: the server page of an installed Steam game has `#btn-repair`, and a generic server's page has none; `POST /servers/{id}/install` with `kind=repair` from the page creates a repair job, and is refused with 409 while the game runs.
  - Browser (Edge): the button is disabled while running and enabled when stopped; confirming starts a repair job whose progress shows; cancelling creates none.

  Scenarios: "Repair an installed game", "Repair while the game runs", "Repair not offered", "Cancel the confirmation". Verify they fail.
- [x] 5.2 Implement D7: the button, `confirmRepair()`, `refreshActionBtns`, the icon (check whether `wrench` is in the pinned Lucide set; otherwise `rotate-cw`), `js.repair.confirm`, and the reworded repair advice in both catalogs. Verify 5.1, the i18n tests and the accessibility browser tests pass.

## 6. `manage.py`, deploy hint and installer clean-up

- [x] 6.1 Write failing `tests/cli` assertions:
  - the English sentences of `manage.py` (unknown server, missing password variable, SteamCMD install, created server, a running game refused, the restore result);
  - the machine lines (`ID=`, `|` rows, `ERROR:`) unchanged.

  Verify they fail; translate `manage.py` (D9); verify they pass, as do the existing deploy Pester tests that parse those lines.
- [x] 6.2 Write failing Pester tests:
  - `Remove-LegacyGameFirewallRule` removes only `GameHub Enshrouded UDP *` rules (mocked `Get-NetFirewallRule` and `Remove-NetFirewallRule`) and only warns on failure;
  - the main flow calls it in the switch phase;
  - the deploy tool's firewall hint has the new wording.

  Scenarios: "Update over a server with an old rule", "No old rule". Add `Get-NetFirewallRule` to the barrier. Verify they fail; implement (D8, D9); verify the Pester suite, PSScriptAnalyzer and the ASCII check pass.

## 7. Driver template and skills

- [x] 7.1 Write a failing `tests/unit/test_driver_template.py` that imports `.claude/skills/game-hub-driver/assets/driver_template.py` as a module and checks:
  - its driver passes the same checks as `tests/unit/test_driver_contract.py` (`server_executable` relative, `requires`);
  - its `prerequisites` exist in the manifest;
  - its `get_connection` returns ports.

  Verify it fails; update the template (D10); verify it passes.
- [x] 7.2 Update the game-hub-driver skill (drivers declare ports and never open the firewall) and the hub-core skill (`core/firewall.py`: the only place `netsh` runs, the test barrier). Verify `docs-check`.

## 8. Real check, docs and release notes

- [x] 8.1 Extend `tests/e2e/Test-InstallerE2E.ps1`:
  - give the e2e generic server the Ports `UDP 27999`;
  - after it starts, assert the rule `Game Central Hub - server <id> (UDP)` exists with the program `<root>\python\python.exe` and local port 27999;
  - after deleting the server, assert the rule is gone.

  Verify on the pull request that `installer-e2e` passes.
- [x] 8.2 Update the docs:
  - `docs/games.md`: How players connect, now done by the panel for every game with ports; Repair; the firewall notice;
  - `docs/configuration.md`: `app.manage_firewall` and the setting;
  - `docs/deploy.md`: the hint and the menu text;
  - `docs/adding-drivers.md`: ports drive the firewall; the `ports` field type;
  - `docs/architecture.md`: `core/firewall.py`.

  Verify `docs-check`.
- [x] 8.3 Add the user-visible effects to `CHANGELOG.md` (firewall for every game, the setting, the Enshrouded rules replaced, Repair, generic Ports, `manage.py` in English). Check whether `AGENTS.md` needs a change. Verify `docs-check` and `openspec validate --all --strict`.
- [x] 8.4 Run the full pytest suite with `--cov` and the Pester suite; `pip-audit` only if the locks changed. Verify all pass and coverage meets the ratchet.

## Workflow follow-up

- Tick 8.1 in the archive pull request, not in a push to the code pull request (memory: no CI re-run for ticks).
- The owner checks on the production server that players reach Conan Exiles Enhanced or a generic server without opening ports by hand.
