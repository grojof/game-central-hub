"""
Generic driver for any executable that doesn't have a dedicated driver yet.
The user provides the executable path and optional launch arguments.
"""

from drivers.base import ConfigField, Connection, GameDriver, parse_ports
from core.messages import MessageError, message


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
            raise MessageError(message("game.generic.no_executable"))
        return [exe, *args]

    def get_connection(self, install_path: str, config: dict) -> Connection:
        # The ports the operator entered (spec server-connection); unknown without them. Saved
        # values are validated, so a bad one here is an old or hand-edited configuration.
        try:
            ports = parse_ports(config.get("ports", ""))
        except ValueError:
            ports = ()
        return Connection(ports=ports, known=True) if ports else Connection()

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
            ConfigField(
                key="ports",
                label="Ports",
                type="ports",
                placeholder="UDP 7777, TCP 27015",
                help_text="The ports players use, separated by commas. The panel opens them in Windows "
                          "Firewall for this server's executable and shows them in How to connect.",
            ),
        ]

DRIVER = GenericDriver()
