---
type: how-to
title: "Install, update and set up games with deploy.bat"
description: "Step-by-step guide to the deploy tool: install or update Game Central Hub on a Windows Server (Server Core too) locally or over the network, bring the prerequisites to a server without internet, secure the panel, install a game and restore a save."
tags: [deploy, windows-server, server-core, winrm, powershell, production]
audience: operator
related: [setup-production.md, backups.md, games.md, configuration.md]
---

# Install, update and set up games with `deploy.bat`

`deploy.bat` runs the whole process from a single menu: install or update the panel, set its
password, install a game with SteamCMD, restore an old save and start it.
It works on Windows Server with or without a desktop, including **Server Core**.

When it opens, it asks where to work:

| Mode | Where you run `deploy.bat` | When to use it |
|------|-----------------------------|---------------|
| **1. On THIS computer** | On the server itself (Server Core console) | First installation while sitting at the server |
| **2. On a remote server over the network** | On any PC running Windows 10/11 | Install or update without touching the server (asks for IP, user and password) |

```mermaid
flowchart LR
    A["deploy.bat"] --> M{"Where?"}
    M -- "This machine" --> L["Local"]
    M -- "Over the network" --> R["WinRM<br/>IP + user + password"]
    L --> C{"Already installed?"}
    R --> C
    C -- "No" --> I["Install panel<br/>+ prerequisites"]
    C -- "Yes" --> B["Backup"] --> U["Update<br/>keeps everything"]
    I --> S["Secure panel<br/>password + secret_key"]
    S --> G["Install game<br/>SteamCMD + server"]
    G --> P["Restore save<br/>(optional)"]
    P --> J["Start game"]

    classDef action fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef safeguard fill:#dcfce7,stroke:#16a34a,color:#14532d
    class A,L,R,I,U,G,P,J action
    class M,C decision
    class B,S safeguard
```

The tool requests administrator rights by itself and unblocks the files extracted from a
ZIP, so you don't need `Unblock-File` or to change the execution policy.

## Option A — Install while at the server (Server Core)

