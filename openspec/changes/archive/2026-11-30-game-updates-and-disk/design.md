# Design

## Context

- **SteamCMD today.** It runs only for jobs. The routes find it with
  `steamcmd_manager.detect_steamcmd` and start a job with `server_service.prepare_install(...)` (the
  job record is the lock, one per server) plus `steamcmd_job.run_install_job` in a thread.
  `steamcmd_job._run_steamcmd` runs one session with a stall guard and a cancel event, and writes
  every line to the job log. Jobs of different servers can already run at the same time.
- **The manifest.** `steamcmd_job.read_manifest` parses `appmanifest_<id>.acf` with
  `parse_keyvalues` (a VDF parser), but keeps only the state flags and bytes. The recorded fixtures
  in `tests/fixtures/steamcmd/` already carry `"buildid"` (for example 26331994 for Enshrouded).
- **The maintenance.** `core/maintenance.run` stops the game, backs it up
  (`server_service.create_backup(..., is_auto=True)`), prunes, starts it again and records a stored
  message. It skips a server with an active job. `core/scheduler.run` ticks every 30 s and also runs
  the panel's daily update check.
- **Disk space.** Settings shows free and total space for the games and data drives
  (`routers/settings._disks`, `nearest_existing`). Nothing else looks at it.
- **The fake SteamCMD.** `tests/fakes/fake_steamcmd.py` replays recorded outputs per scenario
  (`tests/fixtures/steamcmd/cases.json`).

## Goals / Non-Goals

**Goals:**

- know, once a day per Steam server, whether Steam has a newer public build;
- show it where the operator looks;
- let the nightly maintenance install it after the backup;
- never start a SteamCMD job on a drive that is nearly full;
- warn before the disk is full.

All of it with recorded real SteamCMD output and deterministic tests.

**Non-Goals:**

- beta branches and passwords;
- mods;
- non-Steam games;
- automatic cleanup of old backups to make room (the operator decides);
- watching the space continuously (it is computed when a page asks or an operation needs it).

## Decisions

### D1. The build on Steam: `app_info_print` through SteamCMD

**The session.** `core/game_updates.fetch_build(steamcmd, steamcmd_dir, app_id, log) -> int` runs
one SteamCMD session:

```
+@ShutdownOnFailedCommand 1 +@NoPromptForPassword 1 +login anonymous +app_info_update 1 +app_info_print <id> +quit
```

It uses the same runner and stall guard as the jobs (`steamcmd_job._run_steamcmd`, which needs only
the command, the folder, the stall time and the sample interval: a small session object, no change
to the runner), so a hung SteamCMD is killed in the same way. The output holds
some status lines, then `"<id>" { ... }` in VDF.

**Reading the build.** The panel parses the output with the existing `parse_keyvalues`, starting
at the line that is exactly `"<id>"`, and reads `depots → branches → public → buildid`. Output with
no such block, a non-number build, or an exit code other than 0 raises `CheckFailed`, with the last
lines of the output as the reason.

**The installed build.** `ManifestState` gains `build_id`, from the manifest's `"buildid"`.

**Pending.** A server has a pending update when `latest > installed`. Steam build IDs only grow,
so `latest < installed` (a cache lag) counts as up to date.

**Why not:**
- *Steam Web API `UpToDateCheck`*: it takes a client version, not a dedicated server's build.
- *Third-party mirrors of app info*: another outgoing request to a site the project does not
  control.

### D2. When the check runs, and the result per server

Migration `0007` adds to `server_instances`, with plain `ALTER TABLE ADD COLUMN` (see 0006):
- `auto_update_game` (integer, not null, default 1);
- `game_build_latest` (integer);
- `game_checked_at` (text);
- `game_check_error` (text, a stored message).

**The daily check.** On each scheduler tick, `game_updates.check_one_due(now, cfg, driver_for)`
checks **at most one** server whose last check is 24 hours old or missing. That keeps a tick short
and spreads the SteamCMD runs out. A server is eligible when:
- its driver has a Steam app;
- it is installed (the manifest exists and is fully installed);
- **no job of any server is queued or running**. Two SteamCMD processes on the same SteamCMD
  folder can step on each other's self-update and app info cache, and the check can wait.

With `GAMEHUB_UNATTENDED=0` the scheduler does not run, so no check runs either.

**Check now.** `POST /servers/{id}/game-update/check` runs the same check for that server at once.
It answers 409 while that server has an active job, or while any SteamCMD job runs (the same rule,
with the reason).

**Recording.** A successful check stores `game_build_latest` and `game_checked_at` and clears the
error. A failed one stores the error and the time, and keeps the previous `game_build_latest`. The
spec does not count a failed check as an update, so the view reports an error state rather than
pending. Each check writes its SteamCMD lines to `data/jobs/game-check-<server>.log` (job logs are
`data/jobs/<job>.log`), overwritten each time.

**SteamCMD missing.** If SteamCMD is not detected, the check is skipped and records
`steamcmd.not_detected`, the existing message.

### D3. Showing it

`game_updates.view(inst, driver) -> dict | None`, None for a non-Steam server, gives:
- `installed`, read live from the manifest;
- `latest`;
- `checked_at`;
- `error`;
- `pending`.

**The server page.** A one-line status sits in the server header next to Install / Update:
- "A game update is available (build A → B)";
- "Game up to date (checked <time>)";
- or "The game update check failed: <reason>".

