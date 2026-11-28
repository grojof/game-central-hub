---
type: reference
title: "config.yaml reference"
description: "Every config.yaml key (app, paths, steamcmd), how to generate secret_key and how to change the admin password."
tags: [configuration, security]
audience: operator
related: [setup-production.md, deploy.md]
---

# config.yaml reference

In production the file is `C:\gamehub\app\config.yaml`. Before exposing the panel, change `secret_key` and `default_admin_password`.

Two ways to edit it:

- **Panel's Configuración (settings) page** (`/settings`): `secret_key`, `session_expire_hours`, `paths.servers_base`, `paths.backups`, `paths.data`, `paths.steamcmd` and `steamcmd_auto_detect`. Saving rewrites the YAML (comments are lost). `secret_key` and `paths.data` require restarting the service.
- **By hand** with an editor and `Restart-Service gamehub_service`.

Updates (`setup-server.ps1` / `deploy.bat`) keep the file.

```yaml
app:
  host: "0.0.0.0"
  # IP the panel listens on. 0.0.0.0 = all interfaces.

  port: 9090
  # Web panel port. Read by run.py and the service; running `uvicorn main:app` directly ignores it.
  # If it is taken during installation, setup-server.ps1 uses the next free one and saves it here.

  secret_key: "change-me"
  # Key used to sign session cookies. It MUST be a long, random string.
  # Changing it invalidates all active sessions.
  # Generate one with: python -c "import secrets; print(secrets.token_hex(32))"

  session_expire_hours: 24
  # Login session length in hours (token signature and cookie expiry).

  default_admin_username: "admin"
  default_admin_password: "admin"
  # Credentials of the admin user created on first startup.
  # Once the user exists in the DB, changing these lines does NOT change the password.
  # (There is no password change form in the UI yet; see below)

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
  # For WSL/Linux development change it to a local path, e.g. "./data".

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

## SteamCMD

- `paths.steamcmd`: path to the SteamCMD folder (the executable is `steamcmd.exe`).
- `paths.steamcmd_auto_detect`: if `true`, looks for SteamCMD in common paths.
- `steamcmd.common_paths`: list of candidate paths for auto-detection.
- `steamcmd.installation_guide`: reference URL for installing SteamCMD.

## Generate a secure secret_key

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Example output: `a3f8c2e1d4b7a09f3c2e8d1b4f7a0c3e8d2b5f9a1c4e7b0d3f6a9c2e5b8d1f4`

## Change the admin password

Currently: editing `config.yaml` → `default_admin_password` **only works before the first startup** (when the DB doesn't exist yet).

To change it afterwards, on the server (`C:\gamehub\app`), with the `paths.data` path:

```powershell
cd C:\gamehub\app
.\.venv\Scripts\python.exe -c "import asyncio, database, auth_utils; asyncio.run(database.init_db(r'C:\gamehub\data\hub.db')); u = asyncio.run(database.get_user_by_username('admin')); asyncio.run(database.update_user_password(u['id'], auth_utils.hash_password('NEW_PASSWORD'))); print('OK')"
```

You don't need to restart the service.
