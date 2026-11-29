# Design

## Context

- **How games are launched.** `core/launcher.py` starts each game with `CREATE_NEW_PROCESS_GROUP |
  CREATE_NO_WINDOW`, with stdin set to null and stdout and stderr going to the console log. It runs
  outside the panel's job, so games survive panel restarts.
- **How a game is stopped.** `game_runs.stop` sets `stop_requested`, moves to STOPPING and calls
  `kill_tree` (`TerminateProcess` on the tree) at once. When the game is not watched (after a panel
  restart), it calls `process_watch.stop(identity)` instead.
- **What happens when it ends.** `_Run._finish` records STOPPED when a stop was requested, and
  CRASHED otherwise, with `exit_codes.reason`.
- **What reconciliation does at panel start.** `core/reconcile.reconcile` re-attaches games still
  running and settles the ones that ended while the panel was down to CRASHED with
  `exit.ended_while_panel_down`.
- **Columns that exist but are unused:**
  - `server_instances.auto_restart` (integer, default 0) is never read;
  - `backups.is_auto` exists, but every backup is created with `is_auto=0`.
- **Backups.** They are made by `POST /servers/{id}/backup` through `core/backup_manager.create_backup`
  (an atomic ZIP of the driver's `get_backup_paths`) and recorded with
  `database.create_backup_record`.
- **No background work.** The panel has no loop besides the per-run watcher threads and the live
  streams. The lifespan in `main.py` runs reconciliation, then serves.
- **Signals Windows can send.** `GenerateConsoleCtrlEvent` sends `CTRL_C_EVENT` or
  `CTRL_BREAK_EVENT` to a process group that shares the caller's console. A process created with
  `CREATE_NEW_PROCESS_GROUP` has Ctrl+C disabled, so only Ctrl+Break reaches it. A service has no
  console, so a short-lived helper process has to `AttachConsole(game pid)` and send it.
  - The Unreal Engine console handler turns Ctrl+C, Ctrl+Break and close events into a graceful
    exit (`RequestExit`).
  - Enshrouded's behaviour is not documented; the owner checks it (task 1.1 and the workflow
    follow-up).

## Goals / Non-Goals

**Goals:**

- A clean stop for every game, with the forced kill as a fallback.
- Crashes and machine restarts recovered without anyone, with a loop guard.
- A daily maintenance per server: stop, back up, start.
- Retention of automatic backups only.
- Everything visible and adjustable on the server page.
- Deterministic tests, using an injectable clock and the mock game.

**Non-Goals:**

- RCON or console commands;
- notifications;
- hot backups;
- several windows per day or weekly schedules;
- game updates during maintenance;
- a cluster-wide scheduler (there is one panel per machine).

## Decisions

### D1. Clean stop: Ctrl+Break through a helper, then the existing kill

**The helper.** `core/console_signal.send_break(pid) -> bool` starts the panel's own Python with
`-I -c <helper>` (`DETACHED_PROCESS`, so it has no console or window of its own, as in the task
1.1 spike; a 10 s timeout). The helper runs, with ctypes:

1. `FreeConsole()`;
2. `AttachConsole(pid)`;
3. `SetConsoleCtrlHandler(None, True)`, so it ignores the signal itself;
4. `GenerateConsoleCtrlEvent(CTRL_BREAK_EVENT, pid)`, sent to the group, whose leader is the game.

It returns exit code 0 on success. The panel's own process never attaches to a console.

**The stop.** `game_runs.stop(server_id, grace_s, force=False)` keeps its immediate answer: the
server goes to STOPPING and the call returns. The routes pass the driver's `stop_grace_s` (default
60, a class attribute in `GameDriver`). A thread then:

1. sends Ctrl+Break;
2. for a watched game, waits up to the grace period for its watcher thread to end (the watcher owns
   the process handle);
3. if the game is still running, calls `kill_tree` as today and marks the run as forced, with why.

`_finish` still decides STOPPED from `stop_requested`, and writes "closed by itself" or "ended by
force, <why>" to the run log. For an unwatched game (after a panel restart), the same sequence runs
on a verified `process_watch` handle, and the thread records STOPPED with the exit code.

**A stop the panel did not finish.** If the panel stops while a game is stopping, the game is still
running when the panel comes back, and reconciliation re-attaches it in STOPPING. `reattach` then
runs the same `_stop_watched` with the driver's grace period, so a game that ignores the request
does not run on shown as stopping (found in task 3.3).

