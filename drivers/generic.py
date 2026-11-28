"""
Generic driver for any executable that doesn't have a dedicated driver yet.
The user provides the executable path and optional launch arguments.
"""

from drivers.base import GameDriver, ConfigField


class GenericDriver(GameDriver):
    driver_name = "generic"
    display_name = "Generic / Custom"
    description = "Any executable. Configure the launch command and arguments manually."
    steam_app_id = None

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        exe = config.get("executable", "").strip()
        raw_args = config.get("arguments", "").strip()
        args = raw_args.split() if raw_args else []
        if not exe:
            raise ValueError("Generic driver requires 'executable' to be set in config.")
        return [exe, *args]

    def get_backup_paths(self, install_path: str) -> list[str]:
        return [install_path] if install_path else []

    def get_config_schema(self) -> list[ConfigField]:
        return [
            ConfigField(
                key="executable",
                label="Executable Path",
                type="text",
                required=True,
                placeholder="C:/gameservers/mygame/server.exe",
                help_text="Full path to the server executable.",
            ),
            ConfigField(
                key="arguments",
                label="Launch Arguments",
                type="text",
                placeholder="--port 7777 --maxplayers 20",
                help_text="Space-separated arguments appended to the executable.",
            ),
        ]

    def get_install_command(self, steamcmd_path: str, install_path: str) -> list[str] | None:
        return None


DRIVER = GenericDriver()
