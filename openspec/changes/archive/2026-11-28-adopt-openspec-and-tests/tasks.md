# Tasks

## 1. Environment and scaffolding

- [x] 1.1 Install Python 3.14.10 on the development machine and recreate `.venv` with it (design D7); verify `.venv\Scripts\python.exe --version` prints `Python 3.14.10`.
- [x] 1.2 Create `.python-version` and `pyproject.toml` with `requires-python = ">=3.14,<3.15"`, pytest (`testpaths`, `--strict-markers`, `--strict-config`, markers `integration` and `windows`, `filterwarnings = error`) and coverage (D3, D7); verify `pytest --collect-only` finishes with no errors or configuration warnings. (The `windows` marker was dropped later, when development and CI became Windows only.)
- [x] 1.3 Create `requirements.in` (the direct dependencies with change 0's patched set: `python-multipart` 0.0.34, no `apscheduler`, plus lower bounds `starlette>=1.10.0`, `anyio>=4.16.0`, `idna>=3.20`) and `requirements-dev.in` (pytest, httpx2, pytest-cov, pip-audit, uv) and generate `requirements.txt` and `requirements-dev.txt` with `uv pip compile --universal --generate-hashes --python-version 3.14` (D6); verify in a clean venv that `pip install --require-hashes --only-binary=:all: -r requirements-dev.txt` and `pip check` succeed. (Later re-locked for Windows x64 only with `--python-platform x86_64-pc-windows-msvc`; verified again in a clean venv with `pip check` and `pip-audit`.)
- [x] 1.4 Create `tests/` (unit, api, cli, integration, ps), `tests/conftest.py` with the fixtures `config_file` (temporary YAML with temporary paths, exported as `GAMEHUB_CONFIG`), `db` and `reset_runtime`, a session guard that fails the run if the repository `config.yaml` changes, and `tests/helpers.py` with `wait_until` (D2, D3); verify with unit tests of `wait_until` (returns as soon as the condition holds, raises on timeout without sleeping the full timeout first) and of `config_file`, and that task 1.2's `pytest --collect-only` now runs with no errors or warnings. The app fixtures (`app_client`, `logged_in_client`) depend on `GAMEHUB_CONFIG` and are added in 2.4.

## 2. Single configuration (`panel-config`)

- [x] 2.1 Write the failing unit tests for resolution, loading and saving (scenarios "No environment variable", "Environment variable set", "File does not exist", "Invalid YAML", "Content is not a mapping", "Write failure", "No leftover temporary files", "Foreign keys preserved"); verify they fail because `core/config.py` does not exist.
- [x] 2.2 Implement `core/config.py` (D1) with atomic writes; verify the tests from 2.1 pass.
- [x] 2.3 Write the failing API/CLI tests: the settings page and SteamCMD path persistence (with `install_steamcmd` faked) write to the injected file and not to the repository's; `manage.py secure` writes to the injected file; the launcher takes host and port from the injected file; startup logs the path in use; startup with a missing or invalid configuration exits non-zero with a message naming the path; the settings page shows an error, not a success message, when the write fails (scenarios of "Every component uses the same configuration", "The log names the file in use", "Startup with a missing or invalid configuration" and "Write failure"); verify they fail.
- [x] 2.4 Wire `main.py`, `run.py`, `manage.py`, `routers/settings.py` and `routers/dashboard.py` to `core/config.py`, add the settings-page error message and the `app_client` / `logged_in_client` fixtures; verify the tests from 2.3 pass and that `/login` returns 200 using only temporary files.
- [x] 2.5 Replace `datetime.utcnow` in `core/process_manager.py` to satisfy `filterwarnings = error` (D3); verify the whole suite passes with no warnings.
- [x] 2.6 Document `GAMEHUB_CONFIG`, the startup messages and atomic writes in `docs/configuration.md` and in the `hub-core` skill; verify `docs-check` passes.

## 3. Python characterization tests

- [x] 3.1 Tests for `core/backup_manager` (D4): direct restore, extra root folder, loose files through the driver, duplicate refusal, zip-slip protection, ZIP with nothing recognisable, `.part` removed after a failure, empty folder on import; verify they pass on the current code.
- [x] 3.2 Tests for driver config I/O: Enshrouded (keeps unknown keys, only touches groups that get a password, player limit, refuses corrupt JSON, `post_restore` resets a foreign IP, `pre_restore` only moves the save when the backup has one, `saveDirectory` guard), Windrose (`ServerDescription_Persistent` wrapper) and Conan (round trip of the three INI files); verify they pass.
- [x] 3.3 Authentication API tests: no session redirects to `/login`, wrong login returns 401, correct login returns 303 with a cookie lasting `session_expire_hours`, logout, the logs WebSocket rejects a connection without the cookie; verify they pass.
- [x] 3.4 `manage.py` tests: `create-server` (new, reused, same name with another driver), `restore` (registers the backup, restores, returns notes), `ports`, `secure` (password through the environment variable, minimum length) and error exit codes; verify they pass.
- [x] 3.5 Process manager integration test with the generic driver and `tools/mock_server.py`: start, output reaches the buffer, stopping kills the process tree and the exit code is recorded, waiting with `wait_until`; verify it passes with `-m integration`.
- [x] 3.6 Write the `panel-security` regression tests (scenarios "Normal static file", "Traversal attempt", "UNC path attempt", "Forged Host header", "Forwarded headers", "Valid backup upload", "Oversized multipart part header", "Pathological url-encoded form"); verify they pass on the locked versions and, in a throwaway venv with the old `starlette` 1.0.0 and `python-multipart` 0.0.26, that the UNC, Host-header, multipart-header and url-encoded tests fail — proving they guard the advisories.
- [x] 3.7 Measure coverage and set `fail_under` to the measured value rounded down (D9); verify that artificially lowering coverage makes `pytest --cov` fail.

## 4. Testable PowerShell

- [x] 4.1 Add the dot-sourcing guard to `setup/deploy.ps1` and `setup/setup-server.ps1` (D5) with a Pester test that loads them and fails if the main program runs; verify the test passes and that running `deploy.bat` still shows the menu.
- [x] 4.2 Create `PSScriptAnalyzerSettings.psd1` (5.1 compatibility, justified exclusion of `PSAvoidUsingWriteHost`) and a Pester test "every `.ps1`/`.bat` is ASCII"; fix the findings; verify `Invoke-ScriptAnalyzer -Recurse -Settings` reports nothing and Pester passes on Windows PowerShell 5.1.
- [x] 4.3 Pester characterization tests for `deploy.ps1`: `Join-RemotePath`, `Get-UserCandidate`, `Invoke-OnTarget` local and remote (with `Mock Invoke-Command`), `Invoke-Manage` (line/exit-code split), `Get-GameServer` and `Confirm-Action`; verify they pass.
- [x] 4.4 Document in `docs/setup-dev-windows.md` how to install Pester 5.9.1 and PSScriptAnalyzer 1.25.0 and run the tests; verify the documented commands work as written and `docs-check` passes.

## 5. Installer (`panel-installer`)

- [x] 5.1 Write the failing Pester tests for choosing Python (scenarios "Python 3.14 already installed", "Only another Python version present", "No Python 3.14 and Python installation disabled") and for the venv ("Virtual environment from another version", "Correct virtual environment", "Damaged virtual environment") with temporary folders and `Mock`; verify they fail for the expected reason.
- [x] 5.2 Implement in `setup-server.ps1` the 3.14.10 default, reading `pyvenv.cfg` and recreating the venv without touching configuration, data or games (D7); verify the tests from 5.1 pass.
- [x] 5.3 Write the failing tests for verified installation (pip is invoked with `--require-hashes --only-binary=:all: -r requirements.txt` and without upgrading `pip/setuptools/wheel`; scenario "Failure after stopping the service" tries to start the service); verify they fail.
- [x] 5.4 Implement the verified dependency installation (D6); verify the tests from 5.3 pass.
- [x] 5.5 Write the failing tests for runtime-only copying and configuration preservation (scenarios "Development folders excluded", "Update with existing configuration", "Fresh installation") on a temporary tree; verify they fail.
- [x] 5.6 Create `setup/runtime-exclude.txt` and make `Copy-ProjectItem` read it (D8); verify the tests from 5.5 pass.
- [x] 5.7 An `integration`-marked test that creates a real venv with Python 3.14 and installs `requirements.txt` with `--require-hashes --only-binary=:all:`, and that fails naming the package with a copy of the lock whose hashes for one package are altered (pip accepts any listed hash) and with a file without hashes (scenarios "Intact locked set", "Hash mismatch" and "Dependency file without hashes"); verify it passes on Windows.
- [x] 5.8 Update `docs/setup-production.md` (Python 3.14.10, venv recreation, verified installation) and `docs/dependencies.md` (edit `.in`, regenerate with `uv`, `pip-audit`); verify `docs-check` passes.

## 6. Deploy tool (`deploy-tool`)

- [x] 6.1 Write the failing Pester tests for the package contents (scenarios "Package contents" and "Update without configuration") and for the shared exclusions with the installer ("New exclusion"), building the package and the installation from the same temporary tree; verify they fail.
- [x] 6.2 Make `New-DeployPackage` read `setup/runtime-exclude.txt` (D8); verify the tests from 6.1 pass and that the `hub-core` skill describes the shared list.

## 7. Continuous integration

- [x] 7.1 Create `.github/workflows/ci.yml` with the `python`, `powershell` and `specs` jobs, all on `windows-latest` (D9): actions pinned by SHA, `permissions: contents: read`, `concurrency` with cancellation; verify on this change's PR that the three jobs pass.
- [x] 7.2 Add the lock freshness check and `pip-audit` on both locks; verify on a throwaway branch that an edited `requirements.in` without regenerating, and a deliberately failing test, turn CI red; delete that branch.
- [x] 7.3 Add the `installer-e2e` job (Windows, path-filtered to `setup/**` and the locks) described in D9; verify it passes on the PR.
- [x] 7.4 Add `python`, `powershell` and `specs` as required status checks to the `main` ruleset; verify with the ruleset API that they are listed and that a PR with a failing check cannot be merged.

## 8. Repository governance

- [x] 8.1 Add the "Spec-driven workflow and quality bar" section to `AGENTS.md` (D10) and a `CONTRIBUTING.md` that points to it (docs-check requires the community-health file); verify `docs-check` passes and the links to `openspec/` and `analysis/` work.
- [x] 8.2 Create `CHANGELOG.md` (Keep a Changelog) with `Unreleased` entries for PR #2, PR #3 and this change (including the security fixes absorbed from change 0); verify it links to the PRs.
- [x] 8.3 Complete `.gitignore` (`.coverage`, `htmlcov/`, `coverage.xml`, `cache/`, `*.db-wal`, `*.db-shm`, `.env`) and `.gitattributes` (`*.psm1`/`*.psd1` CRLF, minified files as `linguist-vendored -diff`, `tailwind.css` as generated); verify `git status` is clean after running the suite and `git check-attr` on one file of each type.

## 9. Integration check

- [x] 9.1 Run locally the full suite (`pytest` including `integration`), Pester, PSScriptAnalyzer, `pip-audit`, `openspec validate --all --strict` and `docs-check`; verify everything passes and the repository `config.yaml` has not changed.

## Workflow follow-up

- Close PR #1 (`change/hotfix-security-deps`) as superseded by this change and delete its branch.
- Merge into `main` with CI green.
- Deploy to the server with `deploy.bat` → option 1 and check that the panel starts on Python 3.14 with its configuration intact.
- Archive the change with `openspec archive adopt-openspec-and-tests`.
