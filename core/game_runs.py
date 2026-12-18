"""Game runs: start and stop through the state machine, follow the output, capture crashes
(design D6-D8, D10).

A run is one start of a game. Its console goes to a file (the game is detached, see
core.launcher) and a watcher thread follows that file and the game's own log file, writes every
line with a timestamp to the run log, keeps the last 50 lines, waits on the process handle and,
when the game ends, records why: stopped by the panel, or crashed with a plain-language reason.
"""

from __future__ import annotations

import collections
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from core import console_signal, exit_codes, firewall, game_process, jobs, messages, process_watch, runtime, tail
from core.logfiles import LogWriter, run_log_path
from core.process_watch import Identity, ProcessHandle
from core.processes import kill_tree
from core.runtime import InvalidTransition, State

logger = logging.getLogger(__name__)
LAST_LINES = 50
POLL_S = 0.25
DEFAULT_GRACE_S = 60     # GameDriver.stop_grace_s

# Called (on its own thread) with the server id when a game ends without a stop: the panel sets
# it to the automatic restart (change unattended-servers D2). None: nothing happens.
on_crash: Callable[[int], None] | None = None


class StartRefused(Exception):
    def __init__(self, message: messages.Message):
        self.message = message
        super().__init__(messages.render(message))


def _follow(path: Path, from_start: bool) -> tail.Follower:
    """Every line of a game output for the run log: no read limit and no skipping."""
    return tail.Follower(path, start="start" if from_start else "end", max_read=None, skip_over=None)


class _Run:
    def __init__(self, server_id: int, identity: Identity, handle: ProcessHandle, log: LogWriter,
                 tails: list[tuple[str, tail.Follower]]):
        self.server_id, self.identity, self.handle, self.log, self.tails = server_id, identity, handle, log, tails
        self.last: collections.deque[str] = collections.deque(maxlen=LAST_LINES)
        self.abandon = threading.Event()   # set by forget(): stop watching, record nothing
        self.forced: str | None = None     # why a stop had to end the game by force
        self.quiet = False                 # set by reset(): a crash calls no hook
        # The driver's own way to ask this game to close (change bellwright-driver D3), or None.
        self.close_request: Callable[[], bool | None] | None = None
        self.thread = threading.Thread(target=self._watch, name=f"game-run-{server_id}", daemon=True)

    def _pump(self, final: bool = False) -> None:
        for source, follower in self.tails:
            for line in follower.read(final).lines:
                if not line.strip():
                    continue
                self.log.write(line, source=source)
                self.last.append(line)

    def _watch(self) -> None:
        try:
            while not self.handle.wait(POLL_S):
                if self.abandon.is_set():
                    return
                self._pump()
            self._pump()
            self._pump(final=True)  # drain: a game that fails at once still leaves its lines
            self._finish(self.handle.exit_code())
        except Exception:
            logger.exception("Watcher of server %s failed", self.server_id)
        finally:
            self.handle.close()
            self.log.close()
            with _registry_lock:
                if _runs.get(self.server_id) is self:
                    del _runs[self.server_id]

    def _finish(self, code: int | None) -> None:
        row = runtime.get_runtime(self.server_id, initial=State.STOPPED)
        fields = {"last_exit_code": code, "last_exit_at": _now(), "last_lines": list(self.last), "pid": None}
        if row["stop_requested"]:
            if row["state"] == State.RUNNING:
                runtime.transition(self.server_id, State.STOPPING)
            runtime.transition(self.server_id, State.STOPPED, last_reason=None, **fields)
            self.log.write(_stopped_line(self.forced, code))
            return
        reason = exit_codes.reason(code) if code is not None else messages.message("exit.ended_while_panel_down")
        runtime.transition(self.server_id, State.CRASHED, last_reason=reason, **fields)
        self.log.write(f"Crashed: {messages.render(reason)}")
        hook = on_crash
        if hook is not None and not self.quiet:
            threading.Thread(target=hook, args=(self.server_id,), name=f"game-crash-{self.server_id}",
                             daemon=True).start()


_runs: dict[int, _Run] = {}
_registry_lock = threading.Lock()
_server_locks: dict[int, threading.Lock] = collections.defaultdict(threading.Lock)


