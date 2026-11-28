---
type: how-to
title: "Installation on the server (manual)"
description: "Install Game Central Hub directly on the Windows Server console with setup-server.ps1: options, service, paths and updating."
tags: [production, windows-server, installer, service]
audience: operator
related: [deploy.md, configuration.md, games.md]
---

# Installation on the server (manual)

To install from your PC without logging on to the server, use [deploy.md](deploy.md): it runs this same
installer over WinRM. This page is for doing it on the server console (Server Core or with a
desktop) and as a reference for the installer.

## Requirements

- Windows Server 2019/2022/2025 with PowerShell 5.1+.
- Console **as Administrator**.
- Internet access on the first installation: `python.org` (Python), `aka.ms` / `download.microsoft.com`
  (VC++ and DirectX, if they aren't in `setup\redist\`), `github.com` (WinSW, if it isn't in
  `setup\redist\`), Windows Update (Server Core features) and PyPI (dependencies).
  `winget` is optional.

## Install

In the project folder copied to the server:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1
```

or double-click / run `install.bat`.

The installer:

1. Creates `C:\gamehub\{app,data,logs,steamcmd,gameservers,gameservers\backups}`.
2. Stops `gamehub_service` if it exists.
3. Installs whatever is missing: Python (`3.14` branch by default), Visual C++ Redistributable x64,
   *Server Core App Compatibility* (Server Core only), *Server-Media-Foundation* and DirectX
   End-User Runtime (plus `dsound.dll`). Unreal Engine servers use them; see [games.md](games.md).
   It uses the installers in `setup\redist\` first if they are there.
4. Copies the application to `C:\gamehub\app`, without `setup\`, `docs\`, `tools\`, `.claude\` or development
   files. **An existing `config.yaml` is never overwritten.**
5. Creates `.venv`, upgrades `pip`/`setuptools`/`wheel` and installs `requirements.txt`.
6. Adjusts `config.yaml`: port (the configured one or the next free one) and `paths.*` under
   `C:\gamehub`. On an update it only fills in missing paths and respects the ones you changed.
7. Opens the panel port in the firewall (*Game Central Hub* group).
8. Installs the service with WinSW (automatic start, restart on failure) and starts it.
9. Checks `http://127.0.0.1:<port>/login` and shows a summary.

If something fails after stopping an existing service, the installer tries to start it again
before exiting with an error.

If it asks you to restart Windows (Server Core features), restart before starting Unreal Engine
games.

Afterwards: log in with `admin / admin`. The user already exists, so `default_admin_password` no longer
applies: change the password with the command in [configuration.md](configuration.md), set a
new `secret_key` in **Configuración** (settings) and restart the service.

## Update

Copy the new version of the project and run `setup-server.ps1` again. It keeps
`config.yaml`, `data\`, `gameservers\`, `steamcmd\` and `.venv`. From your PC it is more convenient
with `deploy.bat`, which also saves a copy of the previous version so you can roll back
([deploy.md](deploy.md)).

## Installer options

| Parameter | Use |
|-----------|-----|
| `-InstallRoot "D:\gamehub"` | Base path (default `C:\gamehub`) |
| `-AppDir "D:\gamehub\app"` | Application folder |
| `-ServiceName gamehub_dev` | Service name (useful for a second instance) |
| `-StartPort 9090` | Starting port instead of the one in `config.yaml` |
| `-PythonVersion "3.13"` | Python branch to look for/install |
| `-PythonInstallerVersion "3.14.4"` | python.org installer version (without `winget`) |
| `-PythonInstallerUrl "https://MIRROR/python.exe"` | Your own installer or an internal mirror |
| `-ServerCoreAppCompatSource "D:\..."` / ISO | Offline source for the App Compatibility FOD |
| `-MediaFoundationSource "D:\..."` | Offline source for Media Foundation |
| `-SkipPythonInstall`, `-SkipVcRuntimeInstall`, `-SkipServerCoreAppCompatInstall`, `-SkipMediaFoundationInstall` | Don't install that prerequisite |
| `-SkipServiceStart` | Leave everything ready without starting the service |

## Paths

| Path | Use |
|------|-----|
| `C:\gamehub\app` | Application and `config.yaml` |
| `C:\gamehub\data` | `hub.db`: users, registered servers, backups |
| `C:\gamehub\gameservers` | Installed game servers |
| `C:\gamehub\gameservers\backups` | ZIP backups; `import\` for backups waiting to be imported |
| `C:\gamehub\steamcmd` | SteamCMD (installed from the panel) |
| `C:\gamehub\logs` | Service logs: `gamehub_service.out.log`, `gamehub_service.err.log` |
| `C:\gamehub\tools` | WinSW (`gamehub_service.exe` + `gamehub_service.xml`) |
| `C:\gamehub\deploy` | Remote deploy only: staging and `backups\app-<date>.zip` copies |

## Service

```powershell
Get-Service gamehub_service
Restart-Service gamehub_service
Stop-Service gamehub_service
Start-Service gamehub_service
Get-Content C:\gamehub\logs\gamehub_service.err.log -Tail 50
```

Stopping the service also stops the game servers it manages.

## SteamCMD

The installer creates `C:\gamehub\steamcmd` but doesn't download SteamCMD. Install it from the
panel's dashboard (SteamCMD button) or by hand from the
[official Valve guide](https://developer.valvesoftware.com/wiki/SteamCMD).

## Problems with a game

Exit codes, DLLs missing on Server Core, and ports: [games.md](games.md).