1. Get the project onto the server. With internet, from PowerShell (on Server Core, `sconfig`
   option 15), as in the [README](../README.md#quick-start):

   ```powershell
   [Net.ServicePointManager]::SecurityProtocol = 'Tls12'
   Invoke-WebRequest https://github.com/grojof/game-central-hub/archive/refs/heads/main.zip -OutFile $env:TEMP\game-central-hub.zip -UseBasicParsing
   Expand-Archive $env:TEMP\game-central-hub.zip C:\gamehub-src
   C:\gamehub-src\game-central-hub-main\deploy.bat
   ```

   Without internet, copy that ZIP from another computer (USB drive or shared folder), extract it
   the same way and use option B from a PC with internet, or answer yes to *Include the
   prerequisites* ([Prerequisites](#prerequisites)).

2. Choose **1. On THIS computer** and then **1. Install / update the panel**. It takes about 10-20
   minutes (the panel's own Python, Visual C++, DirectX, Server Core features, dependencies).
   **Include the prerequisites** (yes by default on a first installation) puts them in the
   package, so the server needs no internet for them: see [Prerequisites](#prerequisites).
3. When the installation finishes, the tool asks a series of questions (Enter = yes):
   - **Secure the panel now**: new `admin` password and a random `secret_key`.
   - **Allow updating this server from another PC**: enables WinRM for your local network only
     (or also for a specific IP). That way, next time you use option B from another PC.
   - **Install a game now**: see [Install a game](#install-a-game).
4. If the installer asks you to restart Windows (Server Core features), run
   `Restart-Computer`, open `deploy.bat` again and repeat option 1.

## Option B — Install or update from another PC over the network

1. **Once, on the server**: enable remote management. Any of these works:
   - Option A, step 3, answering *yes* to "Allow updating this server from another PC".
   - `sconfig` → **4) Remote management** → **Enable**.
   - `Enable-PSRemoting -Force` in PowerShell.

   Write down the server's IP (`ipconfig`).
2. On the Windows 10/11 PC, extract the ZIP and **double-click `deploy.bat`**. Accept the
   administrator prompt. Console equivalent:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup\deploy.ps1
   ```

3. Choose **2. On a remote server over the network**, type the IP, the user and its password.
   The suggested user is `Administrador` (Spanish Windows) until you save another one; on an
   English Windows it is `Administrator`. The first time, it asks whether to add the IP to *TrustedHosts*: answer **y**.
4. **1. Install / update the panel**: if nothing is installed, it installs (and asks the same
   questions as option A); if it is already installed, it updates.

## Prerequisites

Every third-party file the server needs is pinned in `prerequisites.json` with its version,
official address and SHA256:

- the embeddable Python 3.14.10 and pip;
- Visual C++ 2015-2022 x64;
- DirectX June 2010;
- WinSW;
- the Python packages of `requirements.txt` (the wheelhouse), checked against the hashes in the lock.

When you answer **yes** to *Include the prerequisites*:

1. The PC downloads them into the project's `cache\`, verifying each one. The project does not
   need a Python for this: it uses the downloaded embeddable Python.
   Files already there and still matching are not downloaded again.
2. It asks the server which of them its own cache (`C:\gamehub\cache`) already holds, verified,
   and puts only the others in the package (`prerequisites\`).
3. The server verifies them again, keeps them in its cache and installs offline from there.

A download that fails on the PC stops the deploy with the file's name: no partial package is sent.
Answer **no** when the server has internet: it then downloads what its cache lacks by itself.
Files left in the old `setup\redist\` folder are no longer used or sent.

From outside the server's network you need port 5985 forwarded on its router and restricted to
your IP (when you enable WinRM with option **R** you can specify that IP), or a VPN. Don't open 5985 to
the whole Internet.

## Install a game

Menu option **3** (or the question at the end of the first installation):

1. Installs SteamCMD if it is missing.
2. Choose the game (Enshrouded by default), the name it will have in the panel and the folder
   (Enter = `C:\gamehub\gameservers\<name>`).
3. Downloads the server with SteamCMD; the output is shown on screen. The first time it is several GB.
4. It asks whether you want to **restore an old save copy**: give the folder or ZIP **on the
   machine where you run deploy.bat** and, if needed, extra files for the root. Enshrouded example:
   - Folder: `C:\Users\yo\Desktop\Enshrouded\MyWorld\savegame_backup`
   - Extra: `C:\Users\yo\Desktop\Enshrouded\MyWorld\enshrouded_server.json`
   - Or directly an already prepared ZIP, such as `MyWorld_restore_23012026.zip`.
5. Shows the ports you need to forward on the router (e.g. `UDP 17000 -> 192.168.1.50`).
   The panel opens them in Windows Firewall when the game starts, unless that is turned off in
   Settings > Network ([games.md](games.md#how-players-connect)).
6. It asks whether to **start the game server now**; it asks for the panel password.

A restore first moves the current save aside (`savegame.pre-restore-<date>`), fixes the bind
IP if it came from another host and leaves the backup in the panel's *Backups* tab. Details in
[backups.md](backups.md).

## Update from the panel

When a new version is published ([releasing.md](releasing.md)), every page of the panel shows
"Version X.Y.Z of the panel is available". In **System → Updates**:

1. Read what is new, and press **Update to X.Y.Z**, then confirm.
2. The panel downloads the version from GitHub and checks that it is exactly the published one
   (SHA256). It saves a copy of the current version, then installs the new one with the same
   installer `deploy.bat` uses.
3. The panel restarts for about a minute; the games keep running. The page waits and then shows
   how it went, with the path of the update log (`C:\gamehub\logs\update-<date>.log`).

If the installation fails, or the new version does not answer within 2 minutes, the previous
version is put back by itself and started again. If even that does not answer, the database is
also put back from the copy made before the update; the one the new version left is kept as
`data\hub.db.failed-update`. The page says what happened. Nothing is changed when the download
does not match what GitHub published, or when the version would go back to an older database than
the installation has (for example, a server installed from a git checkout offered an older release).

**"unable to get local issuer certificate" on Detect or Check now.** The panel checks certificates
the way Windows does. A panel older than 1.1.0 did not: on a freshly installed server, it could not
find a root certificate Windows had not downloaded yet. Update that panel with `deploy.bat`, or let
Windows fetch the roots once from PowerShell on the server:

```powershell
Invoke-WebRequest -UseBasicParsing https://1.1.1.1/cdn-cgi/trace | Out-Null
Invoke-WebRequest -UseBasicParsing https://api.github.com | Out-Null
```

- **When it refuses:**
  - while an install, update or repair of a game runs;
  - while another update runs;
  - without enough disk space;
  - when the panel does not run as its Windows service.

  It says which.
- **The daily check:** the panel asks GitHub once a day for the latest version; nothing about the
  server is sent. Turn it off in **System → Updates** (`app.check_updates` in
  [configuration.md](configuration.md)); **Check now** still works.
- **When to use `deploy.bat` instead:**
  - for a server without internet access;
  - to install a version that is not published (a git checkout);
  - to go back to an earlier copy: option 9 lists the copies made before every update, from the
    panel or from `deploy.bat`.

## Update with deploy.bat

1. Copy the new version of the project (new ZIP, `git pull`…).
2. `deploy.bat` → local or network mode → **1. Install / update the panel**. You will see `UPDATE`.
3. If games are running it lists them: they keep running while the panel restarts.
4. If something fails, it offers to roll back right away to the backup it just made.

| Kept | Replaced |
|-------------|--------------|
| `C:\gamehub\app\config.yaml` (port, `secret_key`, paths) | Python code, templates, static files |
| `C:\gamehub\data` (users, registered servers, backups) | `C:\gamehub\python`, only when the pinned Python or `requirements.txt` changed |
| `C:\gamehub\gameservers` (games, saves, backups) | `gamehub_service` service (same configuration) |
| `C:\gamehub\steamcmd`, `C:\gamehub\cache` | |

Before updating, it saves `C:\gamehub\deploy\backups\app-<date>.zip` (code + `data`); the
last 5 are kept.

## Full menu

| Option | What it does |
|--------|----------|
| 1. Install / update the panel | Detects the current state and does what is needed |
| 2. Secure the panel | New `admin` password + random `secret_key`, and restarts the panel |
| 3. Install a game | SteamCMD + game server + optional save copy + start |
| 4. Restore a save copy | On an existing game server (it must be stopped) |
| 5. Start a game server | Starts it through the panel |
| 6. State | Version, service, URLs, free disk space, game servers |
| 7. Restart the panel | `Restart-Service gamehub_service` |
| 8. Show the panel logs | Last lines of the two most recent files in `C:\gamehub\logs` |
| 9. Roll back | Restores a previous `app-<date>.zip` backup of `app\` (and optionally `data\`). It does not restore `C:\gamehub\python` or the service: if that version needs other dependencies, run option 1 from that version of the code |
| R. Enable remote management | Local mode only: WinRM for your network (and optionally one IP) |

Optional parameters (skip questions): `-Local`, `-ComputerName 192.168.1.50`,
`-UserName Administrator`, `-UseSSL`, `-Port 5986` (WinRM port), `-InstallRoot D:\gamehub`,
`-ServiceName gamehub_dev` (a second instance), `-KeepAppBackups 5` (how many `app-<date>.zip`
copies to keep). The tool remembers the last server, user and transport (never the password) in
`%APPDATA%\GameCentralHub\deploy.json`.

Server operations are performed by `C:\gamehub\app\manage.py`, which reuses the panel's
code, run with the panel's own Python (`C:\gamehub\python\python.exe`; on a server not yet
updated to it, `app\.venv`). You can also use it by hand on the server:

```powershell
cd C:\gamehub\app
C:\gamehub\python\python.exe manage.py servers
C:\gamehub\python\python.exe manage.py install-game --id 1            # install or update
C:\gamehub\python\python.exe manage.py install-game --id 1 --repair   # validate every file
C:\gamehub\python\python.exe manage.py prerequisites                  # what games need from Windows
```

`install-game` runs the same verified install as the panel's **Install / Update** button and shares
its lock: while the panel installs that server it stops with "An install is already in progress"
and does not start SteamCMD (and the other way round). It prints the phase and progress, the path of
the job log (`C:\gamehub\data\jobs\<id>.log`), and exits with code 0 only when the game is verified
on disk.

## Optional — WinRM over HTTPS

Avoids *TrustedHosts* and encrypts with TLS. On the server:

```powershell
$cert = New-SelfSignedCertificate -DnsName $env:COMPUTERNAME -CertStoreLocation Cert:\LocalMachine\My
New-Item -Path WSMan:\localhost\Listener -Transport HTTPS -Address * -CertificateThumbPrint $cert.Thumbprint -Force
New-NetFirewallRule -DisplayName "WinRM HTTPS" -Direction Inbound -Protocol TCP -LocalPort 5986 -RemoteAddress "YOUR_PUBLIC_IP" -Action Allow
```

On your PC: `powershell -ExecutionPolicy Bypass -File .\setup\deploy.ps1 -UseSSL`.

## Common problems

| Symptom | Cause | Solution |
|---------|-------|----------|
| `The WinRM client cannot process the request ... TrustedHosts` | IP not trusted on your PC | Answer **y** to "Add <server> to TrustedHosts?", or use `-UseSSL` |
| `Access is denied` | Wrong user or password. On Spanish-language Windows the built-in account is **`Administrador`**; or the account is an admin but not the built-in one | The tool tries `.\user` and `IP\user` (only two: each failure counts toward the Windows account lockout). On the server, security event **4625** gives the exact reason (`0xC000006A` password, `0xC0000064` user, `0xC0000234` locked out). For non-built-in admin accounts, `LocalAccountTokenFilterPolicy = 1` (option **R** in local mode does this). If that doesn't solve it, install in local mode (option A) |
| `WinRM cannot complete the operation` / timeout | WinRM not enabled or firewall | Step 1 of option B; check with `Test-NetConnection IP -Port 5985` |
| `the panel is not installed on this server` in options 2-5 | Option 1 is missing, or it is a version older than `manage.py` | Run option 1 |
| `The game server is running. Stop it from the panel before ...` | A running game is not restored or updated | Stop it in the panel and try again |
| `setup-server.ps1 ended with code 1` | Installer failure (see output) | During an update, accept the rollback it offers; otherwise, fix the problem and try again |

Manual installation without the tool: [setup-production.md](setup-production.md).
