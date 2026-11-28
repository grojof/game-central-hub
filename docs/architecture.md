---
type: explanation
title: "Architecture"
description: "How Game Central Hub works inside: stored server states and jobs, verified SteamCMD installs, detached game processes, reconciliation, database, authentication and frontend."
tags: [architecture, fastapi, htmx, jobs, process-manager]
audience: developer
related: [adding-drivers.md, configuration.md, games.md]
---

# Architecture

## Overview

```mermaid
flowchart TB
    B["Browser<br/>HTMX polling"] --> MW["AuthMiddleware<br/>signed session cookie"]
    MW --> R["routers/<br/>dashboard · servers · backups · logs · settings · system"]
    CLI["manage.py<br/>admin CLI"] --> SS
    R --> SS["core/server_service<br/>what is allowed now"]
    SS --> RT["core/runtime<br/>stored state machine"]
    SS --> J["core/jobs<br/>job records = the lock"]
    SS --> SJ["core/steamcmd_job<br/>verified install"]
    R --> GR["core/game_runs<br/>start · stop · watch"]
    GR --> L["core/launcher<br/>detached start"]
    L --> GP["Game processes<br/>outside the panel's tree"]
    SJ --> SC["SteamCMD"]
    RT --> DB[("hub.db<br/>SQLAlchemy Core · Alembic")]
    J --> DB
    GR --> LOGS[("data/runs · data/jobs<br/>timestamped logs")]
    SJ --> LOGS

    classDef action fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef safeguard fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef data fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef ext fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class R,GR,SJ,L,CLI action
    class MW,SS,RT,J safeguard
    class DB,LOGS data
    class B,GP,SC ext
```

In production everything runs as the `gamehub_service` Windows service (WinSW → `python run.py`).
`manage.py` is an administration CLI that reuses the same modules and the same rules; the deploy
tool (`setup/deploy.ps1`) uses it to secure the panel, install games and restore saves.

## Server state

Every server has one stored state in the `server_runtime` table (`core/runtime.py`), so it survives
panel restarts:

```mermaid
stateDiagram-v2
    [*] --> not_installed
    not_installed --> installing
    installing --> stopped: verified
    installing --> not_installed: failed / cancelled
    stopped --> starting
    stopped --> installing: update / repair
    crashed --> starting
    crashed --> installing
    starting --> running
    starting --> crashed: could not launch
    running --> stopping
    starting --> stopping
    stopping --> stopped
    running --> crashed: ended on its own
    stopped --> not_installed: files gone
```

A transition is one `UPDATE ... WHERE state IN (<allowed origins>)`, so two requests (or the panel
and `manage.py`) racing to move the same server cannot both succeed. A server without a stored state
gets one from what is on disk: a complete app manifest and the driver's `server_executable` mean
`stopped`, otherwise `not_installed` (the generic driver, which installs nothing, starts `stopped`).

## Jobs and the lock (`core/jobs.py`)

Installs, updates and repairs are rows in the `jobs` table (queued, running, succeeded, failed,
cancelled, interrupted) with progress, phase, result and the path of their log. A partial unique
index allows only one queued or running job per server, for every process that uses the database:
the panel and `manage.py` share the lock without files. While a job is active, start, restart,
backup, restore, delete and Workshop downloads of that server are refused with the job named
(`core/server_service.py`, used by the routes and by `manage.py`).

## Verified installs (`core/steamcmd_job.py`)

Facts recorded from real SteamCMD runs (`tests/fixtures/steamcmd/README.md`) shape the runner:

1. `steamcmd +quit` until it exits 0 (exit 7 means "updated itself, relaunching").
2. `+force_install_dir … +login anonymous +app_update <id> [validate] +quit`; `validate` only on a
   first install or a repair.
3. SteamCMD's stdout is buffered until it exits, so live progress and the stall watchdog use
   SteamCMD's own `logs/content_log.txt`, the install folder growing and the manifest's total size.
4. Success needs the English result line, a manifest with `StateFlags` 4 and the server executable.
   Recorded failures (`No subscription`, `Missing configuration`) get their own message; any other
   failure is shown with SteamCMD's words; a session with no result is retried (3 attempts).
5. Every line goes to `data/jobs/<id>.log` with a timestamp.

