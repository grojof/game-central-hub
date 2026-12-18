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
    B["Browser<br/>htmx · live streams (SSE)"] --> MW["AuthMiddleware<br/>signed session cookie"]
    MW --> R["routers/<br/>dashboard · servers · live · backups · settings · system"]
    CLI["manage.py<br/>admin CLI"] --> SS
    R --> SS["core/server_service<br/>what is allowed now"]
    SS --> RT["core/runtime<br/>stored state machine"]
    SS --> J["core/jobs<br/>job records = the lock"]
    SS --> SJ["core/steamcmd_job<br/>verified install"]
    R --> GR["core/game_runs<br/>start · stop · watch"]
    SCH["core/scheduler · core/maintenance<br/>nightly maintenance"] --> SS
    GR -- "crash" --> SS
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
    class R,GR,SJ,L,CLI,SCH action
    class MW,SS,RT,J safeguard
    class DB,LOGS data
    class B,GP,SC ext
```

In production everything runs as the `gamehub_service` Windows service (WinSW →
`C:\gamehub\python\python.exe -u run.py`), with the panel's own embeddable Python, built by the
installer from files pinned in `prerequisites.json` ([Prerequisites](#prerequisites-prerequisitesjson-coreprerequisitespy)).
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

**Stop** first asks the game to close. A driver with a way of its own (`request_close`, such as
Bellwright's admin connection) is asked that way first. Otherwise, or if that request is not
accepted, `core/console_signal.py` starts a short-lived helper (the panel's Python, isolated, with no
console of its own) that attaches to the game's console and sends Ctrl+Break to its process group.
Only if the game is still running `stop_grace_s` seconds after the stop began (60 s by default) are it
and its descendants ended by force. The run log says which
happened. Stop answers at once and does this on a thread; deleting a server ends the game without
waiting. If the panel stops while a game is stopping, the stop is finished when the panel
re-attaches to it, without Ctrl+Break after a refused own request (the game may be saving).

**Environment of a game.** A driver can give environment variables for its game
(`get_start_environment`), for secrets that must stay off the command line. The launcher adds them
to its own environment for that process only. The run log lists their names, never their values.
They are kept with the run in `server_runtime.run_env` (cleared when the run ends) so the game's own
close request still works after a panel restart. A WMI launch request file is deleted by the
launcher as soon as it has read it, and any left over is removed when the panel starts. A process is only re-attached or stopped when pid, creation time and executable
all match what was recorded, so a pid reused by another program after a reboot is never touched.

**Automatic restart.** When a game crashes, the watcher calls `game_runs.on_crash`, which the
lifespan sets to `server_service.auto_restart`. If the server's restart is on, that waits 10 s and
starts it through the same `server_service.start` as the Start button (firewall included), unless
the operator acted meanwhile. The 3rd crash within 10 minutes leaves it crashed, with a note: the
guard is in memory, so a panel restart resets it. The note (`server_runtime.restart_note`, a stored
message) shows on the server page until the next start or stop.

**Nightly maintenance.** The lifespan starts `core/scheduler.run`, an asyncio task that every 30 s
runs `core/maintenance.run_due` in a thread. Slots are local wall-clock times without a zone, so
daylight saving needs no zone data. Each due server's slot is recorded first (it never runs twice),
then one server at a time is stopped cleanly, backed up as automatic, pruned to its
`keep_auto_backups` and started again. A job skips it, and a failed backup still starts the game
again. The result is a stored message on `server_instances`. With `GAMEHUB_UNATTENDED=0` (the test
suite) neither the restart nor the scheduler runs.

## Reconciliation on start (`core/reconcile.py`)

Before serving requests the panel re-attaches to games that kept running, records the ones that
ended while it was down as crashed, marks jobs whose owner process is gone as interrupted (and stops
their SteamCMD), leaves a job of a live `manage.py` alone, and deletes logs older than 30 days. The
games that ended are then started again, each on its own thread, if their automatic restart is on
(`server_service.restart_after_panel`).

## Driver system (`drivers/`)

Each driver implements `GameDriver` (see `drivers/base.py`): `get_start_command`,
`get_backup_paths`, `get_config_schema`, and declares `steam_app_id` and `server_executable` for Steam
games; the panel builds the SteamCMD command itself. Optional hooks: `get_log_path`,
`read_config_file`/`write_config_file`, `pre_start`, `pre_update`, `get_connection`,
`restore_fallback_path`, `pre_restore`, `post_restore`. Details in
[adding-drivers.md](adding-drivers.md). `core/driver_loader` imports every module in `drivers/` that
defines `DRIVER = YourDriver()`.

## How players connect (`core/connection.py`)

`get_connection(install_path, config)` says how players reach a server: its ports (protocol, number,
purpose), an invite code, or that the panel does not know (`Connection(known=False)`, the default).
`get_ports()` is a thin wrapper used by `manage.py`.

`core/connection.py` adds the addresses:

- `local_addresses()`: the machine's IPv4 addresses on interfaces that are up, without loopback and
  link-local; the address of the default route first. A specific LAN `app.host` gives only that one.
- `with_port()`: `address:port`, or `[address]:port` for IPv6. This is exactly what the Copy buttons
  copy.
- `public_address()`: validates the public address setting (an IP or a host name).
- `detect_public_address()`: one of the panel's two requests to the internet besides SteamCMD
  (which it downloads and runs only when the operator installs SteamCMD or a game; the other is
  the update check, see [Updating the panel](#updating-the-panel-coreupdatespy-setupupdate-panelps1)),
  made only from the Detect button in the settings: one HTTPS GET to `https://1.1.1.1/cdn-cgi/trace` (certificate
  verified, 5 s timeout, at most 4 KB read). The answer is accepted only if it is an address the
  internet can reach. The test suite fails any connection that leaves the machine.

