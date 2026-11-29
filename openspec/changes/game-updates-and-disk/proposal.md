# Proposal

## Why

The panel now runs games unattended (change unattended-servers): it restarts a game after a crash
and backs it up every night. Two things can still leave a server unusable with nobody noticing.

- **The game is updated on Steam.** Players' clients update by themselves, and then most games
  refuse to let them join a server on the old build. Today the panel does not know, and someone has
  to press Install / Update. The panel reads `appmanifest_<id>.acf` to verify an install, but it
  ignores the build the manifest records.
- **The disk fills up.** What takes gigabytes is the games themselves and their updates (backups
  hold only save files and settings: megabytes). Settings shows the free space of the games and data
  drives, but nothing warns about it, and a SteamCMD download that does not fit fails halfway.

This change is the "game update available" and "disk space" part of change 6 that the owner kept
in the plan after change 4. The owner chose:

- a daily check;
- that the nightly maintenance installs a pending game update;
- that low disk space is announced and checked before the operations that need gigabytes. Backups
  are not checked, since they hold only saves (owner's remark).

## What Changes

- **The panel learns that a game has an update.**
  - Once a day, and when the operator presses **Check now** on the server page, the panel runs
    SteamCMD anonymously for each Steam server: `+app_info_update 1 +app_info_print <id>`. It
    compares the build of the game's public branch with the `buildid` of the installation's
    manifest.
  - It never runs the check while a job of that server is queued or running, and never on a game
    that is not installed.
  - With an update pending, the server page and the dashboard show "A game update is available",
    with the build numbers. A check that fails is shown with its reason on the server page, and does
    not count as an update.
- **The maintenance installs it.** When a game has a pending update and **Install game updates in
  the maintenance** is on for its server (on by default):
  - the nightly maintenance installs it after the backup and before starting the game again, as an
    update job like the button's (verified on disk, retried, logged);
  - a failed update leaves the game as SteamCMD left it, starts it again if it was running, and the
    maintenance result says so.

  The operator can still press **Install / Update** at any time, as today.
- **Low disk space is announced.** The dashboard and the System page warn when a drive the panel
  uses has less than 10 GB or 10 % free:
  - the games folder;
  - the backups folder;
  - the data folder.

  The warning names the drive, what is on it, and how much is free.
- **SteamCMD jobs check the space first.** An install, update or repair refuses to start when the
  games drive has less than 2 GB free, from the button or from the maintenance. The refusal says how
  much is free. A failed backup is handled as today: the maintenance starts the game again and
  records why.
- **The deploy tool stops saying that games stop when the panel restarts.** It has not been true
  since change 2, when games started running outside the panel.
- Out of scope:
  - checking or installing mods;
  - beta branches;
  - deleting old backups to make room;
  - non-Steam games (the generic driver);
  - notifications outside the panel.

## Capabilities

### New Capabilities

- `game-updates`: the daily and on-demand game update check, its result per server, the notice on
  the server page and the dashboard, and the per-server setting that lets the maintenance install it.
- `disk-space`: the low-space warning on the dashboard and the System page, and the space check
  before SteamCMD jobs.

### Modified Capabilities

- `server-maintenance`:
  - "Nightly maintenance stops, backs up and starts the game": a pending game update is installed
    between the backup and the start;
  - "A failed backup does not leave the game down": it also covers a failed game update, and no
    update is installed without that maintenance's backup;
  - "Maintenance settings and results on the server page": the new setting and results.
- `deploy-tool`: the warning about running games when updating says they keep running.

## Impact

- **Code:**
  - new `core/game_updates.py`: SteamCMD `app_info_print` through the same runner and locks as
    the install jobs, the public build parsed from its output, and the result per server;
  - `core/steamcmd_job.py`: the manifest's `buildid`;
  - new `core/disk.py`: the drives the panel uses and the thresholds;
  - `core/maintenance.py`: the update step;
  - `core/server_service.py`: the 2 GB check in `prepare_install`;
  - `core/scheduler.py`: the daily check on the tick;
  - `routers/servers.py`, `routers/dashboard.py`, `routers/system.py` and their templates;
  - migration `0007`: per-server `auto_update_game`, and the last check's build numbers, time and
    error;
  - the locales;
  - `setup/deploy.ps1`: the warning text.
- **Systems:**
  - one short SteamCMD run per Steam server per day, which connects to Steam anonymously, as
    installs already do;
  - a game update may now happen at the maintenance time, making that window longer while the
    update downloads.
- **Tests:**
  - recorded real `app_info_print` output (tests/fixtures/steamcmd);
  - the existing fake SteamCMD extended to answer it.
- **Docs:** `docs/games.md`, `docs/deploy.md`, `docs/architecture.md`, the
  hub-core skill (the daily SteamCMD run is a new scheduled external program run), and the
  CHANGELOG.
