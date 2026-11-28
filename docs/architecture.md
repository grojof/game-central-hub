---
type: explanation
title: "Architecture"
description: "How Game Central Hub works inside: FastAPI, process manager, drivers, database, authentication and frontend."
tags: [architecture, fastapi, htmx, process-manager]
audience: developer
related: [adding-drivers.md, configuration.md]
---

# Architecture

## Overview

```mermaid
flowchart TB
    B["Browser<br/>HTMX + WebSocket"] --> MW["AuthMiddleware<br/>signed session cookie"]
    MW --> R["routers/<br/>dashboard · servers · backups · logs · settings · system"]
    R --> PM["core/process_manager<br/>Popen + threads, log buffer"]
    R --> BM["core/backup_manager<br/>create · import · plan_restore"]
    R --> DL["core/driver_loader<br/>auto-discovers drivers/"]
    R --> DB[("database.py<br/>SQLite · paths.data/hub.db")]
    DL --> DRV["drivers/<br/>enshrouded · windrose · conan_exiles_enhanced · generic"]
    PM --> GP["Game processes<br/>and SteamCMD processes"]

    classDef action fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef safeguard fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef data fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef ext fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class R,PM,BM,DL,DRV action
    class MW safeguard
    class DB data
    class B,GP ext
```

In production everything runs as the `gamehub_service` Windows service (WinSW → `python run.py`).
`manage.py` is an administration CLI that reuses the same modules (DB, drivers,
backups, SteamCMD); `setup/deploy.ps1` uses it to secure the panel, create and install
game servers and restore saves without going through the web.

## Components

### ProcessManager (`core/process_manager.py`)

It is the heart of the system. For each managed server it keeps:
- The game's `subprocess.Popen` and a *watcher* thread that detects when it exits
- A stdout reader thread, or a *tail* thread on the log file if the driver sets `uses_stdout() = False`
- A circular buffer of 500 log lines
- A set of queues (`asyncio.Queue`) — one per connected WebSocket client

Each new line is added to the buffer and published to the queues with `loop.call_soon_threadsafe`; the WebSockets send it to the browser in real time. Using `Popen` + threads instead of `asyncio.create_subprocess_exec` makes it work with any event loop on Windows (asyncio, winloop or `--reload`).

**Stop** = `terminate()` of the process tree and `kill()` after 10 s. There is no clean shutdown via stdin (`get_stop_input()` exists in the interface but is not used yet).

Installation processes (SteamCMD) use a virtual ID = `100000 + instance_id` so their logs don't mix with the actual server.

### Driver system (`drivers/`)

Each driver implements `GameDriver` (see `drivers/base.py`):

```
get_start_command(install_path, config) → list[str]
get_backup_paths(install_path)          → list[str]
get_config_schema()                     → list[ConfigField]
get_install_command(steamcmd, path)     → list[str] | None
read_config_file(install_path)          → dict
write_config_file(install_path, config) → None
```

Optional hooks: `uses_stdout`, `get_log_path`, `pre_start`, `pre_update`, `restore_fallback_path`, `pre_restore`, `post_restore`. Full list in [adding-drivers.md](adding-drivers.md).

### Backups (`core/backup_manager.py`, `routers/backups.py`)

Create, upload, import (a folder or ZIP on the server) and restore. The restore first plans the destination of each file (only inside `get_backup_paths()`), rejects duplicates and ZIPs with no recognizable content, and then runs the driver's `pre_restore` / `post_restore` hooks. Usage: [backups.md](backups.md).

The `driver_loader` scans `drivers/` at startup and imports any module that has `DRIVER = YourDriver()`. There is no manual registration.

### Database (`database.py`)

SQLite with three tables:
- `users` — panel login credentials
- `server_instances` — registered servers (name, driver, path, JSON config)
- `backups` — record of the backups created

The DB is `<paths.data>/hub.db` (`C:\gamehub\data\hub.db` in production).

### Authentication

`session` cookie signed with `itsdangerous.URLSafeTimedSerializer` (HMAC-SHA1).  
The `AuthMiddleware` in `main.py` validates the cookie on every request. Public routes: `/login`, `/logout`, `/static/*`. The `/ws/*` WebSockets skip the middleware but validate the same cookie before accepting the connection (`routers/logs.py`).

### Templates and frontend

- **Jinja2** for server-side rendering
- **Tailwind CSS** compiled to `static/css/tailwind.css` with `tools/tailwindcss.exe` (no CDN; works without internet)
- **HTMX** for interactivity (start/stop buttons, polling of the online/offline status and of the controls); backups use `fetch` + `htmx.process`
- **Native WebSocket** for the real-time log console

## Flow of a typical action: Start

```
User → click "Start"
  → HTMX POST /servers/{id}/start
  → router reads the instance from the DB
  → gets the driver by name
  → driver.pre_start(path)                  (cleanup, DLLs, firewall…)
  → driver.get_start_command(path, config) → ["...\enshrouded_server.exe"]
  → process_manager.start(id, cmd, cwd, log_path=driver.get_log_path(path))
  → subprocess.Popen(...) + reader/watcher/tail threads
  → returns an HTML fragment with the new status
  → HTMX replaces the status indicator on the page
```
