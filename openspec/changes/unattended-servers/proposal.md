# Proposal

## Why

The panel is meant to run a friend's game servers on a machine nobody watches
(`analysis/2026-11-28-redesign.md` §6, change 7 `graceful-stop-and-schedules`, reduced with the
owner after change 4). Today it needs someone at the keyboard:

- **A game that crashes stays down** until someone opens the panel. `server_instances.auto_restart`
  exists but nothing uses it.
- **After the machine restarts** (Windows Update), the panel comes back but the games do not: they
  are recorded as "ended while the panel was down".
- **Backups are only manual.** `backups.is_auto` exists but nothing creates automatic backups, so a
  broken save can only go back to whenever someone last pressed **Create backup**.
- **Stop kills the process.** There is no clean shutdown, so the game relies on its autosave
  (`docs/games.md`, server-lifecycle spec).

Copying a save while the game runs can produce a broken copy, Windrose's RocksDB especially. So the
owner chose a **nightly maintenance** per server: stop cleanly, back up, start again.

## What Changes

- **Clean stop.** Stop (and restart) first ask the game to close the way a console window's Ctrl+C
  would, so it saves and exits. Only if it is still running after a grace period (60 s, which a
  driver can change) is it killed as today. Enshrouded and the Unreal Engine games are expected to
  save on that signal; this is checked with a test game and, for the real games, by the owner.
- **Automatic restart after a crash, on by default** (owner's choice), for new and existing
  servers, and it can be turned off per server.
  - A crashed game is started again after a short delay. If it crashes 3 times within 10 minutes,
    the panel stops trying and the server page says so.
  - The server page shows that it was restarted, when, and why it crashed.
  - Games that were running when the machine or the panel stopped are started again when the panel
    starts.
- **Nightly maintenance**, per server:
  - at a time of day (on by default at 05:00), a running game is stopped cleanly, backed up, and
    started again;
  - a stopped game is only backed up;
  - the automatic backups beyond the last 7 (owner's choice, configurable per server) are deleted;
  - manual and imported backups are never deleted.
  - If an install or another job is running, the maintenance is skipped and the page says so.
  - A maintenance missed while the panel was down runs when the panel comes back within an hour,
    and is skipped otherwise.
  - The result of the last maintenance is shown on the server page, and automatic backups are
    marked in the Backups tab.
- **A Maintenance section on the server page**: automatic restart, maintenance time, how many
  automatic backups to keep, the next and the last run.
- Out of scope:
  - notifications (Discord, webhook);
  - RCON or console commands;
  - hot backups while the game runs;
  - several maintenance windows or weekly schedules;
  - updating the game during maintenance (the "game update available" check is its own change);
  - the panel update from the UI (its own change).

## Capabilities

### New Capabilities

- `server-maintenance`: the nightly maintenance (when it runs, the order of stop, backup and start,
  what happens to a stopped server, an active job, a missed time, a failed backup), the retention
  of automatic backups, and its settings and results on the server page.

### Modified Capabilities

- `server-lifecycle`:
  - "Stopping a server" now asks the game to close and kills it only after the grace period;
  - added "Automatic restart after a crash";
  - added "Games start again after the panel or the machine restarts".

## Impact

- **Code:**
  - new `core/console_signal.py` (the Ctrl+Break to a game's console, through a short-lived helper);
  - `core/game_runs.py` (clean stop, the crash hook, automatic restart with its limit);
  - new `core/maintenance.py` (one maintenance run) and `core/scheduler.py` (the panel's minute loop,
    started in `main.py`'s lifespan);
  - `core/reconcile.py` (restart games that ended while the panel was down);
  - `drivers/base.py` (`stop_grace_s`);
  - `routers/servers.py`, `routers/backups.py`, `templates/server_detail.html` and a partial for the
    Maintenance section;
  - migration `0006` (per-server maintenance settings and results, automatic restart on by
    default);
  - the locales;
  - `tools/mock_server.py` (handles the close signal, for tests).
- **Systems:**
  - existing servers get automatic restart and a 05:00 maintenance on the next panel start;
  - each running game is down for about a minute at 05:00;
  - each server keeps up to 7 automatic backups on the backups disk.
- **Docs:**
  - `docs/games.md` (stop, restart, maintenance);
  - `docs/backups.md` (automatic backups and retention);
  - `docs/architecture.md`;
  - the hub-core skill;
  - the game-hub-driver skill (`stop_grace_s`);
  - CHANGELOG.
