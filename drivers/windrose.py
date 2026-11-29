"""
Windrose dedicated server driver.

SteamCMD App ID : 4129620
Game App ID     : 3041230
Platform        : Windows only
RCON            : None natively

Config files:
  ServerDescription.json
  Path: <install>/R5/ServerDescription.json

Backup target:
  <install>/R5/Saved/
"""

import json
import logging
import shutil
from pathlib import Path

from drivers.base import GameDriver, ConfigField, UE5DriverMixin, Connection
from core.messages import MissingPathError, message

logger = logging.getLogger(__name__)


class WindroseDriver(UE5DriverMixin, GameDriver):
    driver_name = "windrose"
    display_name = "Windrose"
    prerequisites = ("vc_runtime", "directx", "app_compat", "media_foundation", "dsound")
    description = "Naval survival game - Unreal Engine 5, Windows only. No native RCON."
    steam_app_id = 4129620
    server_executable = "R5/Binaries/Win64/WindroseServer-Win64-Shipping.exe"  # the real server, not the wrapper
    requires = ["steamcmd"]

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        root = Path(install_path)
        # WindroseServer.exe is a wrapper that spawns the real process and exits
        # immediately, breaking process tracking (is_running / stop). We call the
        # shipping binary directly instead; pre_start() already handles everything
        # the wrapper would do (steam_appid.txt + Steamworks DLLs).
        exe = root / "R5" / "Binaries" / "Win64" / "WindroseServer-Win64-Shipping.exe"
        if exe.exists():
            logger.info("Starting via shipping binary: %s", exe)
            return [str(exe), "-log"]

        bat = root / "StartServerForeground.bat"
        if bat.exists():
            logger.info("Starting via batch launcher: %s", bat)
            return ["cmd.exe", "/c", str(bat)]

        launcher = root / "WindroseServer.exe"
        if launcher.exists():
            logger.warning(
                "Falling back to wrapper exe %s — process tracking may be unreliable", launcher
            )
            return [str(launcher), "-log"]

        raise MissingPathError(message("game.not_installed", path=str(root)))

    def get_backup_paths(self, install_path: str) -> list[str]:
        root = Path(install_path) / "R5"
        return [
            str(root / "ServerDescription.json"),
            str(root / "Saved" / "SaveProfiles"),
            str(root / "Saved" / "Config" / "WindowsServer"),
        ]

    def pre_start(self, install_path: str) -> None:
        super().pre_start(install_path)
        root = Path(install_path)
        self._ensure_steam_appid(root)
        self._copy_steamworks_dlls(root)

    def _ensure_steam_appid(self, root: Path) -> None:
        appid_path = root / "steam_appid.txt"
        try:
            if not appid_path.exists() or appid_path.read_text(encoding="utf-8").strip() != str(self.steam_app_id):
                appid_path.write_text(str(self.steam_app_id), encoding="utf-8")
        except Exception as e:
            logger.warning("Could not write %s: %s", appid_path, e)

    def _copy_steamworks_dlls(self, root: Path) -> None:
        candidate_sources = [
            Path(r"C:\gamehub\steamcmd"),
            Path(r"C:\steamcmd"),
            Path(r"C:\Program Files\SteamCMD"),
            Path(r"C:\Program Files (x86)\SteamCMD"),
        ]
        dll_names = ("steamclient64.dll", "tier0_s64.dll", "vstdlib_s64.dll")
        targets = [
            root,
            root / "R5" / "Binaries" / "Win64",
        ]

        for source_dir in candidate_sources:
            if not source_dir.exists():
                continue
            available = [source_dir / name for name in dll_names if (source_dir / name).exists()]
            if not available:
                continue

            for target_dir in targets:
                if not target_dir.exists():
                    continue
                for source in available:
                    destination = target_dir / source.name
                    try:
                        if not destination.exists() or source.stat().st_mtime > destination.stat().st_mtime:
                            shutil.copy2(source, destination)
                            logger.info("Copied Steamworks runtime DLL: %s -> %s", source, destination)
                    except Exception as e:
                        logger.warning("Could not copy Steamworks DLL %s to %s: %s", source, target_dir, e)
            return

    def get_config_schema(self) -> list[ConfigField]:
        return [
            ConfigField(
                "ServerName",
                "Server Name",
                "text",
                required=True,
                placeholder="My Windrose Server",
            ),
            ConfigField(
                "InviteCode",
                "Invite Code",
                "text",
                placeholder="Leave empty to keep the current or generated one",
            ),
            ConfigField("MaxPlayerCount", "Max Players", "number", default=8),
            ConfigField(
                "IsPasswordProtected", "Password Protected", "checkbox", default=False
            ),
            ConfigField(
                "Password",
                "Server Password",
                "password",
                placeholder="Leave empty for no password",
            ),
            ConfigField(
                "WorldIslandId",
                "World Island ID",
                "text",
                placeholder="Must match WorldDescription.json IslandId",
            ),
            ConfigField(
                "P2pProxyAddress",
                "P2P Proxy Address",
                "text",
                placeholder="Leave empty to keep the current or default one",
            ),
        ]

    def list_worlds(self, install_path: str) -> list[dict]:
        """
        Returns a list of world dicts found in the RocksDB Worlds directory.
        Each dict: {"id": str, "path": str}
        Worlds live at: R5/Saved/SaveProfiles/Default/RocksDB/<version>/Worlds/<world-id>/
        """
        base = Path(install_path) / "R5" / "Saved" / "SaveProfiles" / "Default" / "RocksDB"
        worlds = []
        if not base.exists():
            return worlds
        # Walk one level of version dirs, then into Worlds/
        for version_dir in sorted(base.iterdir()):
            if not version_dir.is_dir():
                continue
            worlds_dir = version_dir / "Worlds"
            if not worlds_dir.exists():
                continue
            for world_dir in sorted(worlds_dir.iterdir()):
                if world_dir.is_dir():
                    worlds.append({"id": world_dir.name, "path": str(world_dir)})
        return worlds

    def _server_desc_path(self, install_path: str) -> Path:
        return Path(install_path) / "R5" / "ServerDescription.json"

    def get_connection(self, install_path: str, config: dict) -> Connection:
        # Players join with the invite code (P2P through Windrose's service): no ports to forward.
        # The server writes the code into ServerDescription.json on its first start.
        code = str(self.read_config_file(install_path).get("InviteCode") or "").strip()
        return Connection(invite_code=code or None, known=True)

    def read_config_file(self, install_path: str) -> dict:
        path = self._server_desc_path(install_path)

        if not path.exists():
            return {}

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}

        return data.get("ServerDescription_Persistent", data)

    def write_config_file(self, install_path: str, config: dict):
        path = self._server_desc_path(install_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        current = {}
        if path.exists():
            try:
                current = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                current = {}

        persistent = current.get("ServerDescription_Persistent", current.copy())

        for key, value in config.items():
            if value not in (None, ""):
                persistent[key] = value

        for preserved_key in ("PersistentServerId", "InviteCode"):
            if preserved_key in current and preserved_key not in persistent:
                persistent[preserved_key] = current[preserved_key]

        if "ServerDescription_Persistent" in current:
            current["ServerDescription_Persistent"] = persistent
            output = current
        else:
            output = persistent

        path.write_text(json.dumps(output, indent=2), encoding="utf-8")

    def get_log_path(self, install_path: str) -> str | None:
        return str(Path(install_path) / "R5" / "Saved" / "Logs" / "R5.log")

    def _rocksdb_root(self, install_path: str) -> Path:
        return Path(install_path) / "R5" / "Saved" / "SaveProfiles" / "Default" / "RocksDB"

    def _process_name_fragment(self) -> str:
        return "windrose"


DRIVER = WindroseDriver()
