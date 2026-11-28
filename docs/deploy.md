---
type: how-to
title: "Install, update and set up games with deploy.bat"
description: "Step-by-step guide to the deploy tool: install or update Game Central Hub on a Windows Server (Server Core too) locally or over the network, secure the panel, install a game and restore a save."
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
| **1. En ESTE equipo** (on THIS machine) | On the server itself (Server Core console) | First installation while sitting at the server |
| **2. Servidor remoto por red** (remote server over the network) | On any PC running Windows 10/11 | Install or update without touching the server (asks for IP, user and password) |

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

1. Copy `GameCentralHub_<date>.zip` to the server (USB drive or shared folder) and extract it. On
   Server Core, from PowerShell (in `sconfig`, option 15):

   ```powershell
   Expand-Archive D:\GameCentralHub_2026-11-28.zip -DestinationPath C:\
   cd C:\GameCentralHub
   .\deploy.bat
   ```

2. Choose **1. En ESTE equipo** and then **1. Instalar / Actualizar** (install/update). It takes about 10-20 minutes
   (Python, Visual C++, DirectX, Server Core features, dependencies).
3. When the installation finishes, the tool asks a series of questions (Enter = yes):
   - **Asegurar el panel** (secure the panel): new `admin` password and a random `secret_key`.
   - **Permitir actualizar este servidor desde otro PC** (allow updating this server from another PC): enables WinRM for your local network only
     (or also for a specific IP). That way, next time you use option B from another PC.
   - **Instalar un juego** (install a game): see [Install a game](#install-a-game).
4. If the installer asks you to restart Windows (Server Core features), run
   `Restart-Computer`, open `deploy.bat` again and repeat option 1.

## Option B — Install or update from another PC over the network

1. **Once, on the server**: enable remote management. Any of these works:
   - Option A, step 3, answering *sí* (yes) to "Permitir actualizar este servidor desde otro PC".
   - `sconfig` → **4) Remote management** → **Enable**.
   - `Enable-PSRemoting -Force` in PowerShell.

   Write down the server's IP (`ipconfig`).
