---
type: how-to
title: "Add support for a new game"
description: "How to write a driver in drivers/: the GameDriver interface, ConfigField, the game's config, startup and restore hooks."
tags: [drivers, development, steamcmd]
audience: developer
related: [games.md, architecture.md, backups.md]
---

# Add support for a new game

A driver is a Python file in `drivers/` that implements the `GameDriver` interface.  
The system loads it automatically at startup — there is no manual registration.

## Minimal template

Create `drivers/mygame.py`:

```python
from drivers.base import GameDriver, ConfigField

class MyGameDriver(GameDriver):
    driver_name  = "mygame"    # internal identifier (no spaces)
    display_name = "My Game"  # shown in the UI
    description  = "Short description"
    steam_app_id = 123456              # App ID of the dedicated server on SteamDB
                                       # None if it isn't on Steam
    server_executable = "MyGameServer.exe"   # the server binary, relative to the install folder
    requires = ["steamcmd"]            # Steam games need SteamCMD
    prerequisites = ("vc_runtime",)    # what it needs from Windows (prerequisites.json)

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        # Returns the command that starts the server
        return [f"{install_path}/{self.server_executable}", "-port", "7777"]

    def get_backup_paths(self, install_path: str) -> list[str]:
        # Returns the paths to include in the backup (relative or absolute)
        return [f"{install_path}/Saves"]

    def get_config_schema(self) -> list[ConfigField]:
        # Fields shown in the server page's "Configuration" tab
        return [
            ConfigField(key="ServerName", label="Name", type="text", required=True),
            ConfigField(key="MaxPlayers", label="Max players", type="number", default=10),
            ConfigField(key="Password",   label="Password",   type="password"),
        ]

DRIVER = MyGameDriver()
```

Restart the panel — the driver shows up in the drop-down when you add a server.

## Texts in two languages

Write every text of the driver in English: the name, the description and each field's label, help,
placeholder and option names. The panel shows them translated through `locales/es.toml`, under
keys built from the driver and field names (for example `driver.enshrouded.field.slotcount.label`);
a test lists any text still missing a translation. Errors the operator reads are catalog messages
too. Details: [translating.md](translating.md).

## ConfigField types

| `type` | HTML control |
|--------|-------------|
| `text` | `<input type="text">` |
| `password` | `<input type="password">` |
| `number` | `<input type="number">`: integer or decimal; any other value is refused and nothing is saved |
| `checkbox` | `<input type="checkbox">` |
| `select` | `<select>` — requires `options=[("value", "Label"), ...]`; a value not in the list is refused |
| `ports` | `<input type="text">` — a list such as `UDP 7777, TCP 27015` (UDP or TCP, 1-65535), stored normalised; anything else is refused. Read it with `drivers.base.parse_ports` in `get_connection` |
| `textarea` | `<textarea>` |

## Read and write the game's configuration file

If the game uses its own config file (JSON, INI, etc.), override these methods:

```python
import json
from pathlib import Path

def read_config_file(self, install_path: str) -> dict:
    path = Path(install_path) / "config" / "server.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}

def write_config_file(self, install_path: str, config: dict):
    path = Path(install_path) / "config" / "server.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
```

The values from the UI form are passed directly into the `config` dict.

If the game rewrites its config when it shuts down (Enshrouded does), say so in `help_text`:
changes made while the server is running are lost.

## Stopping the server

**Stop** asks the game to close the way Ctrl+Break in its console would, and ends it and every
process it started if it is still running `stop_grace_s` seconds after the stop began (60 by
default, a class attribute). Lower it for a game known to ignore the request, raise it for one that
needs longer to save. A game that does not save on Ctrl+Break but has a way of its own (an admin
connection) defines `request_close`; the panel asks that way first and sends Ctrl+Break only if the
request was not accepted. Bellwright is the example. The run log says "closed by itself" or "ended by force". `get_stop_input()` is not used: the
game's stdin is closed.

`get_log_path()` also gives the panel's console its **Game log** source: it is read from the end and
followed only while the operator presses **Live**, and it can be downloaded. It must point inside
the install folder; a path elsewhere is treated as absent.

## Optional hooks

