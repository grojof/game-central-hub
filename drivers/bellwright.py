"""
Bellwright dedicated server driver (change bellwright-driver).

SteamCMD App ID : 4664430 (free Steam tool, anonymous login, Windows only)
Game App ID     : 1812450
Engine          : Unreal Engine 5

Facts observed on a real install (build 27321486), see the change's design.md:
- Steam's BellwrightServer.exe starts the real server as a child; the panel starts that one directly.
- Everything is set on the command line: the map (with MaxSessionPlayers), -PlatformMode,
  -ServerName, -SaveFile, -UserDir, -Port, -PingPort. There is no settings file to edit.
- Crossplay mode is listed in the game's server browser through EOS; Steam mode without
  -SteamServer=1 is LAN only.
- Ctrl+Break ends the server without saving. Its admin connection (127.0.0.1, enabled by the
  MIST_ADMIN_SECRET and MIST_ADMIN_PORT environment variables) has a `shutdown` command that saves
  the world and exits cleanly; the panel stops it that way (request_close).
- The join password goes in MIST_SERVER_PASSWORD: as -ServerPassword it is printed in the game's log.
- Saves: Bellwright/Saved/SaveGames/<SaveFile>_auto.sav (+ _backup0) and ServerIdentity.sav.
"""

from __future__ import annotations

import json
import logging
import secrets
import socket
import time
from pathlib import Path, PurePosixPath

from core.messages import MissingPathError, message
from drivers.base import ConfigField, Connection, GameDriver, Port, valid_port

GAME_DIR = "Bellwright"
MAP = "Karvenia_08"
DEFAULT_PORT = 7777
DEFAULT_PING_PORT = 27265
ADMIN_TIMEOUT_S = 10          # the whole close request, connection included (design D3, D4)
ADMIN_MAX_LINE = 64 * 1024    # longest line read from the admin connection

logger = logging.getLogger(__name__)


def _one_line(value) -> str:
    """A value as one command-line argument: no line breaks, NUL or quotes, outer spaces removed."""
    text = str(value or "")
    for character in ("\r", "\n", "\x00", '"'):
        text = text.replace(character, "")
    return text.strip()


def _player_limit(value) -> int | None:
    """A whole number of 1 or more (the form stores numbers as int or float), else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        value = int(value) if value.is_integer() else None
    try:
        limit = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return limit if limit > 0 else None


def _read_line(stream, deadline: float, sock: socket.socket) -> dict | None:
    """One JSON object line from the admin connection, or None (timeout, too long, not JSON)."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    sock.settimeout(remaining)
    try:
        line = stream.readline(ADMIN_MAX_LINE + 1)
    except OSError:
        return None
    if not line or len(line) > ADMIN_MAX_LINE or not line.endswith(b"\n"):
        return None
    try:
        data = json.loads(line)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _admin_command(port: int, secret: str, cmd: str, args: dict | None = None) -> tuple[bool, dict | None]:
    """Send one command on Bellwright's admin connection (127.0.0.1 only), all within
    ADMIN_TIMEOUT_S. Returns (sent, reply): whether the command line went out, and the server's
    reply if a valid one came. The exchange is the one recorded from the real server: the secret
    line, a hello line, the command line, one reply line (tests/fixtures/bellwright)."""
    deadline = time.monotonic() + ADMIN_TIMEOUT_S
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=ADMIN_TIMEOUT_S) as sock:
            stream = sock.makefile("rwb")
            stream.write(json.dumps({"secret": secret}).encode() + b"\n")
            stream.flush()
            hello = _read_line(stream, deadline, sock)
            if not hello or hello.get("hello") is not True:
                return False, None
            stream.write(json.dumps({"id": 1, "cmd": cmd, "args": args or {}}).encode() + b"\n")
            stream.flush()
            return True, _read_line(stream, deadline, sock)
    except (OSError, ValueError):
        return False, None


