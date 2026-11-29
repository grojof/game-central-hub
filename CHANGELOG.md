# Changelog

All notable changes to Game Central Hub are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
will adhere to [Semantic Versioning](https://semver.org/spec/v2.0.0.html) from its first release.

## [Unreleased]

### Security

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

- The unused log WebSocket (`/ws/logs/<id>`); the live console replaces it.
  ([#14](https://github.com/grojof/game-central-hub/pull/14))

- The unused `apscheduler` dependency. ([#4](https://github.com/grojof/game-central-hub/pull/4))
- The WSL/Linux/macOS development guide and `setup/setup-dev.sh`: the panel is Windows only and
  is developed on Windows 11. ([#4](https://github.com/grojof/game-central-hub/pull/4))