**Deleting a server** passes `force=True`: the game is ended at once, before the record goes, as
today, since there is nothing left to save it for.

**Restart.** `routers/servers._restart` already waits for the stop, up to 60 s. It now waits up to
the grace period plus 15 s.

**The mock game.** `tools/mock_server.py` gains `--on-break save|ignore`: it handles `SIGBREAK` by
printing "saving", then exits 0, or ignores it. This is how the tests check both paths with real
processes.

**Why not:**

- *`taskkill` without `/F`*: it sends `WM_CLOSE`, which windowless console games do not get.
- *Closing the console window*: there is none (`CREATE_NO_WINDOW`).
- *stdin commands (`get_stop_input`)*: stdin is null, and only some games read it.
- *RCON*: not every game has it (out of scope).

### D2. Automatic restart with a loop guard

**When it runs.** `game_runs` gains a module-level `on_crash` hook, set by `main.py` to
`server_service.auto_restart(server_id)`. `_Run._finish` calls it (on a new thread) after
recording CRASHED.

**What `auto_restart` does.**

- It reads the instance. If `auto_restart` is off, it returns.
- It keeps the crash times of the last 10 minutes per server (`collections.deque`, in memory: a
  panel restart resets the guard, which is acceptable, and reconciliation counts as one crash).
- With 3 crashes or more, it writes the runtime note `restart.gave_up`, with the count and the
  crash reason, and returns.
- Otherwise it waits 10 s (an injectable delay). If the server is still CRASHED (the operator did
  not act meanwhile) and no job is active, it starts it through the same `_start` the route uses
  (firewall included). It then writes the note `restart.done`, with the time and the reason.

**It never raises.** `auto_restart` runs on its own thread. If the server is deleted while it is
being handled (CI found the race: the instance read, then the server and its runtime row deleted
before the runtime is read, so `get_runtime(initial=...)` fails on the foreign key), nothing
happens. Any other error is logged.

**The note.** It goes in a new nullable runtime column `restart_note` (a stored message). A manual
start or stop clears it. The controls fragment shows it next to the firewall notice: a separate
column, because the two can coexist.

**Defaults.** Migration `0006` sets `auto_restart = 1` for existing servers, and
`database.create_instance` sets it for new ones. The column's own default stays 0: changing a
column default makes SQLite rebuild `server_instances`, and dropping the old table with foreign
keys on deletes the runtime rows and jobs that reference it (found in task 2.1). For the same
reason the migration adds its columns with a plain `ALTER TABLE ADD COLUMN`, not a batch.

### D3. Starting again after the panel or the machine restarts

