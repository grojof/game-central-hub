# Changelog

All notable changes to Game Central Hub are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html). How a version is published:
[docs/releasing.md](docs/releasing.md).

## [Unreleased]

### Added

- **A guide to reach the panel from outside your network**, [docs/remote-access.md](docs/remote-access.md),
  with three options: a VPN (Tailscale, recommended, nothing to open on the router), Cloudflare
  Tunnel, or HTTPS on your own name with Caddy and a second password. The panel's own port must
  never be opened to the internet.

### Changed

- **The panel works correctly behind an HTTPS proxy on the same machine.** Its cookies are sent
  only over HTTPS there, the browser is told to use HTTPS only, and a run of wrong passwords locks
  the address of whoever typed them instead of the proxy's.
- **Every page carries security headers** that stop other sites from embedding the panel.

### Added

- **Bellwright** can be added as a game. It is installed and updated from Steam like the others,
  and appears in the game's server browser. Its **Configuration** tab has the server name, the world,
  a join password, the player limit and both ports. See
  [docs/games.md](docs/games.md#bellwright).
  - **Stop, Restart and the nightly maintenance save the world first.** Bellwright does not save
    when it is closed the usual way, so the panel asks it through the game's own admin connection.
    That connection listens on this computer only, with a key the panel picks at every start.
  - **The join password never appears in a log.** The panel passes it to the game without putting
    it on the command line.

### Fixed

- An empty number field in a server's configuration is shown empty instead of "None".

## [1.2.0] - 2026-12-12

### Added

- **RuneScape: Dragonwilds** can be added as a game. It is installed and updated from Steam like the
  others, and its **Configuration** tab edits the owner's Player ID, the server and world names, the
  admin and world passwords, the platforms and both ports.
  - The panel refuses to start the server without the Player ID and says where to find it.
  - It keeps the admin password, which the game deletes from its own file at every start.
  - A ZIP of a world's `.sav` file restores into the saves folder, to bring a world over from
    single-player.

  See [docs/games.md](docs/games.md#runescape-dragonwilds). ([#31](https://github.com/grojof/game-central-hub/pull/31))

## [1.1.0] - 2026-12-04

The first version the panel installs by itself: a panel on 1.0.0, or installed from `main`, offers it
in **System → Updates**.

### Added

- **The panel knows when a game has an update on Steam.**
  - Once a day it checks each installed Steam game, and **Check now** checks at once.
  - The server page and its dashboard card say "A game update is available", with both builds.
  - The nightly maintenance installs it after the backup and before starting the game. It is on for
    every server and can be turned off on the **Maintenance** card. If the update fails, the game
    is started again on its old build, and the card says why.

  ([#26](https://github.com/grojof/game-central-hub/pull/26))
- **Low disk space is announced** on the dashboard and in **System**: a drive holding the games, the
  backups or the panel's data with less than 10 GB or 10 % free is named, with its free space.
  Installing or updating a game is refused before SteamCMD starts when its drive has less than
  2 GB free. ([#26](https://github.com/grojof/game-central-hub/pull/26))

### Changed

- htmx updated from 4.0.1 to 4.0.2, pinned by its published SHA-256. It fixes page updates in
  Chrome 124 to 145 and a spurious history restore in Firefox 159 and later.
  ([#28](https://github.com/grojof/game-central-hub/pull/28))

### Fixed

- **Detect, the update check and the SteamCMD download work on a freshly installed Windows Server.**
  They failed with "unable to get local issuer certificate" because the panel's Python only knew
  the root certificates Windows had already downloaded. They are now checked by Windows itself.
  ([#29](https://github.com/grojof/game-central-hub/pull/29))
- **An update from the panel can no longer leave it down:**
  - a version that does not answer within 2 minutes is put back, with the database too if the
    previous version needs it;
  - a version that would go back to an older database (for example a server installed from a git
    checkout offered an older release) is refused before anything changes.

  ([#29](https://github.com/grojof/game-central-hub/pull/29))
- `deploy.bat` no longer says that running games stop when the panel is updated: they keep running.
  ([#26](https://github.com/grojof/game-central-hub/pull/26))

## [1.0.0] - 2026-11-29

The first published version. Panels installed with it update themselves from **System → Updates**
when a newer version is published.

### Security

- Game ports are opened in Windows Firewall **only for the game's program**. Until now
  Enshrouded's rule let any program in on its port; the installer removes those old
  `GameHub Enshrouded UDP *` rules. ([#19](https://github.com/grojof/game-central-hub/pull/19))

- **Only administrators can change the installation folder.** The installer makes `C:\gamehub`
  readable and writable only by Administrators and SYSTEM. Until now any local user could replace
  a program there that Windows runs as SYSTEM, or read `config.yaml` and its `secret_key`. The first
  update does this once for the whole folder, which can take a few minutes with large game folders.
  ([#16](https://github.com/grojof/game-central-hub/pull/16))
- **Every third-party file the installer uses is pinned and checked.** `prerequisites.json` gives
  each one its version, official address and SHA256: the Python embeddable package 3.14.10, pip,
  Visual C++ 14.52, DirectX June 2010 and WinSW 2.12.0. A file is used only if it matches, every
  time it is used. A file that does not match is deleted and named, and is never run.
  ([#16](https://github.com/grojof/game-central-hub/pull/16))

- Upgraded `starlette` to 1.10.0, `python-multipart` to 0.0.34, `anyio` to 4.16.0 and `idna` to
  3.20, fixing known vulnerabilities: on Windows a crafted static-file URL could make the panel
  connect to a network share and leak the service account's credentials
  (GHSA-wqp7-x3pw-xc5r), a forged `Host` header could bypass the login check, and malformed form
  bodies could exhaust the CPU, including on the public login page. Regression tests now guard
  these properties whatever the library versions. (Absorbed from change 0,
  [#1](https://github.com/grojof/game-central-hub/pull/1); shipped in
  [#4](https://github.com/grojof/game-central-hub/pull/4).)
- Every dependency is installed from a hashed lock file, binary packages only; `pip-audit` checks
  both lock files. ([#4](https://github.com/grojof/game-central-hub/pull/4))
- While the panel still uses the default password, the first login asks for a new one before
  anything else is reachable; the password can be changed in **Settings → Security**, and changing
  it logs out every other browser. After 5 failed logins for a username from one computer (or 20
  from one computer in total) that computer waits 15 minutes. ([#9](https://github.com/grojof/game-central-hub/pull/9))

### Added

- **Update the panel from the panel.** When a new version is published, every page shows a notice
  and **System → Updates** shows what is new and an **Update** button:
  - the panel checks that the download is exactly the version published on GitHub (SHA256);
  - it saves a copy of the current version (which `deploy.bat` option 9 lists too) and installs
    the new one with the usual installer, restarting for about a minute while the games keep
    running;
  - if the installation fails, the previous version is put back by itself, and the page says why
    and where the log is.

  The panel asks GitHub once a day whether there is a new version (nothing about the server is
  sent); turn it off in the same card. `deploy.bat` stays the way to update a server without
  internet. ([#23](https://github.com/grojof/game-central-hub/pull/23))
- **Versions are published from a tag.** Pushing `vX.Y.Z` on `main` publishes a GitHub release
  with the panel's package and that version's CHANGELOG section as its notes (docs/releasing.md).
  The System page shows the installed version. ([#23](https://github.com/grojof/game-central-hub/pull/23))
- **Servers run unattended.** Each server's **Configuration** tab has a **Maintenance** card, with
  both of these on for every server, new and existing:
  - **a crashed game is started again** after 10 seconds, and the page says when and why it
    crashed. After 3 crashes within 10 minutes the panel stops trying and says so. Games that were
    running when the machine or the panel restarted (for example after Windows Update) start again
    by themselves;
  - **a nightly maintenance**, at 05:00 unless you change it. The panel stops a running game
    cleanly, backs it up and starts it again, so the game is down for a minute or two. It is skipped
    while an install runs, and a failed backup still starts the game again.

  Only the last 7 automatic backups per server are kept (1 to 100, on the card). They are marked
  **Automatic**, and manual, uploaded and imported backups are never deleted. Existing servers get
  both on the first start of this version, so a running game is down for a minute or two at the
  next 05:00. ([#21](https://github.com/grojof/game-central-hub/pull/21))
- **The panel opens each game's ports in Windows Firewall**, for every game, not just
  Enshrouded:
  - before each start, from the ports the game declares, for that game's program only;
  - the rule follows port changes and is removed when you delete the server;
  - turn it off in **Settings → Network** if you manage the firewall yourself;
  - if a rule cannot be created, the game starts anyway and its page says which ports to open by
    hand.

  On Server Core this makes Conan Exiles Enhanced and generic servers reachable without manual
  firewall work. ([#19](https://github.com/grojof/game-central-hub/pull/19))
- **Repair** on the server page: SteamCMD checks every file of the game and downloads what is
  missing or damaged, keeping saves and settings. Until now it was only possible with
  `manage.py install-game --repair`. ([#19](https://github.com/grojof/game-central-hub/pull/19))
- **Generic servers have a Ports field** (for example `UDP 7777, TCP 27015`), used for How to
  connect and for the firewall. ([#19](https://github.com/grojof/game-central-hub/pull/19))

- **Install without internet.** `deploy.bat` can download the prerequisites on your PC, verify them
  and send only what the server lacks (*Include the prerequisites*); the server then downloads
  nothing it already has, and `setup-server.ps1 -Offline` makes sure it downloads nothing at all.
  Verified files are kept in `C:\gamehub\cache` and are
  not downloaded again on later updates. ([#16](https://github.com/grojof/game-central-hub/pull/16))
- **What games need from Windows** on the **System** page: Visual C++, DirectX, Server Core App
  Compatibility, Media Foundation and `dsound.dll`. Each one says whether it is present, which games
  need it and, if not, what to do. It is checked each time the page opens, so a fix made by hand
  shows up at once. The installer ends with the same list, and `manage.py prerequisites` prints it.
  ([#16](https://github.com/grojof/game-central-hub/pull/16))

- States, CPU and memory, and install progress update by themselves as they change, on the
  dashboard and on each server page, also when the change comes from another browser or from
  `manage.py`. If that is not possible, for example behind a proxy, the page says updates are
  delayed and refreshes every few seconds instead. ([#14](https://github.com/grojof/game-central-hub/pull/14))
- **Live console.** Press **Live** to follow a server's output as it is written. It pauses by itself
  when you switch tabs, leave the page or do nothing for 10 minutes, and the panel does not read the
  log while nobody watches. Generic servers have a console too: the output the game prints. Very
  large logs open at once, because only their end is read.
  ([#14](https://github.com/grojof/game-central-hub/pull/14))
- **Download** the game log, the console output, the last run log and each install's job log as
  files. ([#14](https://github.com/grojof/game-central-hub/pull/14))
- A new look for the whole panel: dark layered surfaces, one accent colour and a soft glow on what is
  active. It uses the Windows fonts, so nothing is downloaded and the panel works offline. It reads
  well (WCAG AA contrast), shows a visible focus ring when you use the keyboard, keeps still when
  Windows asks for reduced motion, and fits a phone screen, where the menu opens from the right.
  ([#12](https://github.com/grojof/game-central-hub/pull/12))
- Every server shows its state together with what to do next. The dashboard cards show the game's
  CPU and memory while it runs, and the address players use with a Copy button.
  ([#12](https://github.com/grojof/game-central-hub/pull/12))
- **How to connect** on each server page:
  - the local addresses and the public address, each joined with the game's port, with a Copy
    button that copies exactly `address:port` (also over plain HTTP on your network);
  - for Windrose, the invite code;
  - the ports to forward on the router, and what to check if players still cannot join (CGNAT).

  The public address is set in **Settings → Network**, as an IP or a DDNS name, or found with
  **Detect**. Detect asks Cloudflare once; the panel contacts nothing on its own.
  ([#12](https://github.com/grojof/game-central-hub/pull/12))
- A new server shows a step guide (install → configure → open the ports → start) that follows the
  server's real state and disappears after its first start.
  ([#12](https://github.com/grojof/game-central-hub/pull/12))
- The settings page is grouped into security, network, SteamCMD, folders, session and system. It
  marks what applies after a restart and shows the free space of the drives holding the games and
  the panel's data. ([#12](https://github.com/grojof/game-central-hub/pull/12))
- The interface speaks English or Spanish: Spanish when the browser prefers it, English otherwise,
  with a language selector on every page (and on the login page) that is remembered for your
  account. Dates, sizes and numbers follow the language; game and SteamCMD output is shown as it
  was printed. Adding a language is translating one file (`docs/translating.md`).
  ([#9](https://github.com/grojof/game-central-hub/pull/9))
- When an action is refused or fails (restoring while the game runs, deleting a server during an
  install, a wrong configuration value, a network problem...), the page says why in a message at
  the bottom of the screen that stays until you close it; the buttons are usable again.
  ([#9](https://github.com/grojof/game-central-hub/pull/9))
- Each game server has a stored state (not installed, installing, stopped, starting, running,
  stopping, crashed) that survives panel restarts and is shown everywhere.
  ([#6](https://github.com/grojof/game-central-hub/pull/6))
- Installs, updates and repairs are jobs with progress, a result in plain language, a timestamped
  log and a **Cancel** button; only one runs per server at a time, from the panel or from
  `manage.py install-game` (which gains `--repair`). While one runs, start, backup, restore and
  delete of that server wait. ([#6](https://github.com/grojof/game-central-hub/pull/6))
- When a game crashes, the panel keeps why (the exit code explained, for example `-1` = the game's
  own error) and the last 50 lines it printed, with a link to the full run log.
  ([#6](https://github.com/grojof/game-central-hub/pull/6))
- README: copy-paste steps to install or update from GitHub, on the server or over the network.
  ([#7](https://github.com/grojof/game-central-hub/pull/7))
- `GAMEHUB_CONFIG` environment variable to choose the configuration file; the panel logs which file
  it uses. ([#4](https://github.com/grojof/game-central-hub/pull/4))
- Automated tests: pytest suite (unit, API, CLI and integration with real processes) with a
  coverage minimum, and Pester tests with PSScriptAnalyzer for the setup scripts.
  ([#4](https://github.com/grojof/game-central-hub/pull/4))
- MIT license, security policy, third-party notices and English documentation for the public
  repository. ([#2](https://github.com/grojof/game-central-hub/pull/2))

### Changed

- **Stop asks the game to close before ending it.** The panel sends the game what Ctrl+Break in its
  console would, so a game that handles it saves and exits. Only if it is still running after 60
  seconds is it ended by force, as before. The run log says which happened. Restart waits the same
  way. Deleting a server still ends its game at once.
  ([#21](https://github.com/grojof/game-central-hub/pull/21))

- `manage.py` speaks English, like the installer and the deploy tool, so `deploy.bat` shows
  English messages throughout. The lines the deploy tool reads keep their format. ([#19](https://github.com/grojof/game-central-hub/pull/19))

- **The panel runs with its own Python** (3.14.10, in `C:\gamehub\python`). The installer no
  longer installs or uses a Python of the system, and no longer creates `app\.venv`. On the first
  update, `app\.venv` is removed once the service runs on the new runtime. A system Python an
  earlier version installed is left in place; the summary says the panel no longer uses it.
  ([#16](https://github.com/grojof/game-central-hub/pull/16))
- **Updates no longer stop the panel to download.** Everything is downloaded, verified and the new
  Python runtime built while the panel keeps running; the service stops only to switch. A download
  that fails leaves the panel running as it was. If a later step fails, the previous runtime is
  put back. ([#16](https://github.com/grojof/game-central-hub/pull/16))
- Visual C++ is installed only when the installed version is missing or older than the pinned one.
  WinSW is the pinned, verified copy, also when the server already had one. ([#16](https://github.com/grojof/game-central-hub/pull/16))
- The installer and the deploy tool show their messages in English, like the rest of the
  repository; the panel stays in English and Spanish. ([#16](https://github.com/grojof/game-central-hub/pull/16))

- Stopping or restarting the panel's service no longer waits for open pages: it takes at most a few
  seconds. ([#14](https://github.com/grojof/game-central-hub/pull/14))

- Changing the data folder in the settings asks you to confirm that the database is not moved with
  it; without the confirmation nothing is changed. ([#12](https://github.com/grojof/game-central-hub/pull/12))

- **Every browser has to log in once more after this update** (the session format changed). The
  database upgrades itself and keeps a copy as `data\hub.db.0002.bak`.
  ([#9](https://github.com/grojof/game-central-hub/pull/9))
- When the session expires, the whole page goes to the login page and returns to where you were
  after logging in, instead of the login form appearing inside a status badge.
  ([#9](https://github.com/grojof/game-central-hub/pull/9))
- htmx updated from 1.9.12 to 4.0.1, pinned by its published SHA-256.
  ([#9](https://github.com/grojof/game-central-hub/pull/9))
- An install only counts as done when SteamCMD reports success, the game's manifest says it is fully
  installed and its server program exists; SteamCMD's exit code alone no longer decides it. Updates
  no longer validate every file (that is **Repair**). ([#6](https://github.com/grojof/game-central-hub/pull/6))
- Games keep running when the panel or its service restarts or is updated, and the panel finds them
  again when it starts. ([#6](https://github.com/grojof/game-central-hub/pull/6))
- The database upgrades itself on start (Alembic), after copying itself to `hub.db.<revision>.bak`;
  a database from a newer panel is refused untouched. The panel's log lines carry timestamps.
  ([#6](https://github.com/grojof/game-central-hub/pull/6))
- Python 3.14 is the only supported version. ([#4](https://github.com/grojof/game-central-hub/pull/4))
- Saving settings is atomic: if the configuration file cannot be written, the previous settings are
  kept and the settings page says so. A missing or damaged configuration stops the panel with a
  clear message instead of a traceback. ([#4](https://github.com/grojof/game-central-hub/pull/4))
- Context7 documentation lookups are an optional per-client tool; the repository no longer ships an
  MCP configuration. ([#3](https://github.com/grojof/game-central-hub/pull/3))

### Fixed

- A configuration value the game cannot use (text in a number field, an empty required field, an
  option that does not exist) is refused with the field named, instead of silently becoming the
  default; decimal values such as Conan's XP rate `1.5` are kept. Nothing is saved when a value is
  wrong, and the game's file is written before the panel's copy.
  ([#9](https://github.com/grojof/game-central-hub/pull/9))
- Opening or acting on a server that no longer exists shows a "not found" page or message instead of
  an internal error; deleting a server only leaves its page when the delete really happened.
  ([#9](https://github.com/grojof/game-central-hub/pull/9))
- Mod names are shown as text (never interpreted as HTML), and a Workshop ID that is not a number is
  refused before SteamCMD runs. ([#9](https://github.com/grojof/game-central-hub/pull/9))
- A server could be reported as installed when SteamCMD downloaded nothing, started in the middle of
  an install, or shown offline (and started twice) after a panel restart; a game's output was
  discarded, so a crash left no explanation. ([#6](https://github.com/grojof/game-central-hub/pull/6))
- The settings page no longer changes the running configuration when saving fails.
  ([#4](https://github.com/grojof/game-central-hub/pull/4))
- The panel no longer leaks one file handle per game server start.
  ([#4](https://github.com/grojof/game-central-hub/pull/4))

### Removed

- **The `dsound.dll` copy.** The installer no longer copies system files from another Windows into
  `System32`. On Server Core, `dsound.dll` is reported as missing, with what to do; a copy an
  earlier version made is left as it is. ([#16](https://github.com/grojof/game-central-hub/pull/16))
- **Breaking:** the installer options `-SkipPythonInstall`, `-PythonInstallerVersion` and
  `-PythonInstallerUrl`. A script that passes them stops at once, before changing anything; the
  Python version is pinned in `prerequisites.json`. `setup\redist\` is no longer read: bring the
  prerequisites with the deploy tool. ([#16](https://github.com/grojof/game-central-hub/pull/16))

- The unused log WebSocket (`/ws/logs/<id>`); the live console replaces it.
  ([#14](https://github.com/grojof/game-central-hub/pull/14))

- The unused `apscheduler` dependency. ([#4](https://github.com/grojof/game-central-hub/pull/4))
- The WSL/Linux/macOS development guide and `setup/setup-dev.sh`: the panel is Windows only and
  is developed on Windows 11. ([#4](https://github.com/grojof/game-central-hub/pull/4))

[Unreleased]: https://github.com/grojof/game-central-hub/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/grojof/game-central-hub/releases/tag/v1.2.0
[1.1.0]: https://github.com/grojof/game-central-hub/releases/tag/v1.1.0
[1.0.0]: https://github.com/grojof/game-central-hub/releases/tag/v1.0.0
