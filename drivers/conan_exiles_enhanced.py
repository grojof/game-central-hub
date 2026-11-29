"""
Conan Exiles Enhanced dedicated server driver.

SteamCMD App ID : 443030  (same depot, renamed to "Conan Exiles Enhanced Dedicated Server")
Game App ID     : 440900
Platform        : Windows only (Enhanced is Steam-only at launch)
Engine          : Unreal Engine 5 (UE5.6.1)
RCON            : None natively

Config files:
  ConanSandbox/Saved/Config/WindowsServer/Engine.ini
  ConanSandbox/Saved/Config/WindowsServer/ServerSettings.ini
  ConanSandbox/Saved/Config/WindowsServer/Game.ini

Mods:
  Workshop App ID : 440900  (mod content lives under the GAME app, not the server app)
  modlist.txt path: ConanSandbox/Mods/modlist.txt
  Format          : one `*<filename>.pak` line per mod (asterisk REQUIRED).
                    Bare Workshop IDs do NOT work — the server reads the line as a
                    relative pak path and fails with "Unable to create pak handle".
  Flow            : SteamCMD downloads the workshop item to
                    <steamcmd>/steamapps/workshop/content/440900/<id>/, then we copy
                    the .pak (+ UE5 companions .ucas/.utoc) into ConanSandbox/Mods/
                    and reference it as `*<filename>.pak` in modlist.txt.

Backup target:
  <install>/ConanSandbox/Saved/
"""

import configparser
import json
import logging
import re
import shutil
from pathlib import Path

from drivers.base import GameDriver, ConfigField, UE5DriverMixin, Connection, Port, valid_port
from core.messages import MessageError, MissingPathError, message

logger = logging.getLogger(__name__)