`reconcile.reconcile` already returns `report.ended` (the ids settled to CRASHED as "ended while
the panel was down"). After it, the lifespan calls
`server_service.restart_after_panel(report.ended, ...)`, which runs `auto_restart(server_id, ...,
after_panel=True)` for each of them on its own thread, without waiting. That is the same guarded path
as D2, with the note `restart.after_panel` and no 10 s delay. A game still running was re-attached,
not in `ended`, so it is never started twice.

### D4. Scheduler: one asyncio loop in the lifespan

**The loop.** `core/scheduler.py` exposes `async def run(app_state, clock=now)`, started with
`asyncio.create_task` in the lifespan after reconciliation, and cancelled on shutdown.

**Every 30 seconds** it reads the servers with maintenance on. For each one, `due(server, now)` is a
pure function:

- the slots are today and yesterday at `maintenance_time`, on the local wall clock without a zone
  (yesterday's, so a 23:30 slot missed before midnight still runs at 00:10);
- it is due when `slot <= now < slot + 60 min` and `last_maintenance_at < slot`.

Comparing wall-clock times without a zone handles daylight saving with no zone data:
- a slot in the skipped hour is due at the first tick after it, still inside its window;
- a slot in the repeated hour does not run twice, because `last_maintenance_at` already equals it.

A due maintenance runs `maintenance.run(server_id)` in `asyncio.to_thread`, one server at a time
(so two backups never compete for the disk). Before running, `last_maintenance_at = slot` is
written, so a second tick, or a crash during the run, never runs it twice (spec "Two ticks in the
same minute").

**Why not:**

- *APScheduler*: a dependency removed in change 1, and not needed for once-a-day.
- *Windows Task Scheduler*: outside the panel, it needs admin setup, and it is harder to show and
  test.
- *A thread with `sleep`*: asyncio is already the panel's loop, and cancellation on shutdown comes
  for free.

### D5. One maintenance run

`core/maintenance.run(server_id, cfg, driver_for) -> Message`, called by
`maintenance.run_due(now, ...)`, which records each due slot before its run:

1. If a job is active, record `maintenance.skipped_job` and return.
2. Remember whether the game was running. If it was, stop it through `game_runs.stop` and wait for
   STOPPED or CRASHED, up to the grace period plus 30 s. If it is still not stopped, record
   `maintenance.not_stopped` and return without a backup (a game still writing its files would
   give a broken copy).
3. Create the backup with the same function as the manual route, factored out of
   `routers/servers.create_server_backup` into `server_service.create_backup(inst, driver, cfg,
   is_auto=True)`, and record it with `is_auto=1`.
4. Prune: delete the server's `is_auto` backups beyond `keep_auto_backups`, oldest first, file and
   record (D6).
5. If it was running, start it again through `server_service.start`, the one the route uses. If
   the start fails, the server crashes as usual and D2 applies.
6. Record the result in `server_instances.last_maintenance_result` (a stored message:
   `maintenance.done` or `maintenance.done_restarted` with the backup name and the time,
   `maintenance.backup_failed` with the reason, or `maintenance.skipped_job` with the job).

A backup failure never stops step 5. Each step is written to the panel log.

### D6. Retention of automatic backups

`database.list_backups_sync(server_id)` is filtered to `is_auto = 1` and sorted by `created_at`,
newest first. Entries beyond `keep_auto_backups` go through `backup_manager.delete_backup_file`
and `database.delete_backup_record`. Manual, uploaded and imported backups keep `is_auto = 0` and
are never selected. `keep_auto_backups` is an integer from 1 to 100, default 7.

### D7. Settings and results on the server page

**Storage.** Migration `0006` adds to `server_instances`:

- `maintenance_enabled` (integer, default 1);
- `maintenance_time` (text `HH:MM`, default `05:00`);
- `keep_auto_backups` (integer, default 7);
- `last_maintenance_at` and `last_maintenance_result` (text, nullable).

To `server_runtime` it adds `restart_note` (text, nullable).

**The section.** The server page gets a **Maintenance** card in the Configuration tab
(`partials/maintenance.html`). It has:

- an "Automatic restart after a crash" checkbox;
- a "Nightly maintenance" checkbox with a time input (`type="time"`, step 60) and a number input
  for the backups to keep;
- the next run (computed by `scheduler.next_run`, in the reader's language with `fmt_datetime`);
- the last result.

**Saving.** `POST /servers/{id}/maintenance` validates the time (`HH:MM`, 00:00–23:59) and the
count (1–100). On failure it answers 422 naming the field, in the reader's language, and saves
nothing. On success it swaps the card.

**The Backups tab.** It shows an "Automatic" badge (text) on `is_auto` rows.

**Saving never runs it at once.** On save, the latest slot already past counts as handled
(`scheduler.settled`). Otherwise, setting 08:30 at 09:00, or turning the maintenance on inside its
window, would stop the game at the next tick.

**The time field's focus ring.** Tab moves through a time field's hour and minute segments. On the
minutes, Chromium no longer matches `:focus` (or `:focus-visible`) on the field, only
`:focus-within`, so the shared focus rule in `input.css` gives time fields a ring on `:focus-within`
(found by the task 5.3 browser test).

### D8. Texts

New catalog keys in both languages:

- `restart.done`, `.gave_up` and `.after_panel`;
- `maintenance.done`, `.done_restarted`, `.skipped_job`, `.not_stopped` and `.backup_failed`;
- `maintenance.next`, `.last` and `.never`;
- the form labels and help, `server.maintenance.invalid_time` and `.invalid_keep`;
- `backup.automatic`.

### D9. What the drivers declare

`GameDriver.stop_grace_s: int = 60`. The current drivers keep 60. Windrose saves its RocksDB on
exit; if the owner sees it needs longer, it can be raised there. The game-hub-driver skill documents
it.

### D10. Testing

**Unit tests:**

- `scheduler.due` and `next_run` with a fake clock: before, inside and after the slot; the 60-minute
  window; already run; turned off; a slot at midnight, a late slot past midnight,
  and the skipped and repeated hours of a DST change (local wall-clock times);
- the crash guard counting, with a fake clock;
- the prune selection;
- the form validation;
- `console_signal` building its helper command (`-I`, no window).

**Integration (real mock processes):**

- a clean stop with `--on-break save` closes by itself and logs it;
- a clean stop with `--on-break ignore` is killed after a shortened `stop_grace_s`, and logs it;
- an automatic restart after a crash, with the delay shortened;
- a crash loop ends in `gave_up`;
- off means no restart;
- a manual stop means no restart;
- after a panel restart, a game that ended is started again and a still-running one is not
  duplicated;
- a whole maintenance of a running mock: stopped, backup `is_auto`, running again, pruned to N;
- a backup failure (a read-only backup folder) still restarts the game.

**API:**

- the Maintenance card renders, saves, and gives 422 for bad values in EN and ES;
- the notes and results in the controls and the card;
- the automatic badge in the Backups tab;
- the migration `0006` test.

**Browser:** the Maintenance card at phone width, and keyboard focus.

**Barriers.** The automatic restart hook and the scheduler run only when the environment variable
`GAMEHUB_UNATTENDED` is not `0` (`main.unattended_enabled`, on by default). The suite sets it to `0`
for every test and for the browser tests' panel, because its games crash and stop on purpose. Tests
that need them turn it on (an `app.state` flag would not reach the browser tests' panel, which is a
separate process). No test sends a real Ctrl+Break to anything but its own Python test games: a
conftest barrier on `console_signal.RUNNER` checks the target's executable.

## Risks / Trade-offs

- **A game that does not save on Ctrl+Break** keeps today's behaviour, killed after the grace
  period, only 60 s later. The run log says "ended by force", so the owner can tell. A driver can
  lower `stop_grace_s` for a game known to ignore it.
- **AttachConsole needs the game to have a console.** `CREATE_NO_WINDOW` still gives a console
  application a console (without a window).
  - **Task 1.1 (2026-11-29, Windows 11)** confirmed it. A Python game was launched with the
    launcher's flags (`CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW`, stdin null, output to a file).
    A helper with no console of its own (`DETACHED_PROCESS`, like the service) ran `FreeConsole`,
    `AttachConsole(pid)`, `SetConsoleCtrlHandler(None, True)` and
    `GenerateConsoleCtrlEvent(CTRL_BREAK_EVENT, pid)`. The helper exited 0, and the game's
    `SIGBREAK` handler ran; it exited 0 after 0.10 s. If it ever
  does not, the helper fails, `send_break` returns False, and the stop goes straight to the kill.
- **Maintenance downtime** is about one to two minutes at the chosen hour, which the owner
  accepted. It is visible on the page and can be moved or turned off.
- **The in-memory crash guard** resets on a panel restart. A crash loop across panel restarts is
  bounded by the service's own restart policy (WinSW: two restarts, then none).
- **Clock changes (DST).** A slot inside the skipped hour runs at the next tick within the 60-minute
  window. A repeated hour cannot run twice, because of `last_maintenance_at`.
- **Disk use.** At most `keep_auto_backups` ZIPs per server; the docs say how much that can be.

## Migration Plan

- **Panel update:**
  - migration `0006` adds the columns, sets `auto_restart = 1` on existing servers and fills the
    maintenance defaults (on at 05:00, keep 7), with a `.bak` copy as usual;
  - the scheduler starts with the panel;
  - the first maintenance runs at the next 05:00.
- **Rollback:** the older panel ignores the new columns (nullable, or with defaults), and its
  `auto_restart` is unused. The automatic backups stay as normal backups, which the older version
  shows like any other.

## Security

- **The helper process** runs the panel's own Python in isolated mode (`-I`), with a fixed script
  and an integer pid. It only sends a console control event to a pid the panel launched and
  verified (`process_watch` identity), never to an arbitrary process.
- **Deletions** are limited to the server's own `is_auto` backup records, and to their files inside
  the backups folder (`delete_backup_file` as today).
- **No new inputs** reach the filesystem or a shell: the time and the count are validated integers
  and `HH:MM`.

## Open Questions

- **Does Enshrouded save on Ctrl+Break?** The owner checks it on the real server, using the run log
  ("closed by itself" or "ended by force"). If not, its `stop_grace_s` could be shortened to 15 s, so
  stops are not slower than needed.
