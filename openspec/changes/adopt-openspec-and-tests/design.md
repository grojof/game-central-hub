# Design

## Context

Motivation is in `proposal.md` (Why); requirements are in `specs/panel-config`,
`specs/panel-installer` and `specs/deploy-tool`. Relevant current state:

- The `config.yaml` path is computed separately in five places (`main.py`, `run.py`, `manage.py`,
  `routers/settings.py`, `routers/dashboard.py`), always as `<module folder>/config.yaml`, and two
  of them rewrite it with a plain `open(..., "w")`. Testing the settings page or the SteamCMD
  install today would overwrite the repository's `config.yaml`.
- Process-wide state: `database._db_path`, the `process_manager` singleton and `app.state.config`
  (loaded in `main.py`'s `lifespan`).
- `setup-server.ps1` and `deploy.ps1` run their main program as soon as they are loaded; their
  exclusion lists are duplicated and already differ. The installer never recreates `.venv` and
  upgrades `pip/setuptools/wheel` unpinned.
- Development runs Python 3.12, the server 3.14; there is no CI; `requirements.txt` pins only the
  direct dependencies (plus three transitive ones from change 0).
- Constraints: the product runs only on Windows; PowerShell 5.1 and ASCII-only scripts; public
  repository (GitHub Actions minutes are free, including Windows runners); `main` is protected by
  a ruleset; Context7 is not available, official docs are used.

## Goals / Non-Goals

**Goals:**
- Any test can run the whole panel (lifespan included) on a temporary configuration, database and
  folders, with no network and no `sleep`.
- A single local command reproduces what CI enforces.
- The production dependency tree is reproducible and verifiable byte for byte.
- PowerShell script functions are tested with Pester without running real installations.

**Non-Goals:**
- Rewriting the PowerShell scripts as modules (`.psm1`); that happens when a change reworks them.
- Enforcing high coverage from day one (a ratchet is used, see D9).
- Testing in CI what only exists on a real Server Core (Features on Demand, WinRM between hosts,
  real SteamCMD and game downloads).

## Decisions

### D1. One configuration module (`core/config.py`)
Functions `resolve_config_path()` (`GAMEHUB_CONFIG` or `<app folder>/config.yaml`, resolved to an
absolute path), `load_config(path)` (raises `ConfigError` carrying the path, the cause and the
line for invalid YAML or a non-mapping root) and `save_config(cfg, path)`, atomic: write a
temporary file in the same folder, `flush` + `fsync`, `os.replace`, and remove the temporary file
on any failure. The path in use is stored in `app.state.config_path`; routers stop computing it.
`run.py` and `manage.py` catch `ConfigError`, print the message and exit with code 2; the
`lifespan` logs it before propagating.
- *Rejected*: `pydantic-settings` (a new dependency and a format change for no benefit).
  *Rejected*: a command-line argument (harder for the WinSW service and for tests than an
  environment variable, which changes nothing when unset).

### D2. pytest fixtures on the real app, no factory
The `lifespan` already reads the configuration at startup, so it is enough to set `GAMEHUB_CONFIG`
with `monkeypatch.setenv` before opening `TestClient(main.app)` as a context manager (which runs
the lifespan, as described in FastAPI's testing docs). Fixtures: `config_file` (YAML in `tmp_path`
with temporary paths), `app_client`, `logged_in_client`, `db`, and an autouse `reset_runtime` that
leaves `process_manager` without processes (killing any child with a timeout).
- *Rejected*: introducing `create_app()`; better long term but changes `main.py` more than this
  change needs. Reconsidered if global state gets in the way.

### D3. Layers and markers
`tests/unit`, `tests/api`, `tests/cli`, `tests/integration`, `tests/ps`. One marker, declared with
`--strict-markers`: `integration` (real processes, e.g. `tools/mock_server.py` run with
`sys.executable`). There is no platform marker: the product, development and CI are Windows only. A `wait_until(predicate, timeout)` helper in
`tests/helpers.py` replaces `sleep`. `filterwarnings = error`: warnings fail the suite; own
warnings are fixed and third-party ones are ignored explicitly with a comment, never in bulk. Two
own warnings surfaced and were fixed: `datetime.utcnow` in `core/process_manager.py`, and a
`ResourceWarning` showing that the process manager never closed a game's stdout pipe (one leaked
file handle per game start in the long-running service); the reader thread now closes it at EOF.

