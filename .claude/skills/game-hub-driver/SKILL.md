---
name: game-hub-driver
description: >
  Create or change a game server driver for Game Central Hub (one Python file per game under
  drivers/): install with SteamCMD, launch command, editable config fields, config file I/O,
  logs, ports, backups and restore hooks. Use when adding support for a game, or changing how an
  existing game installs, starts, is configured or backed up. Not for panel infrastructure
  (use hub-core).
license: MIT
metadata:
  author: guillermo-rojo
  version: "2.0"
---

# Game server drivers

> The planned change `game-profiles-and-config-editor` replaces most hand-written drivers with
> declarative TOML profiles plus optional Python hooks. Until it lands, games are added as
> drivers following this skill. Check `openspec/changes/` first.

## Rules

1. **One file per driver**: `drivers/<name>.py`, lowercase, no spaces. `driver_name` equals the
   file name without `.py`.
2. **End the file with `DRIVER = YourDriver()`.** `core/driver_loader.py` imports every module in
   `drivers/` and registers the object named exactly `DRIVER`. No manual registration.
3. **Steam App ID is the dedicated server's**, not the game client's (e.g. Windrose client
   3041230, server 4129620). Set `requires = ["steamcmd"]` for Steam games.
3b. **Declare `server_executable`** for every Steam game: the server binary relative to the install
   folder, with forward slashes (e.g. `"R5/Binaries/Win64/WindroseServer-Win64-Shipping.exe"`). An
   install only counts as complete when this file exists, and it must be the file
   `get_start_command` launches when it is present (`tests/unit/test_driver_contract.py` checks it).
4. **Do not override `get_install_command`** unless you need a beta branch; the base class builds
   the anonymous `app_update ... validate` command.
5. **`get_start_command` returns a list of strings**, never one string with spaces, and raises
   `FileNotFoundError` with a clear message when the executable is missing. Prefer the real
   server binary over wrapper launchers that spawn a child and exit (they break process tracking).
6. **`get_backup_paths` returns absolute paths** inside the install folder.
7. **Never overwrite a config file you could not parse**: raise `ValueError` (the panel shows it);
   use defaults only when the file does not exist. Read, merge, write: keep keys you don't manage.
8. **Password fields** arrive empty when the user did not type one; the router already substitutes
   the current value (from disk when `read_config_file` returns data, otherwise from the database).
9. **Stop is a hard kill today** (`get_stop_input` exists but is not used yet). Do not rely on a
   graceful shutdown to save the world.
10. Write tests for the driver's config read/write and restore hooks with synthetic files in a
    temporary folder (never real user saves).

## Contract (`drivers/base.py`)

Required: `get_start_command(install_path, config)`, `get_backup_paths(install_path)`,
`get_config_schema()`.

Optional hooks:

| Hook | Default | Use it for |
|------|---------|------------|
| `get_update_command(steamcmd, path)` | same as install | Custom update logic |
| `read_config_file(path)` / `write_config_file(path, config)` | `{}` / no-op | Map the game's config file to the form fields |
| `uses_stdout()` | `True` | Return `False` when the game logs only to a file (stdout goes to DEVNULL) |
| `get_log_path(path)` | `None` | File the console tails |
| `get_ports(path)` | `[]` | Ports players need, e.g. `["UDP 15637"]` (shown by the deploy tool) |
| `pre_start(path)` / `pre_update(path)` | no-op / `pre_start` | Lock cleanup, `steam_appid.txt`, Steamworks DLLs, firewall rules |
| `restore_fallback_path(path, member)` | `None` | Place ZIP entries that don't match `get_backup_paths()` (e.g. loose save files) |
| `pre_restore(path, destinations)` | `None` | Move the current save aside, only if `destinations` touch it; return a message |
| `post_restore(path)` | `None` | Fix values from another machine (bind IP, absolute paths); return a message |

Mixins and extras: `UE5DriverMixin` removes RocksDB `LOCK` files left by a hard kill (implement
`_rocksdb_root()` and `_process_name_fragment()`). A driver that defines `list_mods`,
`get_workshop_download_command`, `install_downloaded_mod` and `remove_mod` gets the Mods tab.
`list_worlds` enables the world selector.

## `ConfigField` types

| `type` | HTML control | Notes |
|--------|--------------|-------|
| `text` | text input | |
| `password` | password input | never echoed back; empty keeps the current value |
| `number` | number input | converted to `int` by the router |
| `checkbox` | checkbox | boolean |
| `select` | select | needs `options=[("value", "Label"), ...]` |
| `textarea` | textarea | multi-line text |

## Reference drivers

- `drivers/enshrouded.py`: JSON config that keeps unknown keys, firewall rule in `pre_start`,
  all restore hooks, `get_ports`.
- `drivers/windrose.py`: Unreal Engine 5 (`UE5DriverMixin`), log file, Steamworks DLL copy, worlds.
- `drivers/conan_exiles_enhanced.py`: three INI files, Steam Workshop mods.
- `drivers/generic.py`: any executable.
- Template: [assets/driver_template.py](assets/driver_template.py). User docs: `docs/adding-drivers.md`.

## Check it loads

```powershell
python run.py --reload
# Startup log: "Loaded driver: <name> (<display name>)"
```
