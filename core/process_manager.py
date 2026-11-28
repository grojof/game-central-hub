import asyncio
import logging
import os
import subprocess
import threading
import psutil
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Optional

logger = logging.getLogger(__name__)

_INSTALL_ID_OFFSET = 100_000


@dataclass
class ProcessState:
    instance_id: int
    process: subprocess.Popen
    log_buffer: deque = field(default_factory=lambda: deque(maxlen=500))
    log_subscribers: set = field(default_factory=set)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    reader_thread: Optional[threading.Thread] = None
    watcher_thread: Optional[threading.Thread] = None
    tail_thread: Optional[threading.Thread] = None
    tail_stop: Optional[threading.Event] = None
    tail_path: Optional[str] = None
    tail_interval: float = 0.75


class ProcessManager:
    def __init__(self):
        self._processes: dict[int, ProcessState] = {}
        self._virtual_logs: dict[int, deque] = {}
        self._virtual_subscribers: dict[int, set] = {}

    def _ensure_virtual_log(self, instance_id: int) -> tuple[deque, set]:
        log_buffer = self._virtual_logs.get(instance_id)
        if log_buffer is None:
            log_buffer = deque(maxlen=500)
            self._virtual_logs[instance_id] = log_buffer
        subscribers = self._virtual_subscribers.get(instance_id)
        if subscribers is None:
            subscribers = set()
            self._virtual_subscribers[instance_id] = subscribers
        return log_buffer, subscribers

    async def start(
        self,
        instance_id: int,
        command: list[str],
        cwd: str,
        log_path: str | None = None,
        tail_interval: float = 0.75,
        no_window: bool = False,
        capture_stdout: bool = True,
    ) -> bool:
        if self.is_running(instance_id):
            return False
        try:
            if capture_stdout:
                kwargs: dict = dict(
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    cwd=cwd,
                    bufsize=0,
                )
            else:
                kwargs: dict = dict(
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    cwd=cwd,
                )
            if os.name == "nt" and no_window:
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            proc = subprocess.Popen(command, **kwargs)
            loop = asyncio.get_running_loop()
            state = ProcessState(instance_id=instance_id, process=proc)
            self._processes[instance_id] = state
            if capture_stdout:
                state.reader_thread = threading.Thread(
                    target=self._read_stdout,
                    args=(instance_id, state, loop),
                    daemon=True,
                    name=f"log-reader-{instance_id}",
                )
                state.reader_thread.start()
            state.watcher_thread = threading.Thread(
                target=self._watch_process,
                args=(instance_id, state),
                daemon=True,
                name=f"watcher-{instance_id}",
            )
            state.watcher_thread.start()
            if log_path:
                self.attach_log_tail(instance_id, log_path, loop=loop, interval=tail_interval)
            logger.info("Started process for instance %d (pid=%d)", instance_id, proc.pid)
            return True
        except Exception as e:
            logger.error("Failed to start instance %d: %r", instance_id, e, exc_info=True)
            return False

    async def stop(self, instance_id: int) -> bool:
        state = self._processes.get(instance_id)
        if not state:
            return False
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._kill_tree, state.process)
        self._stop_tail(instance_id, state)
        self._processes.pop(instance_id, None)
        logger.info("Stopped instance %d", instance_id)
        return True

    @staticmethod
    def _kill_tree(proc: "subprocess.Popen") -> None:
        """Terminate the process and all its children (handles launcher wrappers)."""
        try:
            parent = psutil.Process(proc.pid)
            children = parent.children(recursive=True)
        except psutil.NoSuchProcess:
            children = []
        # Terminate gracefully first
        targets = children + ([parent] if not isinstance(children, type(None)) else [])
        for p in targets:
            try:
                p.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        # Wait up to 10 s, then force-kill survivors
        _, alive = psutil.wait_procs(targets, timeout=10)
        for p in alive:
            try:
                p.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        # Also wait on the Popen object so the handle is released
        try:
            proc.wait(timeout=5)
        except Exception:
            pass

    async def restart(
        self,
        instance_id: int,
        command: list[str],
        cwd: str,
        log_path: str | None = None,
        tail_interval: float = 0.75,
        no_window: bool = False,
        capture_stdout: bool = True,
    ) -> bool:
        await self.stop(instance_id)
        await asyncio.sleep(1)
        return await self.start(
            instance_id,
            command,
            cwd,
            log_path=log_path,
            tail_interval=tail_interval,
            no_window=no_window,
            capture_stdout=capture_stdout,
        )

    def is_running(self, instance_id: int) -> bool:
        state = self._processes.get(instance_id)
        return bool(state and state.process.poll() is None)

    def get_log_buffer(self, instance_id: int) -> list[str]:
        state = self._processes.get(instance_id)
        if state:
            return list(state.log_buffer)
        virtual = self._virtual_logs.get(instance_id)
        return list(virtual) if virtual else []

    def get_stats(self, instance_id: int) -> dict:
        state = self._processes.get(instance_id)
        if not state or not self.is_running(instance_id):
            return {"running": False}
        try:
            ps = psutil.Process(state.process.pid)
            return {
                "running": True,
                "pid": state.process.pid,
                "cpu_percent": ps.cpu_percent(interval=None),
                "memory_mb": round(ps.memory_info().rss / 1024 / 1024, 1),
                "started_at": state.started_at.isoformat(),
            }
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return {"running": False}

    async def subscribe(self, instance_id: int, queue: asyncio.Queue):
        state = self._processes.get(instance_id)
        if state:
            state.log_subscribers.add(queue)
            return
        _, subscribers = self._ensure_virtual_log(instance_id)
        subscribers.add(queue)

    async def unsubscribe(self, instance_id: int, queue: asyncio.Queue):
        state = self._processes.get(instance_id)
        if state:
            state.log_subscribers.discard(queue)
            return
        subscribers = self._virtual_subscribers.get(instance_id)
        if subscribers:
            subscribers.discard(queue)

    def install_id(self, instance_id: int) -> int:
        """Virtual ID used to track an install/update process for a given instance."""
        return _INSTALL_ID_OFFSET + instance_id

    def publish_log(
        self,
        instance_id: int,
        line: str,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        state = self._processes.get(instance_id)
        if state:
            state.log_buffer.append(line)
            subscribers = list(state.log_subscribers)
        else:
            log_buffer, subscribers = self._ensure_virtual_log(instance_id)
            log_buffer.append(line)
            subscribers = list(subscribers)

        for queue in subscribers:
            try:
                if loop and loop.is_running():
                    loop.call_soon_threadsafe(queue.put_nowait, line)
                else:
                    queue.put_nowait(line)
            except Exception:
                pass

    def _read_stdout(self, instance_id: int, state: ProcessState, loop: asyncio.AbstractEventLoop):
        try:
            buf = b""
            while True:
                chunk = state.process.stdout.read(256)
                if not chunk:
                    break
                buf += chunk
                # Emit complete lines; keep partial line in buf
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    text = line.rstrip(b"\r").decode("utf-8", errors="replace")
                    state.log_buffer.append(text)
                    for q in list(state.log_subscribers):
                        try:
                            loop.call_soon_threadsafe(q.put_nowait, text)
                        except Exception:
                            pass
            # Flush remaining partial line if any
            if buf:
                text = buf.rstrip(b"\r").decode("utf-8", errors="replace")
                state.log_buffer.append(text)
                for q in list(state.log_subscribers):
                    try:
                        loop.call_soon_threadsafe(q.put_nowait, text)
                    except Exception:
                        pass
        except Exception as e:
            logger.debug("Log reader ended for instance %d: %s", instance_id, e)
        finally:
            # EOF (or an error) means we are done with the pipe: close it so a long-running panel
            # does not leak one file handle per game start.
            try:
                state.process.stdout.close()
            except Exception:
                pass
        # Do NOT pop _processes here — watcher_thread owns cleanup

    def _watch_process(self, instance_id: int, state: ProcessState):
        """Blocks until the process exits, then cleans up tracking."""
        state.process.wait()
        self._stop_tail(instance_id, state)
        returncode = state.process.returncode
        reason = self._format_exit_reason(returncode)
        if reason:
            self.publish_log(instance_id, f"[GameHub] Process exited with code {returncode}: {reason}")
            logger.warning(
                "Process for instance %d exited (rc=%s): %s",
                instance_id,
                returncode,
                reason,
            )
        else:
            logger.info("Process for instance %d exited (rc=%s)", instance_id, returncode)
        self._processes.pop(instance_id, None)

    def _format_exit_reason(self, returncode: int | None) -> str | None:
        if returncode is None or returncode == 0:
            return None

        windows_codes = {
            3221225477: "access violation (0xC0000005). The game process crashed.",
            3221225781: (
                "missing DLL/dependency (0xC0000135). On Windows Server this usually means "
                "Microsoft Visual C++ Redistributable x64 is missing, or another runtime DLL "
                "required by the dedicated server is not installed."
            ),
            3221225794: "application initialization failed (0xC0000142).",
        }
        return windows_codes.get(returncode)

    def attach_log_tail(
        self,
        instance_id: int,
        log_path: str,
        loop: asyncio.AbstractEventLoop | None = None,
        interval: float = 0.75,
    ) -> bool:
        state = self._processes.get(instance_id)
        if not state or not self.is_running(instance_id):
            return False
        if state.tail_thread and state.tail_thread.is_alive():
            return True
        state.tail_path = log_path
        state.tail_interval = interval
        state.tail_stop = threading.Event()
        state.tail_thread = threading.Thread(
            target=self._tail_file,
            args=(instance_id, state, loop),
            daemon=True,
            name=f"log-tail-{instance_id}",
        )
        state.tail_thread.start()
        return True

    def _stop_tail(self, instance_id: int, state: ProcessState | None = None) -> None:
        state = state or self._processes.get(instance_id)
        if not state:
            return
        if state.tail_stop:
            state.tail_stop.set()

    def _tail_file(
        self,
        instance_id: int,
        state: ProcessState,
        loop: asyncio.AbstractEventLoop | None,
    ) -> None:
        path = state.tail_path
        if not path:
            return
        position: int | None = None
        last_mtime: float | None = None
        handle = None

        while True:
            if state.tail_stop and state.tail_stop.is_set():
                break
            if not self.is_running(instance_id):
                break
            try:
                stat = os.stat(path)
                if handle is None:
                    handle = open(path, "r", encoding="utf-8", errors="replace")
                    position = stat.st_size
                    handle.seek(position)
                elif position is not None and stat.st_size < position:
                    handle.close()
                    handle = open(path, "r", encoding="utf-8", errors="replace")
                    position = 0
                elif last_mtime is not None and stat.st_mtime < last_mtime:
                    handle.close()
                    handle = open(path, "r", encoding="utf-8", errors="replace")
                    position = 0

                for line in handle:
                    text = line.rstrip("\r\n")
                    self.publish_log(instance_id, text, loop=loop)

                position = handle.tell()
                last_mtime = stat.st_mtime
            except FileNotFoundError:
                if handle:
                    handle.close()
                    handle = None
                position = None
                last_mtime = None
            except Exception as e:
                logger.debug("Log tailer ended for instance %d: %s", instance_id, e)

            time.sleep(state.tail_interval)

        if handle:
            try:
                handle.close()
            except Exception:
                pass


process_manager = ProcessManager()