**Windows Firewall (`core/firewall.py`).** Before each start, `core/game_runs.start` makes the
server's rules match the ports its driver declares: one inbound allow rule per protocol, named
`Game Central Hub - server <id> (UDP|TCP)`, limited to the executable it launches, replaced
(delete, then add) on every start. Deleting the server removes them. `netsh` runs only through
`firewall.RUNNER`. A failure never stops the start: it is written to the run log and kept as the
runtime `notice`, which the server page shows with the ports to open by hand. `app.manage_firewall`
(Settings → Network) turns it off. Drivers never touch the firewall. The installer removes the
`GameHub Enshrouded UDP *` rules of earlier versions.

The server page shows this in the *How to connect* block. It also shows a step guide for new
servers (`core/guide.py`): install, configure, open the ports, start. The guide is worked out from
the real state, and the ports step from the operator's confirmation (`ports_confirmed_at`).

## Live updates and the console (`routers/live.py`, `core/live.py`, `core/tail.py`)

- **Streams.** The dashboard (`GET /events`) and the server page (`GET /servers/{id}/events`) each
  open one Server-Sent Events stream.
  - Every second the stream reads the stored state and the job and renders the same partials the
    normal routes return. It sends an event only when the HTML changes: at once for a new state, at
    most every 5 s when only the CPU and memory figures changed.
  - Changes made by another browser, `manage.py` or the game itself arrive the same way, because
    they are all in the database.
- **Page side.** `liveUpdates()` in `static/js/panel.js` swaps each event into its element. It
  closes the stream while the tab is hidden, and reopens it for a fresh snapshot. If the stream
  fails, it asks a normal route once, so a 401 still takes the page to the login. It then polls the
  old routes (5 s) with a "delayed" note and retries the stream after 5, 10, 20, 40, 60 s.