**Check now** is a small button there. The dashboard card shows only the pending line. All texts
are catalog keys in English and Spanish. Build numbers are shown with `translate="no"`, like other
data.

When an update job succeeds, the manifest's build changes. `pending` is computed live, so the notice
goes away at once (spec scenario "Updated by hand").

### D4. The maintenance installs a pending update

`maintenance.run` becomes:
1. Skip if a job is active (as today).
2. **Fresh game check** for this server: a Steam server, installed, setting on, no job of any
   server. A failure is noted but does not stop the maintenance.
3. Stop the game if running (as today).
4. Back up (as today). A failure records `backup_failed`; skip the update, start the game again,
   return.
5. **Update**, if a fresh check found `pending` and `auto_update_game` is on:
   - create the job with `prepare_install(inst, driver, "update", steamcmd, dir, data, owner_kind="panel")`
     and run `steamcmd_job.run_install_job` **in this thread**, so the maintenance waits for it;
   - its outcome is the job's: `succeeded` or `failed` with the job's message.
6. Start the game again if it was running, as today, also after a failed update.
7. Record the result:
   - `maintenance.done_updated` (the backup and both builds), `maintenance.update_failed` (the
     backup and the job's reason), or the existing results;
   - a failed fresh check adds nothing; it is shown on the server page.

The update is a normal job: it holds the server's lock (Start is refused while it runs) and has a
job log, the same retries and verification, and Cancel. The time the maintenance waits for the
update is the job's own: its stall guard ends a SteamCMD that stops working.

### D5. The setting

The Maintenance card gets "Install game updates in the maintenance", only for Steam servers. It is
saved by the same `POST /servers/{id}/maintenance` (`auto_update_game`). New servers get 1 from the column's
default: unlike `auto_restart` (0006), this is a new column, and adding a column with a default is
a plain `ADD COLUMN`.

### D6. Disk space: `core/disk.py`

- **The drives.** `disk.usage(path)` gives the free and total space of the drive holding `path`,
  or of its nearest existing parent (`nearest_existing` moves here from `routers/settings`, which
  then imports it). `disk.drives(cfg)` lists the drives holding `paths.servers_base`,
  `paths.backups` and `paths.data`, merged by drive, each with the panel's uses on it.
- **Low space.** `disk.low(cfg)` gives the drives with free < 10 GB or free < 10 % of the total,
  in that order. The dashboard and the System page render them through one partial
  (`partials/disk_warning.html`) with `fmt_size`.
- **Backups are not checked.** They hold only save files and settings: megabytes. A backup that
  fails anyway is handled as today (the maintenance starts the game again and records why). The
  generic driver, which backs up its whole folder, is the exception, and its disk-full error is
  explained as any other.
- **SteamCMD jobs.** `server_service.prepare_install` refuses with `steamcmd.no_space` (free, 2 GB)
  when the server folder's drive has less than 2 GB free. The size of a download is not known
  before SteamCMD runs; 2 GB is the floor below which any install or update fails, and SteamCMD
  itself reports "not enough disk space" beyond that. The existing known-failures table
  ("Known failures are explained") already explains that case. The maintenance's update (D4) goes
  through `prepare_install` too, so it is refused the same way; the maintenance then records
  `maintenance.update_failed` with that reason and starts the game again.
- **Tests.** `disk.USAGE` (a function of path, giving total and free) is injectable, and tests set
  sizes explicitly. No test depends on the real free space of the machine.

### D7. The deploy tool's warning

`setup/deploy.ps1` `Invoke-InstallOrUpdate` says "Game servers are running (...). They keep running
while the panel restarts; the panel finds them again." It no longer asks the operator to stop them.
A Pester test checks the text.

### D8. Recorded SteamCMD output

Task 1.1 runs the real SteamCMD, downloaded into the scratchpad and never into the repository,
with `+app_info_update 1 +app_info_print` for Enshrouded (2278520) and for an app that does not
exist. It records both outputs in `tests/fixtures/steamcmd/`:
- `app-info-2278520.txt`, trimmed to the parts the parser reads plus enough context;
- `app-info-unknown.txt`.

`fake_steamcmd.py` learns to answer `+app_info_print` with a recorded file per scenario.

## Risks / Trade-offs

- **A check takes a SteamCMD run** (10–30 s) and connects to Steam once a day per server. That is
  anonymous and the same as an install, and the hub-core skill gains it as a known scheduled run.
  The check holds no job, so it never blocks the operator. It does not run while any job runs.
- **App info caching.** SteamCMD may print a cached build. `+app_info_update 1` refreshes it, and a
  lag only delays the notice by a day.
- **The maintenance window grows** when an update downloads: minutes, for large games. The game is
  down for that time (accepted: it is the point of updating then). The result says it was updated.
- **The 2 GB floor** does not guarantee an update fits; it only removes the hopeless cases.
  SteamCMD's own error is still explained.
## Migration Plan

- **Migration `0007`** adds the columns. Existing servers get `auto_update_game = 1`, from the
  column default. The first daily check runs within a day for each Steam server.
- **Rollback:** the older panel ignores the new columns.

## Security

- **SteamCMD arguments** are fixed except the app ID, an integer from the driver. Nothing comes
  from a request.
- **Output.** SteamCMD output is parsed as data. The only values shown are two integers and, on
  failure, the last output lines, as the job pages already show them.
- **No new outgoing requests** from the panel itself: SteamCMD connects to Steam as it does for
  installs.

## Open Questions

- None.
