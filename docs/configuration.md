---
type: reference
title: "config.yaml reference"
description: "Every config.yaml key (app, paths, steamcmd), how to generate secret_key and how to change the admin password."
tags: [configuration, security]
audience: operator
related: [setup-production.md, deploy.md]
---

# config.yaml reference

In production the file is `C:\gamehub\app\config.yaml`. Before exposing the panel, set a new
admin password (the first login asks for it, or `deploy.bat` → *Secure the panel*) and a new
`secret_key`. `default_admin_password` only matters before the first start: the admin user is
created then.

## Which file is used

Every part of the panel (the web app, the `run.py` launcher used by the service, the settings
page, the SteamCMD path it saves and `manage.py`) uses the same file:

1. the path in the `GAMEHUB_CONFIG` environment variable, if it is set and not empty
   (a relative path is resolved against the current folder);
2. otherwise `config.yaml` in the application folder.

The panel's startup log states the file in use (`Using configuration file ...`). Leave
`GAMEHUB_CONFIG` unset in production; it exists so tests and a second development instance can
run on their own configuration.

`GAMEHUB_UNATTENDED=0` turns off the automatic restart after a crash and the nightly maintenance
([games.md](games.md#running-unattended)) for the whole panel. The test suite sets it, because its
games crash and stop on purpose. Leave it unset in production and use each server's **Maintenance**
card instead.

If the file is missing, cannot be read, is not valid YAML or its top level is not a mapping, the
panel does not start: `run.py` (and therefore the service) and `manage.py` exit with code 2 and a
message that names the file and, for YAML errors, the line. The service log
(`C:\gamehub\logs\gamehub_service.err.log`) shows it.

## Editing it

- **Panel's Settings page** (`/settings`): `public_address`, `manage_firewall`, `secret_key`, `session_expire_hours`, `paths.servers_base`, `paths.backups`, `paths.data`, `paths.steamcmd` and `steamcmd_auto_detect`. Saving rewrites the YAML (comments are lost) and keeps any key the panel does not know. The page marks the settings that apply after a restart of the service: the folders and the session settings.
- **Panel's System page** (`/system`, Updates card): `check_updates`.
- Changing `paths.data` requires ticking a confirmation. The database is **not** moved: stop the service, move `hub.db` yourself, then start it again. Otherwise the panel starts with an empty database.
- **By hand** with an editor and `Restart-Service gamehub_service`.

Saves are atomic: the panel writes a temporary file next to `config.yaml` and swaps it in, so the
file always holds either the old or the new settings, never a half-written mix. If the write fails
(for example a full disk or missing permissions), the page says so, the previous settings stay in
effect and no temporary file is left behind.

Updates (`setup-server.ps1` / `deploy.bat`) keep the file.

```yaml
app:
  host: "0.0.0.0"
  # IP the panel listens on. 0.0.0.0 = all interfaces. 127.0.0.1 = this machine only, for example
  # behind an HTTPS proxy such as Caddy (docs/remote-access.md).

  port: 9090
  # Web panel port. Read by run.py and the service; running `uvicorn main:app` directly ignores it.
  # If it is taken during installation, setup-server.ps1 uses the next free one and saves it here.

  secret_key: "change-me"
  # Key used to sign session cookies. It MUST be a long, random string.
  # Changing it invalidates all active sessions.
  # Generate one as shown in "Generate a secure secret_key" below.

  session_expire_hours: 24
  # Login session length in hours (token signature and cookie expiry).

  public_address: "mygames.duckdns.org"
  # Optional. The address players outside your network use: an IP or a host name (DDNS).
  # The server pages show it joined with each game's port, ready to copy. Set it in
  # Settings > Network, by hand or with Detect (see below). Without it the pages say how to set it.

  manage_firewall: true
  # Optional, true when missing. Before each start the panel opens the game's ports in Windows
  # Firewall for that game's program, and removes the rule when the server is deleted. Set it to
  # false (Settings > Network) if you manage the firewall yourself; rules already created stay
  # until their server is deleted.

  check_updates: true
  # Optional, true when missing. Once a day the panel asks GitHub for the latest published version
  # of the panel and shows a notice when there is a newer one (see docs/deploy.md, "Update from the
  # panel"). Nothing about this server is sent. Set it to false (System > Updates) to stop the daily
  # request; Check now still works.

  default_admin_username: "admin"
  default_admin_password: "admin"
  # Credentials of the admin user created on first startup.
  # Once the user exists in the DB, changing these lines does NOT change the password.
  # The panel asks for a new password on the first login; see below.

paths:
  steamcmd: "C:/gamehub/steamcmd"
  # Path to the SteamCMD folder. The expected executable is steamcmd.exe.

  steamcmd_auto_detect: true
  # If the path fails, tries common paths defined in steamcmd.common_paths.

  servers_base: "C:/gamehub/gameservers"
  # Suggested base path when adding new servers (only as the default value in the form).

  backups: "C:/gamehub/gameservers/backups"
  # Folder where backup files (.zip) are stored.

  data: "C:/gamehub/data"
  # Folder for the SQLite database (hub.db). Service logs go to C:/gamehub/logs.

steamcmd:
  installation_guide: "https://developer.valvesoftware.com/wiki/SteamCMD"
  # Official SteamCMD guide.

  common_paths:
    - "C:/gamehub/steamcmd"
    - "C:/steamcmd"
    - "C:/Program Files/SteamCMD"
    - "C:/Program Files (x86)/SteamCMD"
  # Common paths for auto-detection.
```

## Public address and Detect

**Settings > Network** stores the address players outside your network use. It can be an IPv4 or
IPv6 address, or a host name such as a DDNS name (letters, digits, hyphens and dots). A DDNS name
keeps working when your provider changes your IP. An invalid value is refused and nothing is
saved. An empty value clears it.

**Detect** asks `https://1.1.1.1/cdn-cgi/trace` (Cloudflare) once for your public IP and saves it.
It is the only request the panel makes to the internet on its own account: it does not check at
start or on a schedule. (Installing SteamCMD and running it to install games reach Valve, only when
you ask for them.) If the request fails, or the answer is not an address reachable from the internet, the
page says so and keeps the saved value. Enter the address by hand in that case.

Players outside your network also need the game's ports forwarded on your router to this machine.
If they still cannot join, your provider may share one public IP among several customers (CGNAT).
The panel cannot detect that: ask your provider for a public IP.

## SteamCMD

- `paths.steamcmd`: path to the SteamCMD folder (the executable is `steamcmd.exe`).
- `paths.steamcmd_auto_detect`: if `true`, looks for SteamCMD in common paths.
- `steamcmd.common_paths`: list of candidate paths for auto-detection.
- `steamcmd.installation_guide`: reference URL for installing SteamCMD.

## Generate a secure secret_key

On the server, with the panel's own Python (or any Python 3 on your PC):

```powershell
C:\gamehub\python\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

`manage.py secure` (or `deploy.bat` → *Secure the panel*) writes a new one for you.

Example output: `a3f8c2e1d4b7a09f3c2e8d1b4f7a0c3e8d2b5f9a1c4e7b0d3f6a9c2e5b8d1f4`

## Change the admin password

`default_admin_password` is only used to create the admin user on the first start; logging in with
it leads to a page that asks for a new password first. Afterwards change it in the panel:
**Settings → Security** (current password, then the new one twice). Changing it logs out every
other browser.

From the server, without the panel (for example a forgotten password), `deploy.bat` → secure the
panel, or directly:

```powershell
cd C:\gamehub\app
$env:GAMEHUB_NEW_PASSWORD_B64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("NEW_PASSWORD"))
C:\gamehub\python\python.exe manage.py secure
Remove-Item Env:GAMEHUB_NEW_PASSWORD_B64
Restart-Service gamehub_service
```

`manage.py secure` also writes a new `secret_key`, so restart the service afterwards.
