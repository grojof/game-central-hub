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

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        # Returns the command that starts the server
        return [f"{install_path}/MyGameServer.exe", "-port", "7777"]

    def get_backup_paths(self, install_path: str) -> list[str]:
        # Returns the paths to include in the backup (relative or absolute)
        return [f"{install_path}/Saves"]

    def get_config_schema(self) -> list[ConfigField]:
        # Fields shown in the UI's "Configuración" (settings) tab
        return [
            ConfigField(key="ServerName", label="Name", type="text", required=True),
            ConfigField(key="MaxPlayers", label="Max players", type="number", default=10),
            ConfigField(key="Password",   label="Password",   type="password"),
        ]

DRIVER = MyGameDriver()
```

Restart the panel — the driver shows up in the drop-down when you add a server.

## ConfigField types

| `type` | HTML control |
|--------|-------------|
| `text` | `<input type="text">` |
| `password` | `<input type="password">` |
| `number` | `<input type="number">` |
| `checkbox` | `<input type="checkbox">` |
| `select` | `<select>` — requires `options=[("valor","Label"), ...]` |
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

**Stop** terminates the process tree (`TerminateProcess`) and kills it after 10 s if it is still alive.
`get_stop_input()` exists in `GameDriver` for a future clean shutdown via stdin, but
`process_manager.stop()` doesn't use it yet: don't rely on it to save the game.

## Optional hooks

| Hook | Default | Use it to |
|------|-------------|------------|
| `requires = ["steamcmd"]` | `[]` | Require SteamCMD before installing |
| `get_update_command(steamcmd, path)` | = install | Different update logic |
| `uses_stdout()` | `True` | Return `False` if the game only writes to a file (stdout → DEVNULL) |
| `get_log_path(path)` | `None` | File that the panel console follows with *tail* |
| `pre_start(path)` / `pre_update(path)` | nothing | Clear locks, copy DLLs, open the firewall |
| `restore_fallback_path(path, member)` | `None` | Relocate files from a ZIP that don't fit in `get_backup_paths()` |
| `pre_restore(path, destinations)` / `post_restore(path)` | `None` | Move the current save aside (only if `destinations` touch it) / fix IPs or paths from another machine; they return a message for the UI |

Mixins and extras:

- `UE5DriverMixin` — deletes the RocksDB `LOCK` files left behind by a hard kill (Unreal Engine 5).
  Implement `_rocksdb_root()` and `_process_name_fragment()`.
- **Mods** — if the driver defines `list_mods`, `get_workshop_download_command`,
  `install_downloaded_mod` and `remove_mod`, the panel shows the *Mods* tab (see Conan).

How the restore uses these hooks: [backups.md](backups.md).

## Steam games — automatic installation

If the driver has `steam_app_id`, installation via SteamCMD works automatically with the panel's "Install / Update" button. You don't need to override `get_install_command` except in special cases (login with an account, beta branches, etc.):

```python
def get_install_command(self, steamcmd_path: str, install_path: str) -> list[str] | None:
    # Example with a beta branch
    return [
        steamcmd_path,
        "+force_install_dir", install_path,
        "+login", "anonymous",
        "+app_update", str(self.steam_app_id), "-beta", "public", "validate",
        "+quit",
    ]
```

## Existing drivers for reference

- `drivers/enshrouded.py` — JSON config that keeps unknown keys, firewall in `pre_start`, restore hooks
- `drivers/windrose.py` — Unreal Engine 5 (`UE5DriverMixin`), log to file, world selector
- `drivers/conan_exiles_enhanced.py` — three `.ini` files, Steam Workshop mods
- `drivers/generic.py` — any executable, minimal configuration

Per-game details for operators: [games.md](games.md). Template and rules for AI
assistants: `.claude/skills/game-hub-driver/`.