- **Limits.**
  - `core/live.py` allows 4 open streams per session and 32 in total; more get 503, which the page
    treats as "poll".
  - The session is checked when a stream opens (401 without one) and again at every 15 s
    keep-alive. When it has ended, the stream sends `session` and closes.
  - `run.py` gives uvicorn a 5 s graceful shutdown, so open pages never hold a stopping service.
- **Console.** It is live only on request: `GET /servers/{id}/console/stream?source=game|console`.
  - It sends the last 200 lines, then only the bytes appended, read every 0.5 s.
  - It answers `missing` until the file exists, and `paused` after 30 minutes.
  - The page (`liveConsole()`) pauses on a hidden tab, on leaving the page and after 10 minutes
    without activity. It keeps at most 2,000 lines and inserts them as text.
- **Reading files (`core/tail.py`).** No file is read whole.
  - `last_lines()` reads backwards from the end in 64 KiB blocks, up to 256 KiB.
  - `Follower` reads only what was appended, 64 KiB at a time. It follows a replaced or emptied
    file from its start, cuts lines over 8 KiB, and jumps to the latest output when more than 1 MiB
    is pending, saying how much it skipped.
  - The run watcher uses the same `Follower`, with no limit and no skipping, so the run log keeps
    every line.
- **Sources and downloads (`core/console.py`).**
  - The sources are the game's own log (the driver's `get_log_path`, inside the install folder) and
    the captured console output of the last run (inside `<data>/runs/<id>`). Paths are resolved, so
    a link out of those folders is refused.
  - Downloads (`/console/download`, `?download=1` on the run and job logs) send the file as it is
    when the download starts, in blocks, named `<server>-<source>-<date>.log`. A file the game keeps
    locked gets a 409 with the reason.

## Prerequisites (`prerequisites.json`, `core/prerequisites.py`)

`prerequisites.json` (repository root, copied with the application) is the one list of third-party
files and of what games need from Windows:

- **`downloads`**: the files the installer and the deploy tool may fetch, each with its version,
  official address and SHA256. They are read by `setup/prerequisites.ps1`, shared by
  `setup-server.ps1` and `deploy.ps1`, which hashes a file every time it uses it and keeps verified
  files in `C:\gamehub\cache`.
- **`game_prerequisites`**: what games need from Windows, and how to check each one (files in
  `System32`, or the Visual C++ version in the registry).

`core/prerequisites.py` runs those checks on each view of the **System** page. They cost
microseconds: no network and no subprocess. Drivers declare the ids they need
(`GameDriver.prerequisites`), which gives each entry its "needed by". `manage.py prerequisites`
prints the same report in English, and the installer shows it at the end of its summary.

The installer obtains and verifies everything, and builds the new runtime in `python.new`, while the
panel keeps running. Only then does it stop the service and swap the runtime in. It never copies
system files into Windows. It makes the installation folder writable only by Administrators and
SYSTEM, because the panel and the games run as LocalSystem from it.

## Backups (`core/backup_manager.py`, `routers/backups.py`)

Create, upload, import (a folder or ZIP on the server) and restore. `server_service.create_backup`
makes a backup for the Create backup button and for the maintenance, which marks its backups
`is_auto` and prunes only those (`server_service.prune_auto_backups`). The restore plans the destination
of each file (only inside `get_backup_paths()`), rejects duplicates and ZIPs with no recognizable
content, and runs the driver's `pre_restore` / `post_restore` hooks. Usage: [backups.md](backups.md).

## Game updates and disk space (`core/game_updates.py`, `core/disk.py`)

- **The build on Steam.** `game_updates.fetch_build` runs one SteamCMD session,
  `+login anonymous +app_info_update 1 +app_info_print <id> +quit`, on the jobs' runner and stall
  guard, and reads `depots -> branches -> public -> buildid` from the VDF it prints. Each depot's
  `manifests -> public` is a manifest id, not the build; the recorded real output is
  `tests/fixtures/steamcmd/app-info-2278520.txt`. The installed build is the manifest's `buildid`.
  An update is pending when Steam's build is later.
