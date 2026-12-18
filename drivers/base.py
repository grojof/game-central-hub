from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class ConfigField:
    key: str
    label: str
    type: str  # text | number | checkbox | password | select | textarea | ports (see parse_ports)
    default: Any = None
    required: bool = False
    placeholder: str = ""
    options: list[tuple[str, str]] = field(default_factory=list)  # [(value, label), ...]
    help_text: str = ""


def parse_ports(text: str) -> tuple["Port", ...]:
    """The ports of a ``ports`` field, such as ``UDP 7777, TCP 27015``: comma-separated entries of a
    protocol (UDP or TCP, any case) and a port number from 1 to 65535; duplicates dropped, order
    kept, empty text means none. Raises ValueError on anything else."""
    ports: list[Port] = []
    if not str(text or "").strip():
        return ()
    for entry in str(text).split(","):
        parts = entry.split()
        if len(parts) != 2 or parts[0].upper() not in ("UDP", "TCP") or not parts[1].isdigit():
            raise ValueError(f"not a port: {entry.strip()!r}")
        number = int(parts[1])
        if not 1 <= number <= 65535:
            raise ValueError(f"port out of range: {number}")
        port = Port(parts[0].upper(), number, "game")
        if port not in ports:
            ports.append(port)
    return tuple(ports)


def format_ports(ports) -> str:
    """The normalised text of a ``ports`` field: ``UDP 7777, TCP 27015``."""
    return ", ".join(f"{p.protocol} {p.number}" for p in ports)


def valid_port(value, default: int) -> int:
    """A port number from a configuration value, or ``default`` when it is missing or invalid."""
    try:
        port = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return port if 1 <= port <= 65535 else default


@dataclass(frozen=True)
class Port:
    """A port players use: protocol ("UDP" or "TCP"), number and purpose ("game", "query")."""
    protocol: str
    number: int
    purpose: str


@dataclass(frozen=True)
class Connection:
    """How players reach a server (spec server-connection). ``known`` is False when the driver
    cannot tell (the panel then says so instead of guessing)."""
    ports: tuple[Port, ...] = ()
    invite_code: str | None = None
    known: bool = False


