---
type: how-to
title: "Development environment on Windows 11"
description: "Set up the development environment on Windows 11, test with the mock server and simulate a production installation."
tags: [development, windows]
audience: developer
related: [setup-dev.md, setup-production.md]
---

# Development environment (Windows 11)

Guide to developing on Windows 11 without mixing in the production environment. It keeps your workspace clean and lets you simulate a real installation in another folder. For real production, see docs/setup-production.md.

## Requirements

- Windows 11
- PowerShell 5.1+ or PowerShell 7
- Python 3.11 or later

## Set up the environment

```powershell
# 1. Open the project folder
cd C:\path\to\project

# 2. Create a virtual environment
python -m venv .venv

# 3. Activate it
.\.venv\Scripts\Activate.ps1

# 4. Install dependencies
pip install -r requirements.txt
```

## Start in development mode

```powershell
python run.py --reload
```

Open http://localhost:9090 (host and port come from `config.yaml`; `start.bat` does the same
without reload). `run.py` uses `winloop` if it is installed.

By default `paths.*` points to `C:\gamehub\...`: if you have a production installation on the same
PC, change `paths.data` (and `servers_base`/`backups`) to another folder so you don't share the
database.

## Test without real games (mock server)

Windows-only servers (Windrose, etc.) may not be available in your local environment. Use the mock to test processes and logs:

1. Add a server in the panel with the `generic` driver
2. Config (the process starts in the server's installation folder, so use absolute paths;
   arguments are separated by spaces and don't support quotes):
   - Executable: `C:\path\to\project\.venv\Scripts\python.exe`
   - Arguments: `C:\path\to\project\tools\mock_server.py --name TestServer`
3. Click Start and watch the logs in real time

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
- The script installs prerequisites, copies the app to `C:\gamecentral-dev\app`, creates its `.venv`,
  points `paths.*` to `C:\gamecentral-dev` and registers the `gamehub_dev` service without starting it.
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

For real production on Windows Server, see [docs/setup-production.md](setup-production.md).