def _free_local_port() -> int:
    """A TCP port free on 127.0.0.1 now: the system's pick for port 0 (design D4)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class BellwrightDriver(GameDriver):
    driver_name = "bellwright"
    display_name = "Bellwright"
    description = "Medieval survival and village building - Unreal Engine 5. Listed in the game's server browser."
    steam_app_id = 4664430
    server_executable = "Bellwright/Binaries/Win64/BellwrightServer-Win64-Shipping.exe"
    requires = ["steamcmd"]
    prerequisites = ("vc_runtime", "app_compat", "media_foundation", "dsound")
    # The world is saved on the admin connection's shutdown; a big world with players needs time,
    # and a kill during the save is the worst outcome (design D4).
    stop_grace_s = 120

    # -- Launch (design D1) --------------------------------------------------------

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        root = Path(install_path)
        exe = root / self.server_executable
        if not exe.exists():
            raise MissingPathError(message("game.not_installed", path=str(root)))
        limit = _player_limit(config.get("MaxPlayers"))
        command = [str(exe), f"{MAP}?listen" + (f"?MaxSessionPlayers={limit}" if limit else ""),
                   "-PlatformMode=Crossplay"]
        if name := _one_line(config.get("ServerName")):
            command.append(f"-ServerName={name}")
        if world := _one_line(config.get("SaveFile")):
            command.append(f"-SaveFile={world}")
        command += [f"-UserDir={root / GAME_DIR}",
                    f"-Port={valid_port(config.get('Port'), DEFAULT_PORT)}",
                    f"-PingPort={valid_port(config.get('PingPort'), DEFAULT_PING_PORT)}",
                    "-nullrhi", "-unattended", "-log"]
        return command

    def get_start_environment(self, install_path: str, config: dict) -> dict[str, str]:
        """The admin connection's port and secret, new at every start, and the join password: the
        game reads them from its environment, and as -ServerPassword it would print the password
        in its own log (design D4). The panel keeps them with the run for request_close."""
        env = {"MIST_ADMIN_PORT": str(_free_local_port()), "MIST_ADMIN_SECRET": secrets.token_hex(32)}
        password = str(config.get("ServerPassword") or "")
        if password:
            env["MIST_SERVER_PASSWORD"] = password
        return env

    def request_close(self, install_path: str, run_env: dict[str, str]) -> bool:
        """Ask the server to save the world and exit through its admin connection (design D4).
        True once the shutdown command was sent, unless the server refused it: with no answer the
        game may already be saving, and Ctrl+Break would end it before the save."""
        secret = run_env.get("MIST_ADMIN_SECRET")
        try:
            port = int(run_env.get("MIST_ADMIN_PORT", ""))
        except ValueError:
            return False
        if not secret:
            return False
        sent, reply = _admin_command(port, secret, "shutdown")
        if not sent:
            logger.warning("Bellwright: the admin connection on 127.0.0.1:%s did not accept the request", port)
            return False
        if reply is not None and reply.get("ok") is False:
            logger.warning("Bellwright: the server refused the shutdown request (%s)", reply.get("error"))
            return False
        return True

    def get_log_path(self, install_path: str) -> str | None:
        return str(Path(install_path) / GAME_DIR / "Saved" / "Logs" / "Bellwright.log")

    # -- Backup -----------------------------------------------------------------

    def get_backup_paths(self, install_path: str) -> list[str]:
        # The world saves (<world>_auto.sav and its rolling _backup0) and ServerIdentity.sav, which
        # holds the server code players keep in their favourites. The admin secret is never here.
        return [str(Path(install_path) / GAME_DIR / "Saved" / "SaveGames")]

    def restore_fallback_path(self, install_path: str, member_path: str) -> str | None:
        # A world brought from single-player is a loose .sav: it goes to the saves folder by its
        # file name only (design D5). Anything else in such a ZIP is skipped.
        name = PurePosixPath(member_path.replace("\\", "/")).name
        if not name.lower().endswith(".sav") or name.startswith("."):
            return None
        return f"{GAME_DIR}/Saved/SaveGames/{name}"

    # -- How to connect (design D5) ---------------------------------------------------

    def get_connection(self, install_path: str, config: dict) -> Connection:
        # The game reads its ports from the command line only, so they live in the panel's saved
        # configuration. The admin port listens on 127.0.0.1 and is never listed or opened.
        return Connection(ports=(Port("UDP", valid_port(config.get("Port"), DEFAULT_PORT), "game"),
                                 Port("UDP", valid_port(config.get("PingPort"), DEFAULT_PING_PORT), "ping")),
                          known=True)

    # -- Config form (design D5) ------------------------------------------------------

    def get_config_schema(self) -> list[ConfigField]:
        return [
            ConfigField("ServerName", "Server name", "text", placeholder="My Bellwright server",
                        help_text="The name players see in the game's server browser."),
            ConfigField("SaveFile", "World name", "text", placeholder="World",
                        help_text="The world's save: <name>_auto.sav in Bellwright/Saved/SaveGames. It is "
                                  "created on the first start. Empty keeps the game's name, World."),
            ConfigField("ServerPassword", "Join password", "password",
                        help_text="Players need it to join. Leave empty to keep the current one; once "
                                  "set, it cannot be removed from here."),
            ConfigField("MaxPlayers", "Max players", "number", placeholder="45",
                        help_text="A whole number. Empty keeps the game's own limit, 45."),
            ConfigField("Port", "Game port", "number", default=DEFAULT_PORT,
                        help_text="UDP port players connect to. Applied at the next start."),
            ConfigField("PingPort", "Ping port", "number", default=DEFAULT_PING_PORT,
                        help_text="UDP port the server browser uses to show this server's ping."),
        ]


DRIVER = BellwrightDriver()