class GameDriver(ABC):
    driver_name: str = ""
    display_name: str = ""
    description: str = ""
    steam_app_id: Optional[int] = None
    # The server binary, relative to the install folder (forward slashes). An install counts as
    # complete only if this file exists, and it must be the file get_start_command() launches.
    # None for drivers without a Steam app (generic).
    server_executable: Optional[str] = None
    requires: list[str] = []  # e.g. ["steamcmd"] — checked before install/add
    # What the game needs from Windows: ids of "game_prerequisites" in prerequisites.json. The
    # System page and the installer summary list the games that need a missing one.
    prerequisites: tuple[str, ...] = ()
    # Seconds a game gets, from the start of the stop, to save and exit after the panel asks it to
    # close (request_close, or Ctrl+Break) before it is ended by force (spec server-lifecycle
    # "Stopping a server").
    stop_grace_s: int = 60
    # Password fields the game removes from its own file once it has read them (Dragonwilds'
    # AdminPassword). Saving the form with such a field empty keeps the panel's saved copy, and the
    # driver writes it back before each start. Every other field follows the game's file, so a
    # password removed from it by hand is not brought back (change dragonwilds-driver D5).
    panel_kept_fields: tuple[str, ...] = ()

    @abstractmethod
    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        """Return the command list to launch the server process."""

    @abstractmethod
    def get_backup_paths(self, install_path: str) -> list[str]:
        """Return absolute paths that should be included in a backup."""

    @abstractmethod
    def get_config_schema(self) -> list[ConfigField]:
        """Return field definitions used to render the config form in the UI."""

    # --- Install / Update ---

    # --- Config file I/O ---

    def read_config_file(self, install_path: str) -> dict:
        """Read driver config from disk and return as a dict for the UI form."""
        return {}

    def write_config_file(self, install_path: str, config: dict):
        """Write UI form values back to the driver-specific config file on disk."""
        pass

    # --- Optional helpers ---

    def get_stop_input(self, config: dict) -> str | None:
        """Text to send to stdin for a graceful shutdown. None = just terminate."""
        return None

    def get_log_path(self, install_path: str) -> str | None:
        """Return a server log file path to tail. None if not applicable."""
        return None

    def request_close(self, install_path: str, run_env: dict[str, str]) -> bool | None:
        """Ask the running game to save and close in its own way, with the environment it was
        started with (change bellwright-driver D3). True: the request reached the game (including
        "sent, but no answer"); False: it could not be delivered, and the panel sends Ctrl+Break.
        Must finish within 10 s. Default None: no way of its own, the panel sends Ctrl+Break."""
        return None

    def get_start_environment(self, install_path: str, config: dict) -> dict[str, str]:
        """Environment variables for the game's process only, added to the panel's own (change
        bellwright-driver D2). Use them for secrets such as passwords: unlike the command line, the
        run log shows only their names. Default: none."""
        return {}

    def pre_start(self, install_path: str) -> None:
        """Called before launching the process. Override for cleanup tasks (e.g. stale locks)."""
        pass

    def pre_update(self, install_path: str) -> None:
        """Called before running an install/update. Default: same as pre_start."""
        self.pre_start(install_path)

    def get_connection(self, install_path: str, config: dict) -> Connection:
        """How players reach this server, read from its own configuration (``config`` is the copy
        the panel saved, for values not in the game's files). Default: unknown."""
        return Connection()

    def get_ports(self, install_path: str) -> list[str]:
        """Ports players need (e.g. ["UDP 15637"]), printed by manage.py for the deploy tool."""
        return [f"{p.protocol} {p.number}" for p in self.get_connection(install_path, {}).ports]

    # --- Restore hooks ---

    def restore_fallback_path(self, install_path: str, member_path: str) -> str | None:
        """Map a ZIP entry that doesn't match get_backup_paths() to a path relative
        to install_path, or None to skip it. Lets the restorer accept loose save
        files (e.g. a ZIP of just the save folder's contents)."""
        return None

    def pre_restore(self, install_path: str, destinations: list[Path]) -> dict | str | None:
        """Called right before a restore writes files (server is stopped), with the
        absolute paths about to be written. Use it to move current saves aside so
        old and new files don't mix — only if `destinations` actually touch them.
        Return a short message for the UI (e.g. where the old saves went) or None."""
        return None

    def post_restore(self, install_path: str) -> dict | str | None:
        """Called after a restore wrote its files. Use it to fix values that only
        made sense on the machine the backup came from (bind IPs, absolute paths).
        Return a short catalog message for the UI (``message(key, ...)``) or None."""
        return None


class UE5DriverMixin:
    """
    Reusable mixin for Unreal Engine 5 dedicated servers on Windows.

    Handles the RocksDB LOCK file lifecycle that UE5 servers leave behind
    when hard-killed via TerminateProcess (Windows never gives the process time
    to release file locks).

    Usage:
        class MyUE5Driver(UE5DriverMixin, GameDriver):
            def _rocksdb_root(self, install_path: str) -> Path | None:
                return Path(install_path) / "Game" / "Saved" / "SaveProfiles" / "Default" / "RocksDB"

            def _process_name_fragment(self) -> str:
                return "mygameserver"
    """

    def _rocksdb_root(self, install_path: str) -> "Path | None":
        """Return the RocksDB directory path, or None if not applicable."""
        return None

    def _process_name_fragment(self) -> str:
        """Return a lowercase substring of the server executable name for live-process detection."""
        return ""

    def _is_server_process_running(self) -> bool:
        fragment = self._process_name_fragment().lower()
        if not fragment:
            return False
        try:
            import psutil
            return any(
                fragment in (p.info.get("name") or "").lower()
                for p in psutil.process_iter(["name"])
            )
        except Exception:
            return False

    def _clean_rocksdb_locks(self, install_path: str) -> None:
        """Remove stale RocksDB LOCK files — only if no server process is running."""
        if self._is_server_process_running():
            return
        root = self._rocksdb_root(install_path)
        if not root or not root.exists():
            return
        for lock_file in root.rglob("LOCK"):
            try:
                lock_file.unlink(missing_ok=True)
                logger.info("Removed stale RocksDB LOCK: %s", lock_file)
            except PermissionError:
                pass  # File is held — server may have just restarted
            except Exception as e:
                logger.warning("Could not remove LOCK %s: %s", lock_file, e)

    def pre_start(self, install_path: str) -> None:
        self._clean_rocksdb_locks(install_path)

    def pre_update(self, install_path: str) -> None:
        self._clean_rocksdb_locks(install_path)
