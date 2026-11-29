# Tasks

## 1. Spike and pinned versions

- [x] 1.1 Spike in the scratchpad (not in the repo): download the embeddable Python 3.14.10 and the pip wheel bundled with it. Check:
  - running pip from its wheel (`python pip-X.whl/pip`);
  - `pip download` and `pip install --target Lib\site-packages --no-index --require-hashes --only-binary=:all:` of `requirements.txt`;
  - the `._pth` of D4 (no `import site`, the AppDir listed);
  - that `run.py` serves `/login` from a copy of the app;
  - `sys.flags`, the user site-packages being off, and no locked package needing a `.pth` file.

  Record the results and timings in design.md Context. Verify: the panel answers on the spike runtime, or the design is updated to the NuGet fallback before going on.
- [x] 1.2 Record the pinned values from the official sources:
  - the SHA256 of the embeddable ZIP;
  - the pip version bundled with 3.14.10, and its wheel's address and SHA256 on files.pythonhosted.org;
  - Visual C++ 14.52.37029.0 at its fixed address, with its SHA256 checked against the winget manifest;
  - DirectX June 2010, with its SHA256;
  - WinSW: the newest 2.x eligible under the 14-day rule on the day of this task (2.14.0 from 2026-12-07, otherwise 2.13.0), with its `WinSW-x64.exe` SHA256 checked against GitHub's digest;
  - the Visual C++ registry key confirmed on this machine.

  Verify: every hash recomputed locally from a fresh download matches.

## 2. Manifest and repository rules (`prerequisites-cache`)

- [x] 2.1 Write failing pytest `tests/unit/test_prerequisites_manifest.py`: schema 1, unique ids, HTTPS on the allowed hosts, a version, a file name without separators or `..`, a 64-hex SHA256, and every `provided_by` known (scenario "Manifest entries are complete"). Verify it fails because `prerequisites.json` does not exist.
- [x] 2.2 Add `prerequisites.json` (D1) with the values of 1.2. Verify 2.1 passes, and that the file is ASCII.
- [x] 2.3 Write failing pytest `tests/unit/test_no_binaries.py` over `git ls-files`: no `.exe`, `.dll`, `.msi`, `.cab`, `.whl`, `.pyd` or `.zip`, and nothing under `setup/redist/` (scenario "Repository contents"). Verify it fails on `setup/redist/COLOCA_AQUI.txt`.
- [x] 2.4 Remove `setup/redist/COLOCA_AQUI.txt` and the `setup/redist` rules from `.gitignore`, keeping `/cache/`. Add `cache` and `prerequisites` to `setup/runtime-exclude.txt`. Verify 2.3 passes, and the existing Package and Installer exclusion tests still pass.

## 3. Verified downloads and cache in the installer

- [x] 3.1 Add `icacls` and `Set-Acl` to the Pester side-effect barrier (`TestHelpers.ps1`); ZIP extraction only writes into the folder a test gives it, so it stays unmocked. Verify the barrier test blocks them.
- [x] 3.2 Write failing Pester tests for `Read-PrerequisiteManifest` and `Get-Prerequisite`:
  - a cache hit with no download;
  - a cached file that no longer matches is deleted and downloaded again;
  - a download that does not match is deleted, not returned, and the error names it;
  - a leftover `.part` file is never used;
  - a file in the package's `prerequisites\` is verified and copied into the cache;
  - a wrong file in the package is ignored;
  - offline, a missing file reports instead of downloading;
  - an id that is not in the manifest is refused.

  Scenarios: "Downloaded file does not match", "Cached file was altered", "Interrupted download", "Second installation", "Package with prerequisites", "Package with a wrong file", "Unlisted file". Verify they fail.
