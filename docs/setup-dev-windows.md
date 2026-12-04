---
type: how-to
title: "Development environment on Windows 11"
description: "Set up the development environment on Windows 11, run the Python and PowerShell tests, test with the mock server and simulate a production installation."
tags: [development, windows, testing]
audience: developer
related: [setup-production.md, configuration.md]
---

# Development environment (Windows 11)

Guide to developing on Windows 11 without mixing in the production environment. It keeps your
workspace clean and lets you simulate a real installation in another folder. For real production,
see [setup-production.md](setup-production.md).

## Requirements

- Windows 11
- Python **3.14** (the only supported minor version; `.python-version` and `pyproject.toml` say so;
  CI and the server use 3.14.10)
- Windows PowerShell 5.1 (built into Windows) for the setup scripts and their tests

## Set up the environment

```powershell
# 1. Open the project folder
cd C:\path\to\project

# 2. Create a virtual environment with Python 3.14
py -3.14 -m venv .venv

# 3. Install the locked development dependencies (every package verified by hash)
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements-dev.txt
```

`requirements-dev.txt` includes the runtime lock (`requirements.txt`) plus pytest, coverage,
`httpx`, Playwright (the browser tests drive the Edge installed on Windows), `pip-audit` and `uv`. How the locks are produced is in [dependencies.md](dependencies.md).

## Run the Python tests

```powershell
.\.venv\Scripts\python.exe -m pytest                # whole suite
.\.venv\Scripts\python.exe -m pytest -m integration # only tests that start real processes
.\.venv\Scripts\python.exe -m pytest -m browser     # only the browser tests (real panel + Edge)
.\.venv\Scripts\python.exe -m pytest -m "not browser" # everything except the browser tests
.\.venv\Scripts\python.exe -m pytest --cov          # with coverage and the minimum (ratchet)
```

- Marker `integration`: tests that start real child processes (slower). The product and CI are
  Windows only, so there is no platform marker: every test runs on Windows.
- Marker `browser` (`tests/browser`): starts the real panel in its own process and drives it with
  the Microsoft Edge installed on Windows 11 (headless, through Playwright); no browser is
  downloaded. `GAMEHUB_BROWSER_CHANNEL=chrome` uses an installed Chrome instead.
- Warnings are errors (`filterwarnings = error` in `pyproject.toml`): fix the cause, don't ignore it.
- While developing, run the tests of what you change. The whole suite with `--cov` runs in CI on
  every pull request (about 15 minutes), so a full local run is only worth it for a change that
  touches many parts at once (`AGENTS.md`, "Test in tiers").
- The tests never read or write the repository's `config.yaml` or real folders such as
  `C:\gamehub`: each test gets a temporary configuration through `GAMEHUB_CONFIG` and the suite
  fails if anything touches those paths.
- `fail_under` in `pyproject.toml` is a ratchet: raise it when coverage grows, never lower it.

## Run the PowerShell tests

The setup scripts are tested with Pester and checked with PSScriptAnalyzer, both pinned. Install
them once for your user, in **Windows PowerShell 5.1** (`powershell.exe`, not `pwsh`):

```powershell
Install-PackageProvider -Name NuGet -MinimumVersion 2.8.5.201 -Scope CurrentUser -Force
Install-Module Pester -RequiredVersion 5.9.1 -Scope CurrentUser -Force -SkipPublisherCheck
Install-Module PSScriptAnalyzer -RequiredVersion 1.25.0 -Scope CurrentUser -Force
```

`-SkipPublisherCheck` is needed because Windows ships an old Pester 3.4 signed by a different
publisher; the pinned 5.9.1 is installed next to it and the test runner loads that exact version.

Run the suite from the project folder:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tests\ps\Invoke-Tests.ps1
```

It checks that every `.ps1`/`.bat` is ASCII, that PSScriptAnalyzer reports nothing with
`PSScriptAnalyzerSettings.psd1` (Windows PowerShell 5.1 on Windows Server), that `deploy.ps1` and
`setup-server.ps1` can be loaded without running, and the behaviour of the installer, the
prerequisites module (downloads, cache, wheelhouse), the private runtime, the folder permissions,
the deploy tool, its package and the CI decision script. The exit code is the number of failed
tests.

## Docs, specs and dependency checks

```powershell
openspec validate --all --strict        # the OpenSpec CLI (npm: @fission-ai/openspec, the version CI pins)
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt -r requirements-dev.txt --require-hashes --disable-pip
```

`pip-audit` is explained in [dependencies.md](dependencies.md). `docs-check` (links, frontmatter
and that every page is reachable from the README) comes with the eunomai Claude Code plugin:
`node <plugin folder>\tools\dist\cli.cjs docs-check`. CI does not run it.

To lint a single file while editing:

```powershell
Invoke-ScriptAnalyzer -Path .\setup\deploy.ps1 -Settings .\PSScriptAnalyzerSettings.psd1
```

## Start in development mode

```powershell
.\.venv\Scripts\python.exe run.py --reload
```

Open http://localhost:9090 (host and port come from the configuration file). `start.bat` runs
`python run.py --reload` with the Python on the PATH, not the `.venv`. `run.py` uses `winloop` if it is installed.

By default `paths.*` points to `C:\gamehub\...`: if you have a production installation on the same
PC, use your own configuration file so you don't share the database. Copy `config.yaml` somewhere
outside the repository, point its `paths.*` to other folders and select it with `GAMEHUB_CONFIG`
(see [configuration.md](configuration.md)):

```powershell
$env:GAMEHUB_CONFIG = "C:\dev\gamehub\config.yaml"
.\.venv\Scripts\python.exe run.py --reload
```

## Test without real games (mock server)

Windows-only servers (Windrose, etc.) may not be available in your local environment. Use the mock to test processes and logs:

1. Add a server in the panel with the `generic` driver
2. Config (the process starts in the server's installation folder, so use absolute paths;
   arguments are separated by spaces and don't support quotes):
   - Executable: `C:\path\to\project\.venv\Scripts\python.exe`
   - Arguments: `C:\path\to\project\tools\mock_server.py --name TestServer`
3. Click Start, then **Live** on the Console tab to follow its output

## Simulate a production installation (optional)

This mode copies the project to another folder and uses production paths, without touching your workspace.

```powershell
# Run as Administrator. Service with a different name so a production one is left untouched.
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1 `
  -InstallRoot "C:\gamecentral-dev" `
  -AppDir "C:\gamecentral-dev\app" `
  -ServiceName "gamehub_dev" `
  -StartPort 8081 `
  -SkipServiceStart
```

Notes:
- The script installs prerequisites, copies the app to `C:\gamecentral-dev\app`, builds its own
  Python in `C:\gamecentral-dev\python`, points `paths.*` to `C:\gamecentral-dev` and registers the
  `gamehub_dev` service without starting it. It also makes `C:\gamecentral-dev` writable only by
  Administrators and SYSTEM.
- Edit `C:\gamecentral-dev\app\config.yaml` if you want and start it:

```powershell
Start-Service gamehub_dev
```

To remove it: `C:\gamecentral-dev\tools\gamehub_dev.exe uninstall`.

## Update the simulated installation

When you want to test the update flow:

```powershell
# Stop the process if it is running
# (if it is in a console, Ctrl+C)

# Run the installer again with the same parameters (without -SkipServiceStart):
# it keeps config.yaml, data and gameservers, updates dependencies and restarts the service.
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1 -InstallRoot "C:\gamecentral-dev" -AppDir "C:\gamecentral-dev\app" -ServiceName "gamehub_dev"
```

To test the remote deploy flow against a VM, see [deploy.md](deploy.md).