- **When.** On each scheduler tick `check_one_due` checks at most one installed Steam server whose
  last check is a day old, and none while any job runs (two SteamCMD sessions on one SteamCMD folder
  can collide). Check now on the server page runs one at once. The result (`game_build_latest`,
  `game_checked_at`, `game_check_error`) is stored on `server_instances` (migration 0007).
- **The maintenance.** Before stopping the game, `maintenance.run` checks again (when
  `auto_update_game` is on). After the backup, a pending update runs as an `update` job, created by
  `server_service.prepare_install` and run in the maintenance's own thread. A failed or refused
  update still starts the game, and the result says why. No update is installed without that
  maintenance's backup.
- **Disk space.** `core/disk.py` lists the drives of the games, backups and data folders, each
  once, and calls a drive low below 10 GB or 10 % free. The dashboard and System show those drives.
  `prepare_install` refuses a job below 2 GB free on the server's drive. Backups are not checked:
  they hold only saves and settings.

## Updating the panel (`core/updates.py`, `setup/update-panel.ps1`)

**HTTPS.** The panel's own requests go through `core/https.py`:
- Detect;
- the update check and download;
- the SteamCMD download.

It verifies certificates with `truststore`, which hands the chain to Windows. That is the same
check a browser does, including fetching a root the store does not hold yet. Python's own context
only reads the roots already installed, which on a fresh Windows Server made these requests fail.

A version is published from a tag `vX.Y.Z` (`.github/workflows/release.yml`). `setup/build-release.ps1`
builds `game-central-hub-X.Y.Z.zip` with the deploy package rules (`setup/package.ps1`) and a
`VERSION` file, and GitHub records its SHA256 as the asset's `digest` ([releasing.md](releasing.md)).
The panel's version is that file (`core/version.py`), or "development build" when there is none.

- **The check.** Once a day on the scheduler's tick (`updates.check_if_due`, unless `app.check_updates`
  is false) and on Check now, `updates.check` sends one GET to the fixed
  `https://api.github.com/repos/grojof/game-central-hub/releases/latest`:
  - with a generic User-Agent, verified TLS, a 10 s timeout and a 1 MB read;
  - only a `vX.Y.Z` release with the asset `game-central-hub-X.Y.Z.zip` and a `sha256:` digest
    counts.

  The result goes to `data/update-check.json`. A newer version gives a notice on every page (the
  `update_notice` template global) and the Updates card in System.
- **Update.** `updates.start_update` refuses, changing nothing, while a job runs, while another
  update runs, when the panel is not the `gamehub_service` service's process, or without three
  times the package size free. Then it:
  1. downloads the asset (HTTPS from `github.com` or `*.githubusercontent.com` only, cut off at the
     published size) and checks its SHA256;
  2. checks the entries (none outside the folder; `VERSION` is the release; the installer and the
     updater are present) and unpacks it into `deploy/updates/staging-X.Y.Z`;
  3. backs up `app` and `data` into `deploy/backups/app-<stamp>.zip` in `deploy.ps1`'s layout (the
     database through SQLite's backup API), keeping 5;
  4. writes `data/update-result.json` as `running`;
  5. starts `setup/update-panel.ps1` of the new version through `core/game_process.launch`, outside
     the service's job like a game, with its console in `logs/update-<stamp>.log`.
- **The refusal to go back.** `unpack` also refuses a package whose newest migration
  (`migrations/versions`, read as text) is older than the installed database's revision
  (`database.current_revision`).
- **The updater** runs the new version's `setup-server.ps1`, then waits up to 2 minutes for the
  panel to answer on its port: the panel passes `-Port`, and an older panel that does not is covered
  by reading the port from `config.yaml`. On failure, or with no answer, it:
  1. stops the service and restores the backup's `app/` entries;
  2. starts the service in a `finally` and waits again;
  3. if the panel still does not answer, does the same with `data/hub.db`, keeping the new one as
     `hub.db.failed-update`;
  4. records `succeeded` or `failed` with the reason. The waiting page polls `GET /system/update/status` until there is
  an outcome; a `running` result whose updater process is gone is shown as interrupted.