| Hook | Default | Use it to |
|------|-------------|------------|
| `requires = ["steamcmd"]` | `[]` | Require SteamCMD before installing |
| `prerequisites = ("vc_runtime", ...)` | `()` | What the game needs from Windows: ids of `game_prerequisites` in `prerequisites.json`. The System page and the installer summary list the game as "needed by" when one is missing |
| `get_log_path(path)` | `None` | File that the panel console follows with *tail* |
| `pre_start(path)` / `pre_update(path)` | nothing | Clear locks, copy DLLs (never the firewall: the panel opens the ports `get_connection` declares) |
| `restore_fallback_path(path, member)` | `None` | Relocate files from a ZIP that don't fit in `get_backup_paths()` |
| `pre_restore(path, destinations)` / `post_restore(path)` | `None` | Move the current save aside (only if `destinations` touch it) / fix IPs or paths from another machine; they return a catalog message (`message("game.…", ...)`) for the UI |
| `panel_kept_fields = ("AdminPassword",)` | `()` | Password fields the game deletes from its own file after reading them (RuneScape: Dragonwilds). Saving the form with such a field empty keeps the panel's saved copy; the driver writes it back before each start (in `get_start_command`, the hook that receives the saved configuration). Every other field follows the game's file |
| `get_start_environment(path, config)` | `{}` | Environment variables for the game's process only. Use them for secrets (passwords, admin keys): never put a secret on the command line, which the run log shows and many games print in their own log. The run log shows only the names |
| `request_close(path, run_env)` | `None` | Ask the game to save and close its own way, with the environment it was started with. `True`: delivered (also "sent, no answer"); `False`: not delivered, the panel sends Ctrl+Break. Finish within 10 s |
| `get_connection(path, config)` | unknown | Say how players connect (see below). Its ports are also the ones the panel opens in Windows Firewall for `server_executable` |

Mixins and extras:

- `UE5DriverMixin` — deletes the RocksDB `LOCK` files left behind by a hard kill (Unreal Engine 5).
  Implement `_rocksdb_root()` and `_process_name_fragment()`.
- **Mods** — if the driver defines `list_mods`, `get_workshop_download_command`,
  `install_downloaded_mod` and `remove_mod`, the panel shows the *Mods* tab (see Conan).

How the restore uses these hooks: [backups.md](backups.md).

## How players connect: `get_connection`

The server page's *How to connect* block and the step guide come from `get_connection`. Return the
ports players use, with the one they type marked `"game"` (otherwise the first port is used). Read
the numbers from the game's own file when the panel edits it, with the game's defaults as a
fallback:

```python
from drivers.base import Connection, GameDriver, Port, valid_port

def get_connection(self, install_path, config):
    current = {**config, **self.read_config_file(install_path)}
    return Connection(ports=(Port("UDP", valid_port(current.get("Port"), 7777), "game"),
                             Port("UDP", valid_port(current.get("QueryPort"), 27015), "query")),
                      known=True)
```

A game that joins with an invite code instead of ports returns
`Connection(invite_code=code or None, known=True)`. If the code does not exist yet, the page says it
appears after the first start. If the panel cannot know, keep the default `Connection()`: the page
then says to check the game's documentation, and never guesses. `get_ports()` is derived from this
hook.

Drivers never write HTML. The panel draws every field of `get_config_schema()`, the connection block
and the guide with its shared components (`templates/components/ui.html`), so a new game looks like
the others with no template work.

## Steam games — automatic installation

If the driver has `steam_app_id` and `server_executable`, the panel installs, updates and repairs it with SteamCMD by itself (the **Install / Update** button and `manage.py install-game`): it builds the anonymous `app_update` command, validates files only on the first install or a repair, and counts the install as done only when SteamCMD reports success, the app manifest says it is fully installed and `server_executable` exists. Drivers do not provide an install command; games that need a Steam account or a beta branch are not supported yet.

## Existing drivers for reference

- `drivers/enshrouded.py` — JSON config that keeps unknown keys, restore hooks
- `drivers/windrose.py` — Unreal Engine 5 (`UE5DriverMixin`), log to file, world selector
- `drivers/conan_exiles_enhanced.py` — three `.ini` files, Steam Workshop mods
- `drivers/dragonwilds.py` — Unreal `.ini` edited line by line (keeps the game's own lines), a
  required field checked before the start, a password the game deletes kept with `panel_kept_fields`,
  ports passed on the command line, loose `.sav` files on restore
- `drivers/bellwright.py` — everything on the command line, secrets in the environment
  (`get_start_environment`), a clean stop through the game's admin connection (`request_close`)
- `drivers/generic.py` — any executable, minimal configuration

Per-game details for operators: [games.md](games.md). Template and rules for AI
assistants: `.claude/skills/game-hub-driver/`.
