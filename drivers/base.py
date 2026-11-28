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
    type: str  # text | number | checkbox | password | select | textarea
    default: Any = None
    required: bool = False
    placeholder: str = ""
    options: list[tuple[str, str]] = field(default_factory=list)  # [(value, label), ...]
    help_text: str = ""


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

    def get_install_command(self, steamcmd_path: str, install_path: str) -> list[str] | None:
        """Return SteamCMD command to install/update. None if not applicable."""
        if self.steam_app_id:
            return [
                steamcmd_path,
                "+@ShutdownOnFailedCommand", "1",
                "+@NoPromptForPassword", "1",
                "+force_install_dir", install_path,
                "+login", "anonymous",
                "+app_update", str(self.steam_app_id), "validate",
                "+quit",
            ]
        return None

    def get_update_command(self, steamcmd_path: str, install_path: str) -> list[str] | None:
        """Same as install for Steam games. Override for custom update logic."""
        return self.get_install_command(steamcmd_path, install_path)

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

    def uses_stdout(self) -> bool:
        """Return False if the server writes logs to file only (not stdout/stderr).
        When False, stdout/stderr are redirected to DEVNULL instead of a pipe."""
        return True

    def pre_start(self, install_path: str) -> None:
        """Called before launching the process. Override for cleanup tasks (e.g. stale locks)."""
        pass

    def pre_update(self, install_path: str) -> None:
        """Called before running an install/update. Default: same as pre_start."""
        self.pre_start(install_path)

    def get_ports(self, install_path: str) -> list[str]:
        """Ports players need (e.g. ["UDP 15637"]), shown by the deploy tool so the
        operator knows what to forward on the router. [] if unknown."""
        return []

    # --- Restore hooks ---

    def restore_fallback_path(self, install_path: str, member_path: str) -> str | None:
        """Map a ZIP entry that doesn't match get_backup_paths() to a path relative
        to install_path, or None to skip it. Lets the restorer accept loose save
        files (e.g. a ZIP of just the save folder's contents)."""
        return None

    def pre_restore(self, install_path: str, destinations: list[Path]) -> str | None:
        """Called right before a restore writes files (server is stopped), with the
        absolute paths about to be written. Use it to move current saves aside so
        old and new files don't mix — only if `destinations` actually touch them.
        Return a short message for the UI (e.g. where the old saves went) or None."""
        return None

    def post_restore(self, install_path: str) -> str | None:
        """Called after a restore wrote its files. Use it to fix values that only
        made sense on the machine the backup came from (bind IPs, absolute paths).
        Return a short message for the UI or None."""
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