## Game processes (`core/game_runs.py`, `core/launcher.py`)

Games are launched **detached**: the panel runs a short-lived launcher that starts the game with
`CREATE_BREAKAWAY_FROM_JOB` and exits, so the game is not a descendant of the panel and stopping or
updating the service does not stop it. If the panel runs inside a job that forbids breakaway, the
launcher is started through WMI (`Win32_Process.Create`) instead, outside that job. The launcher
duplicates the game's process handle into the panel, so even a game that dies within a second keeps
its exit code.

The game's console goes to a file. A watcher thread follows that file and the driver's log file
(from the start of this run; a recreated log is read from its first line), writes every line with a
timestamp to `data/runs/<server>/<start>.log`, keeps the last 50 lines and waits on the process
handle. When the game ends it records `stopped` (the panel asked) or `crashed` with the exit code,
a plain-language reason (`core/exit_codes.py`, e.g. `-1` = the game's own error) and the last lines.

**Stop** kills the game and its descendants; graceful shutdown is a later change. A process is only
re-attached or stopped when pid, creation time and executable all match what was recorded, so a pid
reused by another program after a reboot is never touched.

## Reconciliation on start (`core/reconcile.py`)

Before serving requests the panel re-attaches to games that kept running, records the ones that
ended while it was down as crashed, marks jobs whose owner process is gone as interrupted (and stops
their SteamCMD), leaves a job of a live `manage.py` alone, and deletes logs older than 30 days.

## Driver system (`drivers/`)

Each driver implements `GameDriver` (see `drivers/base.py`): `get_start_command`,
`get_backup_paths`, `get_config_schema`, and declares `steam_app_id` and `server_executable` for Steam
games; the panel builds the SteamCMD command itself. Optional hooks: `get_log_path`,
`read_config_file`/`write_config_file`, `pre_start`, `pre_update`, `get_ports`,
`restore_fallback_path`, `pre_restore`, `post_restore`. Details in
[adding-drivers.md](adding-drivers.md). `core/driver_loader` imports every module in `drivers/` that
defines `DRIVER = YourDriver()`.

## Backups (`core/backup_manager.py`, `routers/backups.py`)

Create, upload, import (a folder or ZIP on the server) and restore. The restore plans the destination
of each file (only inside `get_backup_paths()`), rejects duplicates and ZIPs with no recognizable
content, and runs the driver's `pre_restore` / `post_restore` hooks. Usage: [backups.md](backups.md).

## Database (`database.py`, `core/db_schema.py`, `migrations/`)

SQLite through SQLAlchemy Core (synchronous engine; the async functions run in worker threads),
schema versioned with Alembic and upgraded by the panel or `manage.py` at start, after copying the
file to `hub.db.<revision>.bak`. Tables: `users`, `server_instances`, `backups`, `server_runtime`,
`jobs`. The database is `<paths.data>/hub.db` (`C:\gamehub\data\hub.db` in production).

## Operator messages (`core/messages.py`)

Every new operator-facing text is an English template in one catalog with a stable key; code stores
the key and its parameters (crash reasons, job results), so the translation system of the UI
redesign can render them in any language.

## Authentication

`session` cookie signed with `itsdangerous.URLSafeTimedSerializer`. The `AuthMiddleware` in `main.py`
validates it on every request; public routes: `/login`, `/logout`, `/static/*`. The `/ws/*`
WebSockets validate the same cookie before accepting the connection (`routers/logs.py`).

## Templates and frontend

- **Jinja2** for server-side rendering, **Tailwind CSS** compiled to `static/css/tailwind.css`.
- **HTMX** polls the stored state (`/servers/{id}/controls`) and the job (`/install/status`); the
  install area and the last crash are rendered on page load, so a reload never loses them.

## Flow of a typical action: Start

```
User → click "Start"
  → POST /servers/{id}/start
  → core.game_runs.start: refuse if a job is active or the state is not stopped/crashed
  → state starting; driver.pre_start(path); driver.get_start_command(path, config)
  → core.launcher starts the game detached, console → data/runs/<id>/<start>.console.log
  → identity (pid, creation time, exe) stored; state running; watcher thread follows the logs
  → HTML fragment with the new state replaces the status indicator
```