### D4. Characterization tests
Before the redesign, tests pin the current behaviour of `core/backup_manager` (`plan_restore`,
`apply_restore`, atomic zip, `safe_name`), driver config I/O (Enshrouded, Windrose, Conan),
login/redirect/session and `manage.py` (`create-server`, `restore`, `secure`, `ports`). They use
synthetic data that reproduces the real cases seen in production (an old Enshrouded save copy, a
hosting provider's bind IP, half-written `*.new` files), never user data. They map to no spec
scenario; they document existing behaviour so later changes cannot break it unnoticed.

### D5. Testable PowerShell through a guard
Right before each script's main program:
`if ($MyInvocation.InvocationName -eq '.') { return }`. Dot-sourcing the script from Pester only
defines functions and variables; running it normally changes nothing. Pester 5.9.1 and
PSScriptAnalyzer 1.25.0 pinned by version; rules in `PSScriptAnalyzerSettings.psd1` with 5.1 syntax
compatibility and a justified exclusion of `PSAvoidUsingWriteHost` (these are interactive tools).
A Pester test checks that every `.ps1`/`.bat` is ASCII.
- *Rejected*: moving to `.psm1` now; cleaner, but it touches hundreds of lines with no behaviour
  change in a change that must not change behaviour.

### D6. Hashed lock for Windows x64, installed with pip
`requirements.in` starts from the patched set of change 0 (`python-multipart` 0.0.34 among the
direct dependencies, no `apscheduler`) and keeps explicit lower bounds for the security-relevant
transitive packages (`starlette>=1.10.0`, `anyio>=4.16.0`, `idna>=3.20`) so a future re-lock can
never silently go back to a vulnerable version. `requirements.in` (direct, `==`) →
`requirements.txt` generated by
`uv pip compile --python-platform x86_64-pc-windows-msvc --python-version 3.14 --generate-hashes`
(the only target platform, whatever machine compiles it; no environment markers, so packages that
only exist for other platforms, such as `uvloop`, are not in the lock or in `pip-audit`'s scope).
The name `requirements.txt` is kept so the installer and docs do not break. Development: `requirements-dev.in` (pytest,
httpx2, pytest-cov, pip-audit, uv) with `-c requirements.txt` → `requirements-dev.txt`. `httpx2`
rather than `httpx`: Starlette 1.x's `TestClient` (used by FastAPI's) deprecates plain `httpx` and
ships `httpx2` in its `full` extra; with warnings as errors the deprecated client would fail every
API test. The server
installs with `pip install --require-hashes --only-binary=:all: -r requirements.txt` using the
`pip` bundled with Python 3.14.10 (the unpinned `pip/setuptools/wheel` upgrade is removed; no
dependency needs compiling). `uv` is only used to compile the locks; CI checks they are up to date
by recompiling and comparing.
- *Rejected*: `pip-tools` (resolves for the interpreter it runs in; `uv` targets Windows x64 and
  Python 3.14 explicitly and recompiles fast enough for the CI freshness check).
- *Rejected*: a universal lock (Windows and Linux). It only served a WSL/Linux development setup,
  which was dropped: the panel drives Windows processes, SteamCMD for Windows and WinSW, so a
  non-Windows environment can only exercise part of it.

### D7. Python 3.14 everywhere
`.python-version` = `3.14`; `pyproject.toml` with `requires-python = ">=3.14,<3.15"` and the
pytest/coverage configuration; the installer's `PythonInstallerVersion` defaults to 3.14.10. For
the venv, the installer reads `pyvenv.cfg` (`version = 3.14.x`, `home = <base Python>`) and
recreates it when the minor version differs, `Scripts\python.exe` or `pyvenv.cfg` is missing, or the
base Python in `home` no longer exists (only `.venv` is removed: configuration, data and games live
elsewhere). The development `.venv` is recreated with 3.14.10. When no Python 3.14 is present the
installer always downloads the pinned 3.14.10 from python.org.
- *Rejected*: installing Python with `winget` (what the installer did before). It installs the
  newest 3.14.x instead of the pinned version and is unreliable in non-interactive and WinRM
  sessions. Verifying the download (hash or signature) is part of `prerequisites-cache`.

The installer's main program is a function, `Invoke-ServerSetup`, called after the dot-sourcing
guard, and every external effect goes through a mockable function (`Invoke-Python` for python and
pip, `Invoke-Download`, the service cmdlets). The Pester files register a side-effect barrier
(`tests/ps/TestHelpers.ps1`) that makes `winget`, `msiexec`, `Start-Process`, downloads, services,
firewall, Windows features and remote sessions throw unless a test mocks them: a red-phase test
once reached the real `winget` and tried to install Python on the development machine (it was
rolled back; nothing changed).

### D8. Shared exclusion list
`setup/runtime-exclude.txt`: one name per line (folder or file, matched at any depth, `*`/`?`
wildcards), `#` comments. Both `Copy-Application` (installer) and `New-DeployPackage` (deploy tool)
read it from the tree they install or package (`<source>\setup\runtime-exclude.txt`, which in
production is the same file the running script sits next to). The installer adds in code only
`setup` and `DEPLOYED_VERSION.txt`; the deploy tool only `config.yaml` on updates, `setup\redist`
unless asked to send it, and `*.zip`. A Pester test builds both outputs from the same temporary tree and compares them. On an
update the installer also removes top-level entries of the application folder that the list names
(leftovers of earlier installers, such as `openspec/` or `analysis/`), never `.venv`, `config.yaml`
or `DEPLOYED_VERSION.txt`.

### D9. CI on GitHub Actions
`.github/workflows/ci.yml`, `permissions: contents: read`, actions pinned by commit SHA,
`concurrency` cancelling older runs of the same branch. **Every job runs on `windows-latest`**:
the product only runs on Windows, the repository is public (Actions minutes are free, Windows
included) and some tests are only meaningful there (UNC paths, NTSTATUS exit codes, PowerShell 5.1).
1. `python` (Python 3.14): installs `requirements-dev.txt` with `--require-hashes
   --only-binary=:all:`, runs the whole pytest suite (including `integration`) with
   the coverage ratchet, `pip-audit` on both locks, and the lock freshness check.
2. `powershell` (`shell: powershell` = Windows PowerShell 5.1): PSScriptAnalyzer and Pester.
3. `installer-e2e`, its own workflow (`installer-e2e.yml`, because GitHub filters by path per
   workflow; path-filtered to `setup/**`, the locks and `tests/e2e/**`): runs
   `tests/e2e/Test-InstallerE2E.ps1`, which installs with `setup-server.ps1` into a temporary root
   with a test service name and without Server Core features, Media Foundation or DirectX, checks
   `/login`, the venv version, `pip check` and that no development files were installed, then runs
   it a second time and checks that the edited `secret_key` is kept and a leftover is removed.
   Not a required check (it does not run on every PR).
4. `specs`: `openspec validate --all --strict` with the CLI pinned to 2.2.0.

The required checks (`python`, `powershell`, `specs`) are added to the `main` ruleset once they
pass. Coverage uses a ratchet: `fail_under` is set to the value measured when the harness landed
(52%) and may only go up.
- *Rejected*: Python tests on Linux runners — chosen earlier only to save private-repo Windows
  minutes, which no longer applies, and it would test on a platform the product never runs on.

### D10. Repository governance
`AGENTS.md` gains "Spec-driven workflow and quality bar" (propose → specs → design → tasks → apply
with TDD → archive, and the rules in `openspec/config.yaml`). `CHANGELOG.md` follows Keep a
Changelog with an `Unreleased` section. `analysis/`, `openspec/`, `tests/` and `.agents/` are never
deployed (D8). License, security policy and third-party notices already landed in PR #2.

## Risks / Trade-offs

- [The lock includes a package with no win_amd64/cp314 wheel and the server cannot install] → every CI job installs the lock on Windows with `--only-binary=:all:`; the earlier
  analysis confirmed cp314 wheels for every direct dependency.
- [Recreating the venv on the first update takes longer and needs internet] → clear installer
  message; `deploy.bat` rollback stays available; the offline cache arrives with
  `prerequisites-cache`.
- [Global state (`process_manager`, `database`) leaks between tests] → autouse cleanup fixture; if
  order dependencies appear, introduce `create_app()` (D2).
- [`filterwarnings = error` breaks the suite on third-party warnings after an upgrade] → each
  exception is added by name with a comment and a link to the upstream issue.
- [The dot-sourcing guard is forgotten in a new script] → a Pester test loads every script with a
  `Mock` that fails if the main program runs.
- [CI as a gate is bypassed] → the `main` ruleset already forbids direct pushes and force pushes;
  this change adds the required status checks.

## Migration Plan

1. Close PR #1 (`hotfix-security-deps`) as superseded: its pins and its regression tests
   (`panel-security`) are part of this change.
2. Merge this change into `main` with CI green and add the required checks to the ruleset.
3. Deploy to the server with `deploy.bat` → option 1. If the server's `.venv` is not 3.14 it is
   recreated; `config.yaml`, data and games are untouched.
4. Rollback: `deploy.bat` → option 9 restores the previous code; a venv recreated with 3.14 is
   compatible with the previous code (it already ran on 3.14).

## Open Questions

- eunomai `docs-check` is not available in CI (it depends on the local plugin); it runs locally as
  part of the PR checklist until a way to run it in CI is found.
