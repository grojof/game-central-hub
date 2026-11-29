---
type: how-to
title: "Installation on the server (manual)"
description: "Install Game Central Hub directly on the Windows Server console with setup-server.ps1: prerequisites, offline mode, options, service, paths, permissions and updating."
tags: [production, windows-server, installer, service, offline]
audience: operator
related: [deploy.md, configuration.md, games.md]
---

# Installation on the server (manual)

To install from your PC without logging on to the server, use [deploy.md](deploy.md): it runs this same
installer over WinRM. This page is for doing it on the server console (Server Core or with a
desktop) and as a reference for the installer.

## Requirements

- Windows Server 2019/2022/2025 with PowerShell 5.1+. **No Python is needed**: the installer brings
  its own.
- Console **as Administrator**.
- Either internet access or the prerequisites brought by the deploy tool ([offline](#without-internet)).
  The addresses the installer may use are `www.python.org` (Python), `pypi.org` and
  `files.pythonhosted.org` (pip and the Python packages), `download.visualstudio.microsoft.com`
  and `download.microsoft.com` (Visual C++ and DirectX), `github.com` and the
  `*.githubusercontent.com` host its downloads redirect to (WinSW), and Windows Update (Server
  Core features).

## Install

In the project folder copied to the server:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1
```

or double-click / run `install.bat`.

Every third-party file the installer uses is listed in `prerequisites.json` with its version,
official address and SHA256: the embeddable Python 3.14.10, pip, Visual C++ 2015-2022 x64, DirectX
June 2010 and WinSW. A file is used only if its hash matches, every time it is used; one that does
not match is deleted and named in the error. Verified files are kept in `C:\gamehub\cache` and
reused on every update.

The installer works in this order, and the panel keeps running until step 5:

1. **Prepares.** It refuses a folder that is not its own (a drive root, or a Windows, program or
   user folder). It creates `C:\gamehub\{app,data,logs,steamcmd,gameservers,gameservers\backups,tools,cache}`
   and makes `C:\gamehub` [writable only by administrators](#permissions).
2. **Plans** what this server needs: a new Python runtime (only if the pinned Python or
   `requirements.txt` changed), Visual C++ (only if it is missing or older than the pinned
   version, read from the registry) and DirectX (only if its DLLs are missing).
3. **Obtains** every file it needs: from the cache, then from the package (`prerequisites\`, when
   the deploy tool brought them), then from the internet. When the runtime has to be rebuilt it
   also fills the wheelhouse, the Python packages of `requirements.txt` checked against their
   hashes. If anything cannot be obtained, it
   lists all of it in one error and **stops before changing anything**: the panel keeps running.
4. **Builds** the new Python runtime in `C:\gamehub\python.new` and checks that it holds exactly
   the locked packages. Then it installs Visual C++, *Server Core App Compatibility* (Server Core
   only), *Server-Media-Foundation* and DirectX if they are needed. Unreal Engine servers use them;
   see [games.md](games.md).
5. **Switches.** It stops `gamehub_service` and copies the application to `C:\gamehub\app` with only
   the files the panel needs to run. Tests, specs, docs, development tools and the installer
   itself are left out (the list is `setup\runtime-exclude.txt`), and leftovers of those from
   earlier versions are removed. **An existing `config.yaml` is never overwritten.** It then puts
   the new runtime in place (`python.new` becomes `python`) and adjusts `config.yaml`: the port
   (the configured one or the next free one) and `paths.*` under `C:\gamehub`. On an update it
   only fills in missing paths and respects the ones you changed. Finally it opens the panel port
   in the firewall (*Game Central Hub* group) and installs the service with the pinned WinSW
   (automatic start, restart on failure).
6. **Finishes.** It starts the service, checks `http://127.0.0.1:<port>/login`, removes what the
   new runtime replaced (`app\.venv`, the old `tools\WinSW.exe`) and cache files no longer
   pinned. It ends with a summary that includes **what games need from Windows**: the same list as
   the panel's System page.

If something fails after stopping the service, the installer puts the previous runtime back and
starts the service again before exiting with an error.

The installer never copies system files into Windows. On Server Core, `dsound.dll` may be
missing, and the summary and the System page say which games it affects
([games.md](games.md#windrose-closes-on-startup-with-rc3221225781)). If the installer asks you to
restart Windows (Visual C++ or Server Core features), restart before starting games.

### Without internet

Run `deploy.bat` on a PC with internet and answer **yes** to *Include the prerequisites*
([deploy.md](deploy.md)). The PC downloads and verifies them into the project's `cache\` and sends
only what the server's cache does not already hold; the installer then downloads nothing it
already has. To make sure the installer itself downloads nothing, run it with `-Offline`:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1 -Offline
```

Offline, if a file is in neither the cache nor the package, the installer lists every missing file
and stops before changing anything. `-Offline` covers the pinned files and the Python packages; the
Server Core features still come from Windows Update unless you give `-ServerCoreAppCompatSource`
and `-MediaFoundationSource` (a Windows ISO or folder). You can also copy the files by hand into
`C:\gamehub\cache\<id>\<version>\<file>`, with the names in `prerequisites.json`. They are
verified like any other.

### Permissions

The panel and the games run as LocalSystem from inside `C:\gamehub`, so the installer gives
**Administrators and SYSTEM full control and nobody else any access**, inherited by everything
inside. This also keeps `config.yaml` (its `secret_key`) and `data\hub.db` away from other local
users. The first update after this change does it once for the whole folder, which can take a few
minutes with large game folders; later updates check it and skip it. If you moved game servers,
backups or data to a folder outside `C:\gamehub`, set the same permissions on it yourself.

Afterwards: log in with `admin / admin`. The panel asks for a new password before anything else
(at least 8 characters, not `admin`). `deploy.bat` can set it for you during the install (it runs
`manage.py secure`, which also sets a new `secret_key`); otherwise set a new `secret_key` in
**Settings** and restart the service.

## Update

Copy the new version of the project and run `setup-server.ps1` again. It keeps `config.yaml`,
`data\`, `gameservers\`, `steamcmd\` and `cache\`. It reuses the Python runtime when neither the
pinned Python nor `requirements.txt` changed, and downloads only what the cache lacks.

**First update to the private Python runtime** (`prerequisites-cache`):

- The panel moves from `app\.venv` to `C:\gamehub\python`, and the service definition is
  rewritten.
- `app\.venv` is removed once the service runs on the new runtime.
- A Python that an earlier version installed on the system is **not** removed. The summary names
  it; uninstall it only if nothing else on the server uses it.
- The `-SkipPythonInstall`, `-PythonInstallerVersion` and `-PythonInstallerUrl` options no longer
  exist: a script that passes them stops at once, before changing anything. The Python version is
  pinned in `prerequisites.json`.
- `setup\redist\` is no longer read; bring the prerequisites with the deploy tool instead.
- A `dsound.dll` an earlier installer copied into `System32` stays where it is.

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
After 5 failed logins for a username from one computer, that username waits 15 minutes on that
computer (after 20 failures from one computer, every username does).

From your PC it is more convenient with `deploy.bat`, which also saves a copy of the previous
version so you can roll back ([deploy.md](deploy.md)).

## Installer options

| Parameter | Use |
|-----------|-----|
| `-InstallRoot "D:\gamehub"` | Base path (default `C:\gamehub`) |
| `-AppDir "D:\gamehub\app"` | Application folder |
| `-ServiceName gamehub_dev` | Service name (useful for a second instance) |
| `-StartPort 9090` | Starting port instead of the one in `config.yaml` |
| `-Offline` | Download nothing: every pinned file and Python package must be in the cache or in the package; Windows features still need Windows Update or the `-...Source` options ([without internet](#without-internet)) |
| `-ServerCoreAppCompatSource "D:\..."` / ISO | Offline source for the App Compatibility FOD |
| `-MediaFoundationSource "D:\..."` | Offline source for Media Foundation |
| `-SkipVcRuntimeInstall`, `-SkipServerCoreAppCompatInstall`, `-SkipMediaFoundationInstall`, `-SkipDirectXInstall` | Don't install that prerequisite (Unreal Engine games may then fail to start) |
| `-SkipServiceStart` | Leave everything ready without starting the service |

## Paths

| Path | Use |
|------|-----|
| `C:\gamehub\app` | Application and `config.yaml` |
| `C:\gamehub\python` | The panel's own Python 3.14.10 and its packages (`runtime.json` says what it was built from) |
| `C:\gamehub\cache` | Verified prerequisites (`<id>\<version>\<file>`) and Python packages (`wheels\`) |
| `C:\gamehub\data` | `hub.db`: users, registered servers, backups |
| `C:\gamehub\gameservers` | Installed game servers |
| `C:\gamehub\gameservers\backups` | ZIP backups; `import\` for backups waiting to be imported |
| `C:\gamehub\steamcmd` | SteamCMD (installed from the panel) |
| `C:\gamehub\logs` | Service logs: `gamehub_service.out.log`, `gamehub_service.err.log` |
| `C:\gamehub\tools` | The service wrapper: the pinned WinSW as `gamehub_service.exe` + `gamehub_service.xml` |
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

The installer creates `C:\gamehub\steamcmd` but doesn't download SteamCMD. Install it in the panel
(**Settings → SteamCMD**, or the button on a server page while it is missing), with `deploy.bat`
option 3, or by hand from the
[official Valve guide](https://developer.valvesoftware.com/wiki/SteamCMD).

## Problems with a game

Exit codes, DLLs missing on Server Core, and ports: [games.md](games.md).
