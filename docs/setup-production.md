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

## Install

In the project folder copied to the server:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1
```

or double-click / run `install.bat`.

The installer:

1. Creates `C:\gamehub\{app,data,logs,steamcmd,gameservers,gameservers\backups}`.
2. Stops `gamehub_service` if it exists.
3. Installs whatever is missing: Python (any 3.14.x already installed is used; otherwise it downloads
   Python **3.14.10** from python.org), Visual C++ Redistributable x64,
   *Server Core App Compatibility* (Server Core only), *Server-Media-Foundation* and DirectX
   End-User Runtime (plus `dsound.dll`). Unreal Engine servers use them; see [games.md](games.md).
   It uses the installers in `setup\redist\` first if they are there.
4. Copies the application to `C:\gamehub\app` with only the files the panel needs to run: tests,
   specs, docs, development tools and the installer itself are left out (the list is
   `setup\runtime-exclude.txt`) and leftovers of those from earlier versions are removed.
   **An existing `config.yaml` is never overwritten.**
5. Prepares the virtual environment `.venv`: it is reused if it was built with Python 3.14 and
   recreated if it was built with another version or is damaged (that update takes a little
   longer). Then it installs exactly the packages in `requirements.txt`, checking each one's hash
   and using prebuilt packages only ([dependencies.md](dependencies.md)). If a package does not
   match, the installer stops and names it.
6. Adjusts `config.yaml`: port (the configured one or the next free one) and `paths.*` under
   `C:\gamehub`. On an update it only fills in missing paths and respects the ones you changed.
7. Opens the panel port in the firewall (*Game Central Hub* group).
8. Installs the service with WinSW (automatic start, restart on failure) and starts it.
9. Checks `http://127.0.0.1:<port>/login` and shows a summary.

If something fails after stopping an existing service, the installer tries to start it again
before exiting with an error.

If it asks you to restart Windows (Server Core features), restart before starting Unreal Engine
games.

Afterwards: log in with `admin / admin`. The panel asks for a new password before anything else
(at least 8 characters, not `admin`). `deploy.bat` can set it for you during the install (it runs
`manage.py secure`, which also sets a new `secret_key`); otherwise set a new `secret_key` in
**Settings** and restart the service.

## Update

Copy the new version of the project and run `setup-server.ps1` again. It keeps
`config.yaml`, `data\`, `gameservers\` and `steamcmd\`, and reuses `.venv` when it is still Python 3.14.

The database (`data\hub.db`) upgrades itself the first time the new version starts (the service
or any `manage.py` command). Before changing it the panel copies it to
`data\hub.db.<revision>.bak`; users, servers and backups are kept. If an upgrade step fails, the
database stays as it was and the service stops with a message in
`logs\gamehub_service.err.log` saying so; the previous version of the panel still works with it.
If you roll back to an older panel after an upgrade and it says the database is from a newer
version, either update the panel again or put the `.bak` copy back as `hub.db` (with the service
stopped).

After updating to the version with English and Spanish (`panel-foundation`): every browser logs in
once more (the session format changed); the copy kept is `data\hub.db.0002.bak`. The panel opens in
Spanish when the browser prefers Spanish, in English otherwise, and the language selector in the
sidebar keeps your choice. If the admin still uses `admin`, the next login asks for a new password.
After 5 failed logins for a username from one computer, that computer waits 15 minutes. From your PC it is more convenient
with `deploy.bat`, which also saves a copy of the previous version so you can roll back
([deploy.md](deploy.md)).

## Installer options

| Parameter | Use |
|-----------|-----|
| `-InstallRoot "D:\gamehub"` | Base path (default `C:\gamehub`) |
| `-AppDir "D:\gamehub\app"` | Application folder |
| `-ServiceName gamehub_dev` | Service name (useful for a second instance) |
| `-StartPort 9090` | Starting port instead of the one in `config.yaml` |
| `-PythonInstallerVersion "3.14.10"` | python.org installer version used when no Python 3.14 is installed (default 3.14.10) |
| `-PythonInstallerUrl "https://MIRROR/python.exe"` | Your own installer or an internal mirror |
| `-ServerCoreAppCompatSource "D:\..."` / ISO | Offline source for the App Compatibility FOD |
| `-MediaFoundationSource "D:\..."` | Offline source for Media Foundation |
| `-SkipPythonInstall` | Don't install Python: if no Python 3.14 is present the installer stops before touching the application |
| `-SkipVcRuntimeInstall`, `-SkipServerCoreAppCompatInstall`, `-SkipMediaFoundationInstall`, `-SkipDirectXInstall` | Don't install that prerequisite (Unreal Engine games may then fail to start) |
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