- [x] 3.3 Implement both functions (D2) in `setup/prerequisites.ps1`, a module dot-sourced by `setup-server.ps1` and `deploy.ps1` so both share one implementation (with `Invoke-Python` and `Get-PipFailureMessage` moved there): TLS 1.2, silent progress, `.part` then hash then rename, English messages. Verify 3.2 passes.
- [x] 3.4 Write failing Pester tests for `Get-Wheelhouse`:
  - offline first with `--no-index`;
  - online fallback only when something is missing;
  - offline, the missing names parsed from pip's output;
  - the package's `wheels\` used as a source.

  Scenarios: "Offline with files missing", "Second installation". Verify they fail; implement (D3); verify they pass.
- [x] 3.5 Write failing Pester tests for `Remove-StaleCache`: versions not in the manifest and wheels not in the lock are removed after success; nothing is removed when called after a failure (scenarios "New pinned version", "Installation fails"). Verify they fail; implement; verify they pass.

## 4. Private runtime (`panel-installer`)

- [x] 4.1 Write failing Pester tests for `Get-RuntimeState` and `New-PythonRuntime`:
  - reuse when the build record matches;
  - rebuild when the lock or the Python ZIP hash differs, when `python.exe` or the record is missing, or when the AppDir changed;
  - the exact `python314._pth` contents;
  - a leftover `python.new` deleted first;
  - a failed pip install or import check leaves `python\` untouched and throws a message naming the step;
  - the "exactly the locked set" comparison of `pip list` against the lock.

  Scenarios: "Nothing changed", "Lock changed", "Damaged runtime", "Building the new runtime fails", "Intact locked set". Verify they fail.
- [x] 4.2 Implement them (D4), reusing `Invoke-Python` and `Get-PipFailureMessage`, with the install command switched to the wheelhouse and `--target`. Move the hash, unhashed and missing-package Pester cases to the new command. Verify 4.1 and those cases pass.
- [x] 4.3 Write failing Pester tests for `Switch-PythonRuntime` and `Restore-PythonRuntime`: the renames happen in order; a failure after the swap restores `python.old` (scenario "Failure after stopping the service"). Verify they fail; implement; verify they pass.
- [x] 4.4 Write failing Pester tests for the service definition: the XML executable is `<InstallRoot>\python\python.exe`, with arguments `run.py` and the working directory AppDir. `Initialize-AppConfig` runs with the new runtime. Verify they fail; update `Install-Service` and `Initialize-AppConfig`; verify they pass.
- [x] 4.5 Remove `Get-PythonExe`, `Install-PythonIfNeeded`, `Get-VenvState`, `Initialize-AppVenv` and the three Python parameters, along with their Pester tests. Replace them with a test that the installer never calls `py`, `python` on the PATH or a python.org installer (scenarios "Server without Python", "Python 3.14 already installed"). Verify the Pester suite passes.

## 5. System prerequisites in the installer

- [x] 5.1 Write failing Pester tests for `Get-VcRuntimeVersion` and `Install-VcRuntimeIfNeeded`, with the registry mocked:
  - missing, older, the same and newer versions;
  - exit codes 0, 3010 and 1641 (a restart is recorded), 1638 (counts as present) and any other code (a warning that names it, and the installation goes on);
  - no download when present.

  Scenarios: "Same or newer version installed", "Older version installed", "Restart requested", "Visual C++ installer fails". Verify they fail; implement (D5); verify they pass.
- [x] 5.2 Write failing Pester tests for DirectX: skipped when its DLLs are present; otherwise the pinned offline package is extracted and run; no file is ever copied into `System32`, even when one is still missing. Verify they fail; rework `Install-DirectXIfNeeded` (D6); verify they pass.
- [x] 5.3 (After 9.1 and 9.2.) Write failing pytest for a new `manage.py prerequisites` command: one line per game prerequisite with its state, the games that need it and, when not present, what to do, in English; exit code 0 even when something is missing. Write failing Pester tests for `Write-GamePrerequisiteReport`: it runs `manage.py prerequisites` with the new runtime and prints its lines; if the command fails, it says to open the System page and the installation does not fail. A `dsound.dll` copy already in `System32` is never touched. Scenarios: "dsound.dll missing on Server Core", "Copy left by an earlier installer", "Everything present". Verify they fail; implement both; verify they pass.
- [x] 5.4 Write failing Pester tests for WinSW: a `tools\WinSW.exe` or `tools\<service>.exe` that does not match is replaced by the verified pinned copy; a matching one is not downloaded (scenarios "Old or unknown wrapper on the server", "Wrapper already correct"). Verify they fail; rework `Install-WinSW`; verify they pass.

## 6. Installation folder permissions

- [x] 6.1 Write failing Pester tests for `Set-InstallRootAccess`:
  - the guard refuses a drive root, `%WINDIR%`, `%ProgramFiles%`, `%ProgramFiles(x86)%`, `%ProgramData%`, `%SystemDrive%\Users`, and folders inside them, before calling `icacls`;
  - it is skipped when `Get-Acl` already shows exactly Administrators and SYSTEM, protected;
  - otherwise the three `icacls` calls of D8 use `*S-1-5-32-544` and `*S-1-5-18`, never group names.

  Scenarios: "Installation folder that is not dedicated to the panel", "Windows in another language", "Existing installation with inherited permissions". Verify they fail; implement; verify they pass.

## 7. Installer flow and messages

- [x] 7.1 Write failing Pester tests for `Invoke-ServerSetup`, with every step mocked:
  - the phase order of D9;
  - a failure while acquiring files (one error listing every missing file) or while building the runtime leaves `Stop-Service` uncalled and the application uncopied;
  - offline makes no download call;
  - a failure in the switch phase swaps the runtime back and starts the service;
  - success removes `app\.venv`, `python.old` and the stale cache, and prints the game prerequisite report and the "system Python no longer used" note when one exists.

  Scenarios: "Download fails during an update", "Offline with everything available", "Offline with files missing", "Failure after stopping the service", "Old virtual environment removed", "Old virtual environment kept on failure", "Update from a version that used the system Python". Verify they fail.
- [x] 7.2 Restructure `Invoke-ServerSetup` into the phases of D9 and add `-Offline`. `.venv` stays in `KeepInApplication`, so the copy never removes it, and the finish phase removes it once the service runs on the new runtime: until then the old service definition may still point at it. Verify 7.1 and the existing `Copy-Application` tests pass.
- [x] 7.3 Translate every remaining message of `setup-server.ps1` into English (D11), keeping its meaning and the "what happened + what to do" shape, and update the Pester assertions that match text. Verify the Pester suite, PSScriptAnalyzer and the ASCII check pass.

## 8. Deploy tool (`deploy-tool`, `prerequisites-cache`)

- [x] 8.1 Write failing Pester tests for `Invoke-Manage`'s choice of interpreter: the private runtime when present; `app\.venv` otherwise; neither means "not installed" and nothing runs (scenarios "Running a command after the update", "Server still on the old layout", "Panel not installed"). Verify they fail; implement; verify they pass.
- [x] 8.2 Write failing Pester tests for `Update-LocalCache` on the PC:
  - an empty cache downloads and verifies every file;
  - a full cache downloads nothing;
  - the wheels are fetched with the embeddable Python and the `--platform win_amd64 --python-version 3.14 --implementation cp --abi cp314` flags;
  - a failed download stops with the file's name.

  Scenarios: "Preparing a package for a server without internet", "Cache on the PC already filled", "Download fails on the PC". Verify they fail; implement (D10); verify they pass.
- [x] 8.3 Write failing Pester tests for the package:
  - with prerequisites, only what the server's cache lacks goes under `prerequisites\`, from a mocked server listing;
  - without them, no prerequisite or wheel is included;
  - `setup\redist` and `cache\` are never packaged;
  - `prerequisites.json` is always included.

  Scenarios: "Server already has part of them", "Prerequisites not requested", "Files left in the old redist folder", "Package contents". Verify they fail; update `New-DeployPackage` and the install-or-update action; verify they pass.
- [x] 8.4 Translate every message of `deploy.ps1` and `deploy.bat` into English (D11), and update the Pester assertions that match text. Verify the Pester suite, PSScriptAnalyzer and the ASCII check pass.

## 9. Prerequisites in the panel (`panel-ui`)

- [x] 9.1 Write failing pytest `tests/unit/test_prerequisites.py` for `core/prerequisites.py`:
  - `system_files` present and missing, with a temporary `System32`;
  - `vc_runtime_min` missing, older (outdated, with both versions), the same and newer, with a fake registry reader;
  - the manifest read from the application folder;
  - no network access and no subprocess.

  Verify it fails; implement (D7); verify it passes.
- [x] 9.2 Write a failing pytest `tests/unit/test_driver_prerequisites.py`: every id a driver declares exists in the manifest, and Windrose declares the five of D7. Verify it fails; add `prerequisites` to `GameDriver` and to the drivers; verify it passes.
- [x] 9.3 Write failing API tests `tests/api/test_system_page.py`:
  - every prerequisite is listed present;
  - `dsound.dll` missing shows "needed by Windrose" and the advice;
  - outdated Visual C++ shows both versions and says to run the installer;
  - a file added between two requests turns the entry present;
  - the page in English and in Spanish has every name, state and advice;
  - state is shown as text, not only colour.

  Scenarios: "Everything present", "dsound.dll missing", "Old Visual C++ runtime", "Fixed without reinstalling", "Both languages". Verify they fail.
- [x] 9.4 Add the "Prerequisites for games" card to `templates/system.html` with the shared components, wire it in `routers/system.py`, and add the `system.prereq.*` texts to both catalogs. Verify 9.3, the i18n key tests and the design-system component test pass.
- [x] 9.5 Add the System page with a missing prerequisite to the browser accessibility and phone-width tests. Verify they pass in Edge.

## 10. Real installation check and docs

- [ ] 10.1 Update `installer-e2e`:
  - remove the `actions/setup-python` step;
  - add `prerequisites.json` to the path filter;
  - add an offline update run after the online ones;
  - assert the service executable path, the `._pth` contents, no `.venv`, exactly Administrators and SYSTEM in the ACL, the cache holding each manifest file, and no download logged by the offline run.

  Verify on the pull request that `installer-e2e` passes.
- [x] 10.2 Update the docs:
  - `docs/setup-production.md`: requirements, steps, options, paths, offline, permissions, the removed parameters;
  - `docs/deploy.md`: including prerequisites, and paths;
  - `docs/games.md`: Windrose and DLLs, no copy, the System page;
  - `docs/configuration.md` and `manage.py`'s docstring: the runtime path;
  - `docs/dependencies.md`: the wheelhouse, and how to bump a prerequisite in the manifest;
  - `docs/architecture.md`, the `hub-core` and `game-hub-driver` skills (driver `prerequisites`), `docs/adding-drivers.md`, `THIRD_PARTY_NOTICES.md`, `README.md`.

  Verify `docs-check` passes.
- [x] 10.3 Add the user-visible effects to `CHANGELOG.md`, including the removed installer parameters and the first-update notes (ACL pass, `.venv` removed, system Python left). Check whether `AGENTS.md` needs a change. Verify `docs-check` and `openspec validate --all --strict` pass.
- [x] 10.4 Run the full pytest suite with `--cov`, the Pester suite and `pip-audit`. Verify all pass and coverage meets the ratchet.

## Workflow follow-up

- The owner checks on a clean Server Core VM whether `dsound.dll` is present after App Compatibility and Media Foundation; the result goes into `docs/games.md` and, if needed, the advice text.
- The owner updates the production server with the deploy tool and checks the System page.
- Archive after CI (including `installer-e2e`) and docs-check pass.