2. On the Windows 10/11 PC, extract the ZIP and **double-click `deploy.bat`**. Accept the
   administrator prompt. Console equivalent:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup\deploy.ps1
   ```

3. Choose **2. Servidor remoto por red**, type the IP, the user (`Administrator`) and its
   password. The first time, it asks whether to add the IP to *TrustedHosts*: answer **s** (sí, yes).
4. **1. Instalar / Actualizar**: if nothing is installed, it installs (and asks the same
   questions as option A); if it is already installed, it updates.

From outside the server's network you need port 5985 forwarded on its router and restricted to
your IP (when you enable WinRM with option **R** you can specify that IP), or a VPN. Don't open 5985 to
the whole Internet.

## Install a game

Menu option **3** (or the question at the end of the first installation):

1. Installs SteamCMD if it is missing.
2. Choose the game (Enshrouded by default), the name it will have in the panel and the folder
   (Enter = `C:\gamehub\gameservers\<name>`).
3. Downloads the server with SteamCMD; the output is shown on screen. The first time it is several GB.
4. It asks whether you want to **restaurar una copia de partida** (restore a save backup): give the folder or ZIP **on the machine
   where you run deploy.bat** and, if needed, extra files for the root. Enshrouded example:
   - Folder: `C:\Users\yo\Desktop\Enshrouded\MyWorld\savegame_backup`
   - Extra: `C:\Users\yo\Desktop\Enshrouded\MyWorld\enshrouded_server.json`
   - Or directly an already prepared ZIP, such as `MyWorld_restore_23012026.zip`.
5. Shows the ports you need to forward on the router (e.g. `UDP 17000 -> 192.168.1.50`).
   The driver opens the Windows firewall when the game starts.
6. It asks whether to **arrancar el servidor de juego** (start the game server); it asks for the panel password.

A restore first moves the current save aside (`savegame.pre-restore-<date>`), fixes the bind
IP if it came from another host and leaves the backup in the panel's *Backups* tab. Details in
[backups.md](backups.md).

## Update (every other time)

1. Copy the new version of the project (new ZIP, `git pull`…).
2. `deploy.bat` → local or network mode → **1. Instalar / Actualizar**. You will see `ACTUALIZAR` (update).
3. If games are running it warns you: restarting the panel stops them.
4. If something fails, it offers to roll back right away to the backup it just made.

| Kept | Replaced |
|-------------|--------------|
| `C:\gamehub\app\config.yaml` (port, `secret_key`, paths) | Python code, templates, static files |
| `C:\gamehub\data` (users, registered servers, backups) | Dependencies from `requirements.txt` |
| `C:\gamehub\gameservers` (games, saves, backups) | `gamehub_service` service (same configuration) |
| `C:\gamehub\steamcmd`, `C:\gamehub\app\.venv` | |

Before updating, it saves `C:\gamehub\deploy\backups\app-<date>.zip` (code + `data`); the
last 5 are kept.

## Full menu

| Option | What it does |
|--------|----------|
| 1. Instalar / Actualizar el panel (install/update the panel) | Detects the current state and does what is needed |
| 2. Asegurar el panel (secure the panel) | New `admin` password + random `secret_key`, and restarts the panel |
| 3. Instalar un juego (install a game) | SteamCMD + game server + optional save backup + start |
| 4. Restaurar una copia de partida (restore a save backup) | On an existing game server (it must be stopped) |
| 5. Arrancar un servidor de juego (start a game server) | Starts it through the panel |
| 6. Estado (status) | Version, service, URLs, free disk space, game servers |
| 7. Reiniciar panel (restart panel) | `Restart-Service gamehub_service` |
| 8. Ver logs del panel (view panel logs) | Last lines of `C:\gamehub\logs\*.log` |
| 9. Rollback | Restores a previous `app-<date>.zip` backup |
| R. Habilitar administración remota (enable remote management) | Local mode only: WinRM for your network (and optionally one IP) |

Optional parameters (skip questions): `-Local`, `-ComputerName 192.168.1.50`,
`-UserName Administrator`, `-UseSSL`, `-InstallRoot D:\gamehub`.

Server operations are performed by `C:\gamehub\app\manage.py`, which reuses the panel's
code. You can also use it by hand on the server:

```powershell
cd C:\gamehub\app
.\.venv\Scripts\python.exe manage.py servers
.\.venv\Scripts\python.exe manage.py install-game --id 1            # install or update
.\.venv\Scripts\python.exe manage.py install-game --id 1 --repair   # validate every file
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
| `The WinRM client cannot process the request ... TrustedHosts` | IP not trusted on your PC | Answer **s** to "Anadir a TrustedHosts" (add to TrustedHosts), or use `-UseSSL` |
| `Access is denied` | Wrong user or password. On Spanish-language Windows the built-in account is **`Administrador`**; or the account is an admin but not the built-in one | The tool tries `.\user` and `IP\user` (only two: each failure counts toward the Windows account lockout). On the server, security event **4625** gives the exact reason (`0xC000006A` password, `0xC0000064` user, `0xC0000234` locked out). For non-built-in admin accounts, `LocalAccountTokenFilterPolicy = 1` (option **R** in local mode does this). If that doesn't solve it, install in local mode (option A) |
| `WinRM cannot complete the operation` / timeout | WinRM not enabled or firewall | Step 1 of option B; check with `Test-NetConnection IP -Port 5985` |
| `el panel no esta instalado` (the panel is not installed) in options 2-5 | Option 1 is missing, or it is a version older than `manage.py` | Run option 1 |
| `El servidor de juego esta arrancado` (the game server is running) | A running game is not restored or updated | Stop it in the panel and try again |
| `setup-server.ps1 termino con codigo 1` (setup-server.ps1 exited with code 1) | Installer failure (see output) | During an update, accept the rollback it offers; otherwise, fix the problem and try again |

Manual installation without the tool: [setup-production.md](setup-production.md).