- **In tests,** `updates.OPEN`, `updates.LAUNCH` and `updates.APP_DIR` are replaced by autouse
  barriers (`tests/fakes/fake_github.py` serves a recorded real GitHub answer).

## Database (`database.py`, `core/db_schema.py`, `migrations/`)

SQLite through SQLAlchemy Core (synchronous engine; the async functions run in worker threads),
schema versioned with Alembic and upgraded by the panel or `manage.py` at start, after copying the
file to `hub.db.<revision>.bak`. Tables: `users`, `server_instances`, `backups`, `server_runtime`,
`jobs` (`server_instances.ports_confirmed_at` since migration 0004; the maintenance settings and
results on `server_instances`, `auto_restart` turned on and `server_runtime.restart_note` since 0006,
which adds columns with plain `ALTER TABLE ADD COLUMN`: a batch would rebuild `server_instances` and,
with foreign keys on, delete the rows that reference it). The database is `<paths.data>/hub.db` (`C:\gamehub\data\hub.db` in production).

## Languages (`core/i18n.py`, `locales/`)

Every text the web panel shows comes from a catalog: `locales/en.toml` is the source, `es.toml` the
Spanish translation, one TOML file per language (keys grouped in tables, `{name}` placeholders,
plural entries with CLDR categories). Tests fail when a translation is missing, empty or changes a
placeholder, when code uses an unknown key, or when a page shows text that is not in the catalogs
(a pseudo language renders every page). How to translate: [translating.md](translating.md).

- **Which language:** the user's saved choice (`users.language`), then the `lang` cookie (before
  login), then the browser's `Accept-Language` (Babel's negotiation), then English. `POST
  /language` saves the selector's choice; every page declares `<html lang>` (`core/web.py`).
- **Where texts are produced:** templates call `t('key')` (one shared Jinja environment with the
  `fmt_datetime`, `fmt_size`, `fmt_number` and `fmt_percent` filters, all Babel); route fragments
  call `i18n.t(lang, ...)`; page scripts call `t('js.key')` (`static/js/panel.js` reads the `js.*`
  texts the page embeds and picks plurals with `Intl.PluralRules`).
- **Stored messages** (`core/messages.py`): crash reasons, job results and refusals are stored as
  key + parameters and rendered for each reader; a key a later version removed is shown as a
  generic text with its details. `manage.py` prints the English rendering.
- **Game drivers** keep their English texts in the driver file; translations use derived keys
  (`driver.<driver>.field.<key>.label`, ...) (`core/driver_texts.py`).

## Refusals and errors (`routers/errors.py`)

A route refuses or fails an action by raising `Refused(message, status)` (404 not found, 409
conflicting state, 422 invalid input, 429 too many attempts, 500 failure); `MessageError` from a
driver or the backup code becomes 422 and any other exception 500 (logged with its traceback, never
shown). One handler answers:

- **Background requests** (`HX-Request: true`, sent by htmx and by the page scripts' `act()`): the
  alert fragment `partials/alert.html` with `HX-Retarget: #alerts` and `HX-Reswap: afterbegin`, so
  htmx puts it in the page's fixed `#alerts` region and never over the part of the page that asked.
  The region is outside every live or polled fragment, so updates keep the message; a new action
  clears it.
- **Full pages:** `error.html` with the message and a link to the dashboard.

`act()` in `static/js/panel.js` is how page scripts call the panel: it follows `HX-Redirect`, shows
the alert on refusals and a "could not reach the panel" alert on network errors, and re-enables the
buttons it disabled (the server's state then decides which are allowed).

## Authentication (`auth_utils.py`, `routers/auth.py`)

- **Session:** an HTTP-only `session` cookie signed with `itsdangerous`, holding the user id and the
  account's `session_version`. `AuthMiddleware` (`main.py`) checks both on every request; public
  routes: `/login`, `/logout`, `/language`, `/static/*`. Live streams answer 401 without a session
  (an `EventSource` cannot follow a redirect) and end when the session does. Changing the password
  (panel or `manage.py secure`) increments the version, which ends every other session.
- **Behind a proxy on the same machine** (`core/security_headers.py`, change secure-remote-access):
  Uvicorn's `ProxyHeadersMiddleware` runs inside the app, outermost, and takes the client address
  and scheme from `X-Forwarded-For` / `X-Forwarded-Proto` only for requests from `127.0.0.1`
  (`run.py` turns the server's own handling off, so `FORWARDED_ALLOW_IPS` cannot widen it). The
  login lock then sees the real client, and the session and language cookies get `Secure` when the
  scheme is HTTPS. A pure ASGI middleware adds `nosniff`, `Referrer-Policy`, `X-Frame-Options`,
  `frame-ancestors 'none'` and, over HTTPS, HSTS to every answer without buffering the live
  streams; the unexpected-error page, answered outside the user middleware, adds them itself.
  Order (outermost first): proxy headers, security headers, `AuthMiddleware`.
- **Without a session:** a full page gets a 302 to `/login?next=<page>`; a background request gets
  401 with `HX-Redirect`, so the whole page goes to the login instead of a badge showing the login
  form. `safe_next()` keeps every return address inside the panel.
- **Default password:** the admin created from `default_admin_password`, or anyone who logs in with
  it, is marked `must_change_password`; until a new password is set every page and action leads to
  `/account/password`. Settings → Security changes the password with the current one. Rules
  everywhere: 8 characters, not the default, not the current one, typed twice.
- **Failed logins** (`LoginLimiter`, in memory): 5 failures for a username from one address in 15
  minutes lock that pair for 15 minutes; more than 20 from one address lock the address; each lock
  is logged with address and username. Unknown usernames cost the same bcrypt check as wrong
  passwords.

## Templates and frontend

- **Jinja2** for server-side rendering, **Tailwind CSS v4** compiled to `static/css/tailwind.css`.
- **Design tokens** live in `static/css/input.css` (`@theme`): colours, the Windows system fonts
  (Segoe UI Variable, Cascadia Mono; no font files), radius and glow. Tests check WCAG AA contrast
  for every text and surface pair, and that animations and glass give way to
  `prefers-reduced-motion` and `prefers-reduced-transparency`.
- **Components:** the `gh-*` classes in `input.css` (card, button, field, badge, tab, stat, meter,
  code) and the Jinja macros in `templates/components/ui.html`: `button`, `badge`, `status` (the
  state and what to do next), `stat`, `copy_value`, `restart_chip`. Import them `with context`. A
  test fails on any button, field or select without a `gh-` class, and on any asset loaded from
  outside the panel.
- **Icons:** inline Lucide SVGs in `templates/partials/icons.html`, generated by
  `tools/build_icons.py` at a pinned tag. An unknown icon name stops rendering through `fail()`.
- **Process figures:** `core/process_stats.py` reads the CPU and memory of a running game,
  including its child processes. It reads only from the process whose identity matches the stored
  one, and keeps a cache so the CPU figure has two samples.
- **Copy:** `copyText()` in `static/js/panel.js` copies exactly the value. Over plain HTTP on the
  LAN (no clipboard API) it falls back to a hidden selection.
- **htmx 4** (`static/js/htmx.min.js`, pinned with its SHA-256 in `static/js/vendor.json` and checked
  by a test) handles forms and actions. The state, the figures and the job arrive through the live
  streams above. The status, the install area and the last crash are rendered on page load, so a
  reload never loses them.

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