def _stopped_line(forced: str | None, code: int | None) -> str:
    if forced is None:
        return f"Stopped by the panel: the game closed by itself (exit code {code})"
    return f"Stopped by the panel: the game was ended by force, {forced} (exit code {code})"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _crash_at_launch(server_id: int, log: LogWriter, error: Exception) -> dict[str, Any]:
    # A driver error that is a catalog message (e.g. "not installed") is the reason itself, so it is
    # shown in the reader's language; anything else is the launch failure with its detail.
    reason = (error.message if isinstance(error, messages.MessageError)
              else messages.message("exit.launch_failed", detail=str(error)))
    log.write(f"Could not launch: {messages.render(reason)}")
    log.close()
    return runtime.transition(server_id, State.CRASHED, last_reason=reason, last_exit_code=None,
                              last_exit_at=_now(), last_lines=[], pid=None)


def _open_firewall(server_id: int, driver: Any, install_path: str, config: dict, command: list,
                   log: LogWriter, enabled: bool) -> None:
    """Make the server's firewall rules match its declared ports (design D3) and keep the outcome
    as the server's notice: a stored message when it failed, nothing otherwise."""
    if not enabled:
        runtime.update_fields(server_id, notice=None)
        return
    try:
        connection = driver.get_connection(install_path, config) if hasattr(driver, "get_connection") else None
        ports = connection.ports if connection is not None else ()
    except Exception as exc:     # a driver that cannot read its own config: nothing to open
        log.write(f"Firewall: the game's ports could not be read ({exc!r})")
        ports = ()
    program = firewall.resolve_program(str(command[0]), install_path) if command else None
    result = firewall.ensure(server_id, program, ports)
    if result.ok:
        if result.ports:
            log.write(f"Firewall: {firewall.ports_text(result.ports)} open for {program}")
        runtime.update_fields(server_id, notice=None)
        return
    text = firewall.ports_text(result.ports)
    log.write(f"Firewall: could not open {text} ({result.detail}); the game starts anyway")
    runtime.update_fields(server_id, notice=messages.message("firewall.failed", ports=text))


def start(server_id: int, driver: Any, install_path: str, config: dict, data_dir: str | Path,
          firewall_enabled: bool = False) -> dict[str, Any]:
    """Start a stopped or crashed server; raises StartRefused if it cannot start now.

    With ``firewall_enabled`` the ports the driver declares are opened for the game's executable
    first (spec game-firewall); a firewall failure is a notice, never a reason not to start."""
    with _server_locks[server_id]:
        active = jobs.active_job(server_id)
        if active:
            raise StartRefused(messages.message(f"job.busy.{active['kind']}", job=active["id"]))
        try:
            runtime.transition(server_id, State.STARTING, stop_requested=False, last_reason=None,
                               last_lines=[], last_exit_code=None, last_exit_at=None, restart_note=None)
        except InvalidTransition as exc:
            if exc.current in (State.NOT_INSTALLED, State.INSTALLING):
                raise StartRefused(messages.message("server.start.not_installed")) from None
            raise StartRefused(messages.message("server.start.already_running")) from None

        started = datetime.now()
        run_log = run_log_path(data_dir, server_id, started)
        console = run_log.with_name(run_log.stem + ".console.log")
        log = LogWriter(run_log)
        try:
            driver.pre_start(install_path)
            command = driver.get_start_command(install_path, config)
            # Variables for the game's process only, such as secrets (change bellwright-driver D2)
            env = game_process.check_env(driver.get_start_environment(install_path, config)
                                         if hasattr(driver, "get_start_environment") else None)
        except Exception as exc:
            return _crash_at_launch(server_id, log, exc)
        _open_firewall(server_id, driver, install_path, config, command, log, firewall_enabled)
        log.write("Starting: " + " ".join(str(part) for part in command))
        if env:   # the names only: the values may be passwords
            log.write("Environment: " + ", ".join(sorted(env)))
        game_log = driver.get_log_path(install_path) if hasattr(driver, "get_log_path") else None
        tails = [("console", _follow(console, from_start=True))]
        if game_log:
            tails.append(("game-log", _follow(Path(game_log), from_start=False)))
        try:
            info = game_process.launch(command, cwd=install_path, console_log=console, env=env)
        except game_process.LaunchError as exc:
            return _crash_at_launch(server_id, log, exc)

        identity = Identity(info.pid, info.create_time or 0.0, info.exe)
        handle = ProcessHandle(info.handle, info.pid) if info.handle else process_watch.open_verified(identity)
        runtime.update_fields(server_id, pid=info.pid, pid_create_time=info.create_time, exe=info.exe,
                              console_log=str(console), run_log=str(run_log), started_at=started.astimezone()
                              .isoformat(timespec="seconds"), run_env=env or None)
        row = runtime.transition(server_id, State.RUNNING)
        if handle is None:  # gone before anything could watch it, and no handle came back
            log.write("The game ended before the panel could watch it")
            log.close()
            return runtime.transition(server_id, State.CRASHED, last_reason=messages.message("exit.ended_while_panel_down"),
                                      last_exit_at=_now(), pid=None)
        run = _Run(server_id, identity, handle, log, tails)
        run.close_request = _close_request(driver, install_path, env)
        with _registry_lock:
            _runs[server_id] = run
        run.thread.start()
        return row


