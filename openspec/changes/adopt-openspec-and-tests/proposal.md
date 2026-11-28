# Proposal

## Why

The project has no tests at all, and the coming redesign (states, jobs, new UI) touches the core
of the panel: without an automatic safety net every change can silently break what already works
on the production server. Today the panel cannot even be tested without touching the repository's
`config.yaml`, transitive dependencies are installed unpinned and unverified (that is how
`starlette` and `python-multipart` with known vulnerabilities reached production), and
development (Python 3.12), CI (none) and the server (Python 3.14) do not share one environment.
This change builds the quality baseline every later change relies on
(`analysis/2026-11-28-redesign.md`, §2.5, §4.5, §5 decisions 11–13 and §6 change 1).

## What Changes

- **One, injectable configuration location.** A single function resolves where `config.yaml` is
  (environment variable `GAMEHUB_CONFIG`, otherwise the application folder) and it is used by the
  panel, the launcher, the settings page, SteamCMD path persistence and `manage.py`. Writes become
  atomic. A missing or unreadable configuration stops startup with a clear message instead of a
  traceback.
- **Python test harness**: pytest + `TestClient`, unit / API / CLI / integration layers with
  markers, fixtures with temporary configuration, database and folders, a wait-for-condition
  helper (no `sleep`), and characterization tests for the modules the redesign will touch (backup
  restore, driver config I/O, authentication, `manage.py`).
- **Testable PowerShell**: `deploy.ps1` and `setup-server.ps1` can be loaded without running their
  main program; Pester 5 and PSScriptAnalyzer with Windows PowerShell 5.1 rules and an ASCII check.
- **Locked, verified dependencies**: `requirements.in` (direct) → generated `requirements.txt`
  with the whole tree pinned and hashed for Windows x64; the installer installs with
  `--require-hashes` and binary packages only. Separate development dependencies. `pip-audit` in CI.
- **Absorbs change 0 (`hotfix-security-deps`, PR #1)**: the lock starts from patched versions
  (`starlette` 1.10.0, `python-multipart` 0.0.34, `anyio` 4.16.0, `idna` 3.20) and drops the
  unused `apscheduler`. The security properties those versions restore become a spec
  (`panel-security`) with regression tests, so they no longer depend on remembering a pin.
- **Python 3.14 as the only supported version**: declared in the project, used in CI and in the
  development environment; the installer defaults to 3.14.10 and **recreates the virtual
  environment if it was built with another version**.
- **Runtime-only package and installation**: one shared exclusion list (tests, specs, skills,
  analysis, docs, development tools) used by both the installer and the deploy tool.
- **GitHub Actions CI, all on Windows** (the only platform the product runs on): the whole pytest
  suite, Pester and PSScriptAnalyzer on Windows PowerShell 5.1, an end-to-end installer run,
  `pip-audit` and `openspec validate --strict`. The required checks are added to the `main` ruleset.
- **Repository governance**: a "Spec-driven workflow and quality bar" section in `AGENTS.md`, a
  `CONTRIBUTING.md` that points to it, and a `CHANGELOG.md`.

**Removed**: the WSL/Linux/macOS development environment (`docs/setup-dev.md`,
`setup/setup-dev.sh`): the product is Windows only and development happens on Windows 11.

**Out of scope**: any change to game-server functionality, UI or lifecycle; UI translation
(`panel-i18n`, part of the UI redesign); upgrading `fastapi`/`uvicorn` (own change, with tests);
the prerequisites cache and download verification in the installer (`prerequisites-cache`);
splitting the PowerShell scripts into modules. License, security policy and third-party notices
already landed in PR #2. Change 0 (PR #1) is closed as superseded by this change.

**Operator impact**: nothing visible in daily use. On the next update the installer verifies
every package by hash, may recreate the virtual environment (that update takes a little longer)
and stops copying files the panel does not need to run. If the configuration is missing or
damaged, the service says so clearly in its log.

## Capabilities

### New Capabilities

- `panel-config`: where the panel's configuration lives, how every component finds it and how it
  is read and written safely.
- `panel-installer`: behaviour of `setup-server.ps1` when installing or updating — Python
  version, virtual environment, verified dependency installation and which files are copied.
- `deploy-tool`: behaviour of `deploy.ps1`/`manage.py` — in this change, what the package sent to
  the server contains.
- `panel-security`: security properties of the panel's HTTP surface that must hold whatever the
  library versions — static files confined to their folder (no traversal or UNC paths), access
  control independent of client-controlled host headers, bounded multipart uploads.

### Modified Capabilities

None (there are no specs under `openspec/specs/` yet).

## Impact

- **Code**: new `core/config.py`; `main.py`, `run.py`, `manage.py`, `routers/settings.py` and
  `routers/dashboard.py` use it. `setup/setup-server.ps1` (Python version, venv recreation,
  `pip --require-hashes --only-binary`, exclusions) and `setup/deploy.ps1` (exclusions) gain a
  guard so they can be loaded without running. New `setup/runtime-exclude.txt`.
- **Dependencies**: `requirements.in`, `requirements.txt` (generated, hashed),
  `requirements-dev.in`/`requirements-dev.txt`; `uv` as a development-only tool to compile the
  locks. Pester 5 and PSScriptAnalyzer as development tools.
- **New files**: `pyproject.toml` (metadata and pytest/coverage configuration),
  `.python-version`, `tests/**`, `.github/workflows/ci.yml`, `PSScriptAnalyzerSettings.psd1`,
  `CHANGELOG.md`.
- **Docs**: `AGENTS.md`, `docs/setup-dev-windows.md`, `docs/dependencies.md`,
  `docs/configuration.md`, `docs/setup-production.md`; skills `hub-core` and `game-hub-driver`.
- **Existing installations**: the first update after this change recreates `.venv` if it is not
  Python 3.14 and reinstalls verified dependencies; `config.yaml`, data and games are untouched.