class ConanExilesEnhancedDriver(UE5DriverMixin, GameDriver):
    driver_name = "conan_exiles_enhanced"
    display_name = "Conan Exiles Enhanced"
    prerequisites = ("vc_runtime",)
    description = "Conan Exiles - Unreal Engine 5 remaster (May 2026). Steam only. No native RCON."
    steam_app_id = 443030       # dedicated server depot
    server_executable = "ConanSandbox/Binaries/Win64/ConanSandboxServer-Win64-Shipping.exe"
    workshop_app_id = 440900    # game app — Steam Workshop mods live here
    requires = ["steamcmd"]

    # UE5 IoStore mods ship a .pak plus these companion files; all must be copied.
    MOD_FILE_SUFFIXES = (".pak", ".ucas", ".utoc")

    # ------------------------------------------------------------------ #
    # Process management                                                   #
    # ------------------------------------------------------------------ #

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        root = Path(install_path)
        exe = root / "ConanSandbox" / "Binaries" / "Win64" / "ConanSandboxServer-Win64-Shipping.exe"
        launcher = root / "ConanSandboxServer.exe"

        port = config.get("Port", 7777)
        query_port = config.get("QueryPort", 27015)
        max_players = config.get("MaxPlayers", 40)
        admin_password = config.get("AdminPassword", "")

        args = [
            "-log",
            f"-Port={port}",
            f"-QueryPort={query_port}",
            f"-MaxPlayers={max_players}",
        ]
        if admin_password:
            args.append(f"-adminpassword={admin_password}")

        if exe.exists():
            logger.info("Starting via shipping binary: %s", exe)
            return [str(exe)] + args

        if launcher.exists():
            logger.info("Starting via launcher: %s", launcher)
            return [str(launcher)] + args

        raise MissingPathError(message("game.not_installed", path=str(root)))

    def get_connection(self, install_path: str, config: dict) -> Connection:
        values = {**config, **self.read_config_file(install_path)}   # the game's Engine.ini wins
        return Connection(ports=(Port("UDP", valid_port(values.get("Port"), 7777), "game"),
                                 Port("UDP", valid_port(values.get("QueryPort"), 27015), "query")),
                          known=True)

    def _process_name_fragment(self) -> str:
        return "conansandbox"

    def _rocksdb_root(self, install_path: str) -> Path | None:
        # CE uses SQLite (game.db), not RocksDB — no LOCK file cleanup needed.
        return None

    def pre_start(self, install_path: str) -> None:
        # UE5DriverMixin.pre_start calls _clean_rocksdb_locks, which is a no-op
        # because _rocksdb_root returns None — safe to call.
        super().pre_start(install_path)

    # ------------------------------------------------------------------ #
    # Backup                                                               #
    # ------------------------------------------------------------------ #

    def get_backup_paths(self, install_path: str) -> list[str]:
        saved = Path(install_path) / "ConanSandbox" / "Saved"
        return [
            str(saved / "game.db"),
            str(saved / "Config" / "WindowsServer"),
            str(saved / "Mods"),
        ]

    # ------------------------------------------------------------------ #
    # Config schema & I/O                                                  #
    # ------------------------------------------------------------------ #
    #
    # Conan Exiles uses THREE ini files under ConanSandbox/Saved/Config/WindowsServer/:
    #
    # Engine.ini
    #   [URL]                       → Port, QueryPort
    #   [OnlineSubsystemSteam]      → ServerName, MaxPlayers, ServerPassword
    #
    # ServerSettings.ini
    #   [ServerSettings]            → AdminPassword, PVPEnabled, MaxNudity,
    #                                  ServerRegion, CommunityID, serverMessageOfTheDay,
    #                                  IsBattlEyeEnabled, LogoutCharactersRemainInTheWorld
    #
    # Game.ini
    #   [/Script/ConanSandbox.ConanServerSettings]
    #                               → PlayerXPRateMultiplier, HarvestAmountMultiplier,
    #                                  ItemSpoilRateScale, etc.

    def get_config_schema(self) -> list[ConfigField]:
        return [
            # --- Engine.ini / [URL] + [OnlineSubsystemSteam] ---
            ConfigField("ServerName", "Server Name", "text", required=True,
                        placeholder="My Conan Exiles Server",
                        help_text="Shown in Steam's server list."),
            ConfigField("MaxPlayers", "Max Players", "number", default=40),
            ConfigField("ServerPassword", "Server Password", "password",
                        placeholder="Empty = public server"),
            ConfigField("Port", "Game Port", "number", default=7777,
                        help_text="UDP game port. Open this port in the firewall."),
            ConfigField("QueryPort", "Steam Query Port", "number", default=27015,
                        help_text="Steam query port (ServerQueryPort in Engine.ini)."),
            # --- ServerSettings.ini / [ServerSettings] ---
            ConfigField("AdminPassword", "Admin Password", "password",
                        placeholder="Password for /admin in the game"),
            ConfigField("PVPEnabled", "PvP Enabled", "checkbox", default=False),
            ConfigField("MaxNudity", "Max Nudity", "select", default="2",
                        options=[("0", "None"), ("1", "Partial"), ("2", "Full")]),
            ConfigField("ServerRegion", "Server Region", "select", default="0",
                        options=[("0", "EU"), ("1", "NA"), ("2", "Asia"),
                                 ("3", "Oceania"), ("4", "South America"), ("5", "Japan")]),
            ConfigField("CommunityID", "Community Type", "select", default="0",
                        options=[("0", "None"), ("1", "Purist"), ("2", "Relaxed"),
                                 ("3", "Hard Core"), ("4", "Role Playing"), ("5", "Experimental")]),
            ConfigField("serverMessageOfTheDay", "Message of the Day", "text",
                        placeholder="Welcome to the server!"),
            ConfigField("IsBattlEyeEnabled", "BattlEye Anti-Cheat", "checkbox", default=True),
            ConfigField("LogoutCharactersRemainInTheWorld",
                        "Characters stay in the world after logging out", "checkbox", default=False),
            # --- Game.ini / [/Script/ConanSandbox.ConanServerSettings] ---
            ConfigField("PlayerXPRateMultiplier", "XP Rate", "number", default=1,
                        help_text="XP multiplier (Game.ini). 1 = normal."),
            ConfigField("HarvestAmountMultiplier", "Harvest Rate", "number", default=1,
                        help_text="Harvest multiplier (Game.ini). 1 = normal."),
            ConfigField("ItemSpoilRateScale", "Item Spoil Rate", "number", default=1,
                        help_text="How fast items spoil (Game.ini). 1 = normal."),
            ConfigField("DayCycleSpeedScale", "Day Cycle Speed", "number", default=1,
                        help_text="Day/night cycle speed (Game.ini). 1 = normal."),
        ]

    def _config_dir(self, install_path: str) -> Path:
        return Path(install_path) / "ConanSandbox" / "Saved" / "Config" / "WindowsServer"

    def _read_ini(self, path: Path) -> configparser.ConfigParser:
        cp = configparser.ConfigParser(strict=False)
        if path.exists():
            try:
                cp.read(str(path), encoding="utf-8")
            except Exception:
                pass
        return cp

    def _write_ini(self, path: Path, cp: configparser.ConfigParser) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            cp.write(f)

    def read_config_file(self, install_path: str) -> dict:
        cfg_dir = self._config_dir(install_path)
        result: dict = {}

        # Engine.ini
        engine = self._read_ini(cfg_dir / "Engine.ini")
        for key, section in [
            ("Port", "URL"),
            ("QueryPort", "URL"),
        ]:
            if engine.has_option(section, key):
                result[key] = engine.get(section, key)
        for key in ("ServerName", "MaxPlayers", "ServerPassword"):
            if engine.has_option("OnlineSubsystemSteam", key):
                result[key] = engine.get("OnlineSubsystemSteam", key)

        # ServerSettings.ini
        ss = self._read_ini(cfg_dir / "ServerSettings.ini")
        for key in ("AdminPassword", "PVPEnabled", "MaxNudity", "ServerRegion",
                    "CommunityID", "serverMessageOfTheDay",
                    "IsBattlEyeEnabled", "LogoutCharactersRemainInTheWorld"):
            if ss.has_option("ServerSettings", key):
                result[key] = ss.get("ServerSettings", key)

        # Game.ini
        game = self._read_ini(cfg_dir / "Game.ini")
        game_section = "/Script/ConanSandbox.ConanServerSettings"
        for key in ("PlayerXPRateMultiplier", "HarvestAmountMultiplier",
                    "ItemSpoilRateScale", "DayCycleSpeedScale"):
            if game.has_option(game_section, key):
                result[key] = game.get(game_section, key)

        return result

    def write_config_file(self, install_path: str, config: dict):
        cfg_dir = self._config_dir(install_path)

        def _set(cp: configparser.ConfigParser, section: str, key: str, value) -> None:
            if not cp.has_section(section):
                cp.add_section(section)
            if isinstance(value, bool):
                value = "True" if value else "False"
            cp.set(section, key, str(value))

        def _val(key):
            v = config.get(key)
            return v if v not in (None, "") else None

        # ── Engine.ini ──
        engine_path = cfg_dir / "Engine.ini"
        engine = self._read_ini(engine_path)
        if (v := _val("Port")) is not None:
            _set(engine, "URL", "Port", v)
        if (v := _val("QueryPort")) is not None:
            _set(engine, "URL", "QueryPort", v)
        for key in ("ServerName", "MaxPlayers", "ServerPassword"):
            if (v := _val(key)) is not None:
                _set(engine, "OnlineSubsystemSteam", key, v)
        self._write_ini(engine_path, engine)

        # ── ServerSettings.ini ──
        ss_path = cfg_dir / "ServerSettings.ini"
        ss = self._read_ini(ss_path)
        for key in ("AdminPassword", "PVPEnabled", "MaxNudity", "ServerRegion",
                    "CommunityID", "serverMessageOfTheDay",
                    "IsBattlEyeEnabled", "LogoutCharactersRemainInTheWorld"):
            if (v := _val(key)) is not None:
                _set(ss, "ServerSettings", key, v)
        self._write_ini(ss_path, ss)

        # ── Game.ini ──
        game_path = cfg_dir / "Game.ini"
        game = self._read_ini(game_path)
        game_section = "/Script/ConanSandbox.ConanServerSettings"
        for key in ("PlayerXPRateMultiplier", "HarvestAmountMultiplier",
                    "ItemSpoilRateScale", "DayCycleSpeedScale"):
            if (v := _val(key)) is not None:
                _set(game, game_section, key, v)
        self._write_ini(game_path, game)

    # ------------------------------------------------------------------ #
    # Logs                                                                 #
    # ------------------------------------------------------------------ #

    def get_log_path(self, install_path: str) -> str | None:
        return str(Path(install_path) / "ConanSandbox" / "Saved" / "Logs" / "ConanSandbox.log")

    # ------------------------------------------------------------------ #
    # Mod management                                                       #
    # ------------------------------------------------------------------ #
    #
    # Adding a mod is a TWO-step process:
    #   1. SteamCMD downloads the workshop item (see get_workshop_download_command).
    #   2. install_downloaded_mod() copies the .pak (+ companions) into Mods/ and
    #      writes a `*<name>.pak` line into modlist.txt.
    # The router orchestrates step 1 (it owns the SteamCMD path) then calls step 2.

    def _mods_dir(self, install_path: str) -> Path:
        return Path(install_path) / "ConanSandbox" / "Mods"

    def _modlist_path(self, install_path: str) -> Path:
        return self._mods_dir(install_path) / "modlist.txt"

    def _manifest_path(self, install_path: str) -> Path:
        # Maps workshop id -> copied filenames, so we can list/update/remove by id.
        return self._mods_dir(install_path) / ".modmanifest.json"

    # --- SteamCMD download (step 1, driven by the router) ---

    def get_workshop_download_command(self, steamcmd_path: str, mod_id: str) -> list[str]:
        """SteamCMD command to download a single Workshop item under app 440900."""
        return [
            steamcmd_path,
            "+@ShutdownOnFailedCommand", "1",
            "+@NoPromptForPassword", "1",
            "+login", "anonymous",
            "+workshop_download_item", str(self.workshop_app_id), str(mod_id),
            "+quit",
        ]

    def workshop_content_dir(self, steamcmd_path: str, mod_id: str) -> Path:
        """Where SteamCMD drops the downloaded item: <steamcmd>/steamapps/workshop/content/440900/<id>/."""
        steamcmd_root = Path(steamcmd_path).parent
        return steamcmd_root / "steamapps" / "workshop" / "content" / str(self.workshop_app_id) / str(mod_id)

    # --- Manifest helpers ---

    def _read_manifest(self, install_path: str) -> dict:
        path = self._manifest_path(install_path)
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write_manifest(self, install_path: str, manifest: dict) -> None:
        path = self._manifest_path(install_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # --- modlist.txt helpers ---

    def _read_modlist_entries(self, install_path: str) -> list[str]:
        path = self._modlist_path(install_path)
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
        return [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]

    def _write_modlist_entries(self, install_path: str, entries: list[str]) -> None:
        path = self._modlist_path(install_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        content = "\n".join(entries)
        path.write_text(content + ("\n" if entries else ""), encoding="utf-8")

    def _ensure_server_modlist_setting(self, install_path: str) -> None:
        """Make sure ServerSettings.ini points at modlist.txt so the server loads it."""
        ss_path = self._config_dir(install_path) / "ServerSettings.ini"
        cp = self._read_ini(ss_path)
        if not cp.has_section("ServerSettings"):
            cp.add_section("ServerSettings")
        if cp.get("ServerSettings", "ServerModList", fallback="") != "modlist.txt":
            cp.set("ServerSettings", "ServerModList", "modlist.txt")
            self._write_ini(ss_path, cp)

    # --- Step 2: install the already-downloaded files ---

    def install_downloaded_mod(self, install_path: str, steamcmd_path: str, mod_id: str) -> dict:
        """
        After SteamCMD has downloaded the workshop item, copy its pak files into
        ConanSandbox/Mods/ and register them in modlist.txt.
        Returns {"id", "name", "files"}. Raises if no .pak was found.
        """
        mod_id = mod_id.strip()
        if not re.fullmatch(r"\d+", mod_id):
            raise MessageError(message("game.mods.bad_id", id=mod_id))

        src_dir = self.workshop_content_dir(steamcmd_path, mod_id)
        if not src_dir.exists():
            raise MissingPathError(message("game.mods.not_downloaded", path=str(src_dir)))

        # Collect .pak files and their UE5 companions (.ucas/.utoc) recursively.
        paks = sorted(src_dir.rglob("*.pak"))
        if not paks:
            raise MissingPathError(message("game.mods.no_pak", id=mod_id, path=str(src_dir)))

        mods_dir = self._mods_dir(install_path)
        mods_dir.mkdir(parents=True, exist_ok=True)

        copied: list[str] = []
        primary_pak_name: str | None = None
        for pak in paks:
            for suffix in self.MOD_FILE_SUFFIXES:
                companion = pak.with_suffix(suffix)
                if companion.exists():
                    dest = mods_dir / companion.name
                    shutil.copy2(companion, dest)
                    copied.append(companion.name)
            if primary_pak_name is None:
                primary_pak_name = pak.name

        # Update modlist.txt: ensure a `*<name>.pak` entry per pak, de-duplicated.
        entries = self._read_modlist_entries(install_path)
        for pak in paks:
            entry = f"*{pak.name}"
            if entry not in entries:
                entries.append(entry)
        self._write_modlist_entries(install_path, entries)

        # Update manifest so we can list/remove by workshop id later.
        manifest = self._read_manifest(install_path)
        manifest[mod_id] = {
            "name": primary_pak_name,
            "paks": [p.name for p in paks],
            "files": copied,
        }
        self._write_manifest(install_path, manifest)

        self._ensure_server_modlist_setting(install_path)

        logger.info("Installed mod %s (%s): %d file(s) copied to Mods/", mod_id, primary_pak_name, len(copied))
        return {"id": mod_id, "name": primary_pak_name, "files": copied}

    # --- Listing & removal (used by the UI) ---

    def list_mods(self, install_path: str) -> list[dict]:
        """
        Return installed mods as dicts: {"id", "name", "entry"}.
        Backed by the manifest; falls back to raw modlist entries for any pak
        that has no manifest record (e.g. manually-placed paks).
        """
        manifest = self._read_manifest(install_path)
        entries = self._read_modlist_entries(install_path)

        result: list[dict] = []
        accounted_paks: set[str] = set()

        for mod_id, info in manifest.items():
            paks = info.get("paks", [])
            accounted_paks.update(paks)
            result.append({
                "id": mod_id,
                "name": info.get("name") or (paks[0] if paks else mod_id),
                "entry": ", ".join(f"*{p}" for p in paks) if paks else "",
            })

        # Any modlist line not covered by the manifest = manually-added pak.
        for entry in entries:
            pak_name = entry.lstrip("*").strip()
            if pak_name and pak_name not in accounted_paks:
                result.append({"id": None, "name": pak_name, "entry": entry})

        return result

    def remove_mod(self, install_path: str, mod_id: str) -> None:
        """
        Remove a mod. `mod_id` may be a numeric workshop id (preferred) or a raw
        pak filename / `*name.pak` entry for manually-added mods.
        Deletes the copied files and the modlist.txt line(s).
        """
        mod_id = mod_id.strip()
        manifest = self._read_manifest(install_path)
        mods_dir = self._mods_dir(install_path)

        paks_to_remove: set[str] = set()
        files_to_delete: set[str] = set()

        if mod_id in manifest:
            info = manifest.pop(mod_id)
            paks_to_remove.update(info.get("paks", []))
            files_to_delete.update(info.get("files", []))
            self._write_manifest(install_path, manifest)
        else:
            # Treat as a raw pak filename / entry.
            pak_name = mod_id.lstrip("*").strip()
            paks_to_remove.add(pak_name)
            base = pak_name[:-4] if pak_name.lower().endswith(".pak") else pak_name
            for suffix in self.MOD_FILE_SUFFIXES:
                files_to_delete.add(base + suffix)

        # Drop matching modlist entries.
        entries = self._read_modlist_entries(install_path)
        entries = [e for e in entries if e.lstrip("*").strip() not in paks_to_remove]
        self._write_modlist_entries(install_path, entries)

        # Delete the copied files from Mods/.
        for fname in files_to_delete:
            try:
                (mods_dir / fname).unlink(missing_ok=True)
            except Exception as e:
                logger.warning("Could not delete mod file %s: %s", fname, e)

        logger.info("Removed mod '%s' (%d pak(s)).", mod_id, len(paks_to_remove))


DRIVER = ConanExilesEnhancedDriver()