def run_env(row: dict[str, Any] | None) -> dict[str, str]:
    """The environment the server's current run was started with (change bellwright-driver D2)."""
    return dict((row or {}).get("run_env") or {})


def stop(server_id: int, grace_s: float | None = None, force: bool = False) -> dict[str, Any]:
    """Stop a starting or running server (spec server-lifecycle "Stopping a server").

    The server goes to stopping at once and the answer comes back; in the background the game is
    asked to close (Ctrl+Break) and gets ``grace_s`` seconds (the driver's ``stop_grace_s``) to save
    and exit before it and its descendants are ended by force. ``force`` skips the request and
    ends it now, before returning (deleting a server does not wait for it to save)."""
    grace = DEFAULT_GRACE_S if grace_s is None else grace_s
    with _server_locks[server_id]:
        row = runtime.get_runtime(server_id, initial=State.STOPPED)
        if row["state"] not in (State.RUNNING, State.STARTING):
            return row
        row = runtime.transition(server_id, State.STOPPING, stop_requested=True, restart_note=None)
        with _registry_lock:
            run = _runs.get(server_id)
        if run is not None:
            if force:
                run.forced = "without waiting for it to close"
                kill_tree(run.identity.pid)
            else:
                threading.Thread(target=_stop_watched, args=(run, grace), name=f"game-stop-{server_id}",
                                 daemon=True).start()
            return row
        identity = Identity(row["pid"], row["pid_create_time"] or 0.0, row["exe"] or "") if row["pid"] else None
        if identity is None:
            return runtime.transition(server_id, State.STOPPED, pid=None)
        if force:
            return _stop_unwatched(server_id, identity, row.get("run_log"), grace, force=True)
        threading.Thread(target=_stop_unwatched, args=(server_id, identity, row.get("run_log"), grace),
                         name=f"game-stop-{server_id}", daemon=True).start()
        return row


def _close_request(driver: Any, install_path: str, env: dict[str, str] | None) -> Callable[[], bool | None] | None:
    """The driver's own close request for a run, bound to the environment the game got (D3)."""
    request = getattr(driver, "request_close", None)
    if not callable(request):
        return None
    return lambda: request(install_path, dict(env or {}))


def _ask_own_way(run: _Run) -> bool | None:
    """Ask the game to close in its driver's own way. True: delivered. False: not accepted (the
    reason stays in the panel log: nothing the game or the driver said reaches the run log). None:
    the driver has no way of its own."""
    if run.close_request is None:
        return None
    try:
        answer = run.close_request()
    except Exception:
        logger.warning("The close request of server %s failed", run.server_id, exc_info=True)
        answer = False
    if answer is None:
        return None
    if answer is True:
        run.log.write("Asked the game to save and close in its own way")
        return True
    run.log.write("The game's own close request was not accepted; sending Ctrl+Break")
    return False


