"""
RuneScape: Dragonwilds dedicated server driver (change dragonwilds-driver).

SteamCMD App ID : 4019830 (free Steam tool, anonymous login)
Game App ID     : 1374490
Engine          : Unreal Engine 5

Facts observed on a real install (build 27267061), see the change's design.md:
- Steam's launcher RSDragonwildsServer.exe starts the real server as a second process
  (`RSDragonwildsServer-Win64-Shipping.exe RSDragonwilds -log`); the panel starts that one directly.
- Settings: RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini, section
  [/Script/Dominion.DedicatedServerSettings]. The game rewrites the file at every start (UTF-8, no
  BOM, CRLF) and removes AdminPassword from it.
- Without OwnerId the server never opens a world.
- Ports come only from the command line: -Port (UDP 7777) and -BeaconPort (UDP 8888, the world
  settings beacon).
- Saves: RSDragonwilds/Saved/SaveGames/<DefaultWorldName>.sav, created when missing.
- Ctrl+Break: "Engine exit requested (reason: ConsoleCtrl RequestExit)", gone in under a second.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from core.messages import MessageError, MissingPathError, message
from drivers.base import ConfigField, Connection, GameDriver, Port, valid_port

GAME_DIR = "RSDragonwilds"
DEFAULT_PORT = 7777
DEFAULT_BEACON_PORT = 8888
SECTION = "/Script/Dominion.DedicatedServerSettings"
# The form fields kept in the game's settings file; the ports only go on the command line.
FILE_FIELDS = ("OwnerId", "ServerName", "DefaultWorldName", "AdminPassword", "WorldPassword", "PlatformPolicy")


class _Unreadable(Exception):
    """The settings file exists but is not text the game could have written."""


def _decode(data: bytes) -> str:
    # The game writes UTF-8 without a BOM and also reads UTF-16 with a BOM (design D3).
    try:
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            return data.decode("utf-16")
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _Unreadable(str(exc)) from exc


def _key_of(line: str) -> str | None:
    """The key of a plain ``Key=value`` line (lower-cased), None for anything else."""
    stripped = line.strip()
    if not stripped or stripped[0] in ";#[+-.!" or "=" not in stripped:
        return None
    return stripped.split("=", 1)[0].strip().lower()


def _is_section(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("[") and stripped.endswith("]")


def _read_section(text: str) -> dict:
    values: dict = {}
    inside = False
    wanted = {name.lower(): name for name in FILE_FIELDS}
    for line in text.splitlines():
        if _is_section(line):
            inside = line.strip()[1:-1] == SECTION
            continue
        key = _key_of(line) if inside else None
        if key in wanted:
            values[wanted[key]] = line.split("=", 1)[1].strip()
    return values


def _edit_section(text: str | None, updates: dict[str, str]) -> str:
    """``text`` with ``updates`` set in the settings section: lines replaced in place, missing keys
    added after the section's last entry, the section added at the end when missing. Every other
    line keeps its text and order; lines end in CRLF, as the game writes them."""
    lines = text.splitlines() if text else []
    pending = dict(updates)
    by_key = {name.lower(): name for name in pending}
    start = next((i for i, line in enumerate(lines) if _is_section(line) and line.strip()[1:-1] == SECTION), None)
    if start is None:
        lines.append(f"[{SECTION}]")
        start = len(lines) - 1
    end = next((i for i in range(start + 1, len(lines)) if _is_section(lines[i])), len(lines))
    last_entry = start
    for i in range(start + 1, end):
        if lines[i].strip():
            last_entry = i
        name = by_key.get(_key_of(lines[i]) or "")
        if name in pending:
            lines[i] = f"{name}={pending.pop(name)}"
    lines[last_entry + 1:last_entry + 1] = [f"{name}={value}" for name, value in pending.items()]
    return "\r\n".join(lines) + "\r\n"


def _clean(value) -> str:
    # One line only: a value can never add a key or a section to the file.
    return str(value).replace("\r", "").replace("\n", "")


class DragonwildsDriver(GameDriver):
    driver_name = "dragonwilds"
    display_name = "RuneScape: Dragonwilds"
    description = "Survival game - Unreal Engine 5. Needs your Player ID as the server owner."
    steam_app_id = 4019830
    server_executable = "RSDragonwilds/Binaries/Win64/RSDragonwildsServer-Win64-Shipping.exe"
    requires = ["steamcmd"]
    prerequisites = ("vc_runtime", "app_compat", "media_foundation", "dsound")
    # The game deletes AdminPassword from its file at every start (design D5).
    panel_kept_fields = ("AdminPassword",)

    # -- Launch -----------------------------------------------------------------

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        """The server program with the project name and the ports (design D1). Before returning it,
        puts back what the game needs in its file: the Owner ID when only the panel has it, and
        the admin password, which the game removes at every start (design D4, D5)."""
        exe = Path(install_path) / self.server_executable
        if not exe.exists():
            raise MissingPathError(message("game.not_installed", path=str(Path(install_path))))
        owner_in_file = str(self.read_config_file(install_path).get("OwnerId") or "").strip()
        saved_owner = str(config.get("OwnerId") or "").strip()
        if not owner_in_file and not saved_owner:
            raise MessageError(message("game.dragonwilds.owner_missing"))
        # The file wins for the Owner ID (it may have been edited by hand); an unreadable file is
        # refused here and becomes the reason the start failed.
        self._set_in_file(install_path, {"OwnerId": None if owner_in_file else saved_owner,
                                         "AdminPassword": config.get("AdminPassword")})
        port = valid_port(config.get("Port"), DEFAULT_PORT)
        beacon = valid_port(config.get("BeaconPort"), DEFAULT_BEACON_PORT)
        return [str(exe), GAME_DIR, "-log", f"-Port={port}", f"-BeaconPort={beacon}"]

    def get_connection(self, install_path: str, config: dict) -> Connection:
        # The game reads its ports only from the command line, so they live in the panel's saved
        # configuration (design D2). Players find the server by name in the game's list.
        return Connection(ports=(Port("UDP", valid_port(config.get("Port"), DEFAULT_PORT), "game"),
                                 Port("UDP", valid_port(config.get("BeaconPort"), DEFAULT_BEACON_PORT), "beacon")),
                          known=True)

    def get_log_path(self, install_path: str) -> str | None:
        return str(Path(install_path) / GAME_DIR / "Saved" / "Logs" / "RSDragonwilds.log")

    # -- Settings file (design D3) -------------------------------------------------

    def _ini_path(self, install_path: str) -> Path:
        return Path(install_path) / GAME_DIR / "Saved" / "Config" / "WindowsServer" / "DedicatedServer.ini"

    def read_config_file(self, install_path: str) -> dict:
        path = self._ini_path(install_path)
        try:
            return _read_section(_decode(path.read_bytes()))
        except (OSError, _Unreadable):
            return {}   # readers degrade; writers refuse (write_config_file)

    def write_config_file(self, install_path: str, config: dict) -> None:
        self._set_in_file(install_path, {name: config.get(name) for name in FILE_FIELDS})

    def _set_in_file(self, install_path: str, values: dict) -> None:
        updates = {name: _clean(value) for name, value in values.items() if value not in (None, "")}
        if not updates:
            return
        path = self._ini_path(install_path)
        text = None
        if path.exists():
            try:
                text = _decode(path.read_bytes())
            except _Unreadable as exc:
                # Never overwrite a file we could not read (skill rule 7).
                raise MessageError(message("game.config.unreadable", file=path.name, reason=str(exc))) from exc
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_edit_section(text, updates).encode("utf-8"))

    # -- Backup -----------------------------------------------------------------

    def _saved(self, install_path: str) -> Path:
        return Path(install_path) / GAME_DIR / "Saved"

    def get_backup_paths(self, install_path: str) -> list[str]:
        # One .sav per world, the settings file and the bans list; a missing path is skipped.
        saved = self._saved(install_path)
        return [str(saved / "SaveGames"), str(self._ini_path(install_path)),
                str(saved / "ServerModerationData.json")]

    def restore_fallback_path(self, install_path: str, member_path: str) -> str | None:
        # A world copied from single-player is a loose <name>.sav: it goes to the saves folder by
        # its file name only (design D6). Anything else in such a ZIP is skipped.
        name = PurePosixPath(member_path.replace("\\", "/")).name
        if not name.lower().endswith(".sav") or name.startswith("."):
            return None
        return f"{GAME_DIR}/Saved/SaveGames/{name}"

    # -- Config form ------------------------------------------------------------

    def get_config_schema(self) -> list[ConfigField]:
        return [
            ConfigField("OwnerId", "Owner ID", "text", required=True,
                        placeholder="Your Player ID",
                        help_text="Your Player ID: in the game, open Settings; it is at the bottom of "
                                  "the menu. The server does not open a world without it."),
            ConfigField("ServerName", "Server name", "text",
                        placeholder="My Dragonwilds server",
                        help_text="The name players see in the game's server list."),
            ConfigField("DefaultWorldName", "World name", "text",
                        placeholder="MyWorld",
                        help_text="The server loads the save with this name from "
                                  "RSDragonwilds/Saved/SaveGames, and creates it on the first start "
                                  "if it does not exist."),
            ConfigField("AdminPassword", "Admin password", "password",
                        help_text="Players who enter it in Pause menu > Settings > Server Management "
                                  "become admins. Leave empty to keep the current one."),
            ConfigField("WorldPassword", "World password", "password",
                        help_text="Players need it to join. Leave empty to keep the current one."),
            ConfigField("PlatformPolicy", "Platforms", "select", default="Crossplay",
                        options=[("Crossplay", "Crossplay (every platform)"), ("PC", "PC only"),
                                 ("PlayStation", "PlayStation only"), ("Xbox", "Xbox only"),
                                 ("Nintendo", "Nintendo only")],
                        help_text="Which players can join the server."),
            ConfigField("Port", "Game port", "number", default=DEFAULT_PORT,
                        help_text="UDP port players connect to. Applied at the next start."),
            ConfigField("BeaconPort", "World settings port", "number", default=DEFAULT_BEACON_PORT,
                        help_text="UDP port used to create and edit worlds from the game. Applied at "
                                  "the next start."),
        ]


DRIVER = DragonwildsDriver()
