"""
Driver template for Game Central Hub.

Copy this file to drivers/<game_name>.py and fill in the TODOs.
See the game-hub-driver skill and drivers/base.py for the full contract.
"""

import json
from pathlib import Path

from drivers.base import ConfigField, GameDriver


class GameNameDriver(GameDriver):
    # TODO: fill in these fields
    driver_name = "game_name"          # lowercase, no spaces, equals the file name
    display_name = "Game Name"         # shown in the panel
    description = "Short description of the game server"
    steam_app_id = 0                   # dedicated SERVER App ID; None if not a Steam game
    requires = ["steamcmd"]            # remove for non-Steam games

    # -- Launch ---------------------------------------------------------------

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        # TODO: return the command as a list of strings (never one string with spaces).
        exe = Path(install_path) / "GameServer.exe"
        if not exe.exists():
            raise FileNotFoundError(
                f"{exe} not found. Install the server first with Install / Update."
            )
        return [str(exe), "-log"]

    # -- Backup ---------------------------------------------------------------

    def get_backup_paths(self, install_path: str) -> list[str]:
        # TODO: absolute paths of the folders/files to back up.
        return [str(Path(install_path) / "Saves")]

    # -- Config form ----------------------------------------------------------

    def get_config_schema(self) -> list[ConfigField]:
        # TODO: the fields shown in the panel's configuration tab.
        return [
            ConfigField(key="ServerName", label="Server name", type="text", required=True,
                        placeholder="My server"),
            ConfigField(key="MaxPlayers", label="Max players", type="number", default=10),
            ConfigField(key="Password", label="Server password", type="password",
                        help_text="Leave empty to keep the current password."),
        ]

    # -- Config file (only if the game has its own config file) ---------------

    def _config_path(self, install_path: str) -> Path:
        return Path(install_path) / "config" / "server.json"  # TODO: real path

    def read_config_file(self, install_path: str) -> dict:
        path = self._config_path(install_path)
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError:
            return {}  # readers degrade; writers must refuse (see write_config_file)

    def write_config_file(self, install_path: str, config: dict) -> None:
        path = self._config_path(install_path)
        current: dict = {}
        if path.exists():
            try:
                current = json.loads(path.read_text(encoding="utf-8-sig"))
            except ValueError as e:
                # Never overwrite a file we could not read: the panel shows this message.
                raise ValueError(f"{path.name} cannot be read ({e}); fix it by hand.") from e
        # Merge: keep keys this driver does not manage; empty values keep the current one.
        current.update({k: v for k, v in config.items() if isinstance(v, bool) or v not in (None, "")})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(current, indent=2), encoding="utf-8")


# REQUIRED: the loader registers the object with exactly this name.
DRIVER = GameNameDriver()