def _stop_watched(run: _Run, grace: float, after_restart: bool = False) -> None:
    """Ask a watched game to close; end it by force if it is still there ``grace`` seconds after
    the stop began. The driver's own close request comes first, Ctrl+Break otherwise (change
    bellwright-driver D3); after a panel restart in the middle of a stop, a request that is not
    accepted is not followed by Ctrl+Break, since the game may be saving. Its watcher records the
    end (STOPPED, since a stop was requested) and how it ended."""
    deadline = time.monotonic() + grace
    try:
        own = _ask_own_way(run)
        if own is not True and not (after_restart and own is False):
            if not console_signal.send_break(run.identity.pid):
                run.forced = "the close request could not be sent"
        if run.forced is None:
            run.thread.join(max(0.0, deadline - time.monotonic()))
            if not run.thread.is_alive():
                return                       # it closed by itself
            run.forced = f"it did not close within {grace:g} s"
        kill_tree(run.identity.pid)
    except Exception:
        logger.exception("Stopping server %s failed", run.server_id)


def _stop_unwatched(server_id: int, identity: Identity, run_log: str | None, grace: float,
                    force: bool = False) -> dict[str, Any]:
    """The same for a game the panel does not watch (it kept running across a panel restart):
    wait on a verified handle, end it by force if needed, then record the stop."""
    fields: dict[str, Any] = {"pid": None, "last_reason": None}
    line = None
    try:
        handle = process_watch.open_verified(identity)
        if handle is not None:            # None: already gone, or the pid is not that game any more
            with handle:
                forced = "without waiting for it to close" if force else None
                if forced is None:
                    if not console_signal.send_break(identity.pid):
                        forced = "the close request could not be sent"
                    elif not handle.wait(grace):
                        forced = f"it did not close within {grace:g} s"
                if forced is not None:
                    kill_tree(identity.pid)
                    handle.wait(10)
                code = handle.exit_code()
            fields.update(last_exit_code=code, last_exit_at=_now())
            line = _stopped_line(forced, code)
    except Exception:
        logger.exception("Stopping server %s failed", server_id)
    finally:
        if line and run_log:
            log = LogWriter(run_log)
            log.write(line)
            log.close()
        row = runtime.transition(server_id, State.STOPPED, **fields)
    return row


def is_watched(server_id: int) -> bool:
    with _registry_lock:
        return server_id in _runs


def reset() -> None:
    """Kill every game this process watches and forget them (tests and shutdown)."""
    with _registry_lock:
        runs = list(_runs.values())
    for run in runs:
        run.quiet = True
        try:
            kill_tree(run.identity.pid, timeout=5)
        except Exception:
            pass
        run.thread.join(timeout=10)
    with _registry_lock:
        _runs.clear()


def reattach(server_id: int, row: dict[str, Any], driver: Any, install_path: str) -> bool:
    """Follow a game that kept running while the panel was down; False if it is not ours any more."""
    if not row.get("pid") or row.get("pid_create_time") is None:
        return False
    identity = Identity(row["pid"], row["pid_create_time"], row.get("exe") or "")
    handle = process_watch.open_verified(identity)
    if handle is None:
        return False
    log = LogWriter(row["run_log"]) if row.get("run_log") else LogWriter(
        run_log_path(Path(install_path), server_id, datetime.now()))
    log.write("Re-attached after a panel restart")
    tails = []
    if row.get("console_log"):
        tails.append(("console", _follow(Path(row["console_log"]), from_start=False)))
    game_log = driver.get_log_path(install_path) if driver is not None and hasattr(driver, "get_log_path") else None
    if game_log:
        tails.append(("game-log", _follow(Path(game_log), from_start=False)))
    run = _Run(server_id, identity, handle, log, tails)
    run.close_request = _close_request(driver, install_path, run_env(row))   # the run's own environment
    with _registry_lock:
        _runs[server_id] = run
    run.thread.start()
    if row.get("state") == State.STOPPING:
        # The panel stopped while it was stopping this game: finish that stop (a game that ignores
        # the close request would otherwise run on, shown as stopping). The game may be saving from
        # the first request, so a refused second one is not followed by Ctrl+Break.
        grace = getattr(driver, "stop_grace_s", None) or DEFAULT_GRACE_S
        threading.Thread(target=_stop_watched, args=(run, grace, True), name=f"game-stop-{server_id}",
                         daemon=True).start()
    return True


def forget() -> None:
    """Stop watching every game without touching it, as when the panel process ends."""
    with _registry_lock:
        runs = list(_runs.values())
    for run in runs:
        run.abandon.set()
    for run in runs:
        run.thread.join(timeout=10)
    with _registry_lock:
        _runs.clear()