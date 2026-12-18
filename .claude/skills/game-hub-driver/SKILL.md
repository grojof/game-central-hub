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
   3041230, server 4129620). Set `requires = ["steamcmd"]` for Steam games, and
   `prerequisites` to the ids of `game_prerequisites` in `prerequisites.json` the game was seen to
   need (Unreal Engine games: `vc_runtime`, `directx`, `app_compat`, `media_foundation`, `dsound`);
   `tests/unit/test_driver_prerequisites.py` checks they exist.
3b. **Declare `server_executable`** for every Steam game: the server binary relative to the install
   folder, with forward slashes (e.g. `"R5/Binaries/Win64/WindroseServer-Win64-Shipping.exe"`). An
   install only counts as complete when this file exists, and it must be the file
   `get_start_command` launches when it is present (`tests/unit/test_driver_contract.py` checks it).
4. **Drivers never build the SteamCMD command**: the panel does it from `steam_app_id` (anonymous
   `app_update`, `validate` only on a first install or a repair) and verifies the result on disk.
5. **`get_start_command` returns a list of strings**, never one string with spaces, and raises
   `core.messages.MissingPathError` (a catalog message) when the executable is missing. Prefer the real
   server binary over wrapper launchers that spawn a child and exit (they break process tracking).
6. **`get_backup_paths` returns absolute paths** inside the install folder.
7. **Never overwrite a config file you could not parse**: raise
   `MessageError(message("game.config.unreadable", ...))` (the panel shows it as a 422; a plain
   `ValueError` would be an unexpected 500);
   use defaults only when the file does not exist. Read, merge, write: keep keys you don't manage.
8. **Password fields** arrive empty when the user did not type one; the router already substitutes
   the current value (from disk when `read_config_file` returns data, otherwise from the database).
   A password the game deletes from its own file after reading it (Dragonwilds' `AdminPassword`)
   goes in `panel_kept_fields`: the router then keeps the saved copy, and the driver writes it back
   in `get_start_command` (the only hook that receives the saved configuration).
9. **Stop asks the game to close with Ctrl+Break** and ends it by force `stop_grace_s` seconds
   after the stop began (60 by default, a class attribute). Lower it for a game known to ignore
   the request, and raise it for one that needs longer to save; the run log says "closed by
   itself" or "ended by force". A game that does not save on Ctrl+Break but has its own way (an
   admin connection) defines `request_close(install_path, run_env)`: the panel asks that way first
   and sends Ctrl+Break only if it returns False. Test it against the real server: Bellwright looks
   like it closes on Ctrl+Break but exits without saving. The nightly maintenance stops the game
   the same way before its backup. (`get_stop_input` is not used: the game's stdin is closed.)
9b. **Never put a secret on the command line** (the run log shows it, and Unreal games print it in
   their own log): return it from `get_start_environment(install_path, config)`. The run log shows
   only the variable names, and the run keeps them for `request_close`.
10. Write tests for the driver's config read/write and restore hooks with synthetic files in a
    temporary folder (never real user saves).
11. **Never change the firewall**: declare the ports players use in `get_connection`. The panel
    opens them in Windows Firewall for `server_executable` before every start, replaces the rule
    when they change and removes it with the server (`core/firewall.py`, spec `game-firewall`).

## Contract (`drivers/base.py`)

Required: `get_start_command(install_path, config)`, `get_backup_paths(install_path)`,
`get_config_schema()`.

Optional hooks:

| Hook | Default | Use it for |
|------|---------|------------|
| `read_config_file(path)` / `write_config_file(path, config)` | `{}` / no-op | Map the game's config file to the form fields |
| `get_log_path(path)` | `None` | File the console tails |
| `get_start_environment(path, config)` | `{}` | Environment variables for the game's process only: passwords and admin secrets (rule 9b) |
| `request_close(path, run_env)` | `None` | The game's own close request, with the run's environment: `True` delivered (also "sent, no answer"), `False` not delivered (Ctrl+Break follows). Within 10 s (rule 9) |
| `get_connection(path, config)` | `Connection()` (unknown) | How players connect: `Connection(ports=(Port("UDP", n, "game"), ...), known=True)` with numbers read from the game's file (`valid_port(value, default)`), or `Connection(invite_code=code or None, known=True)`. Feeds the *How to connect* block, the step guide, `get_ports()` and the firewall rules the panel keeps. Never guess: an unknown game keeps the default |
| `pre_start(path)` / `pre_update(path)` | no-op / `pre_start` | Lock cleanup, `steam_appid.txt`, Steamworks DLLs (never the firewall: see rule 11) |
| `restore_fallback_path(path, member)` | `None` | Place ZIP entries that don't match `get_backup_paths()` (e.g. loose save files) |
| `pre_restore(path, destinations)` | `None` | Move the current save aside, only if `destinations` touch it; return `message(key, ...)` |
| `post_restore(path)` | `None` | Fix values from another machine (bind IP, absolute paths); return `message(key, ...)` |

Mixins and extras: `UE5DriverMixin` removes RocksDB `LOCK` files left by a hard kill (implement
`_rocksdb_root()` and `_process_name_fragment()`). A driver that defines `list_mods`,
`get_workshop_download_command`, `install_downloaded_mod` and `remove_mod` gets the Mods tab.
`list_worlds` enables the world selector.

## `ConfigField` types

| `type` | HTML control | Notes |
|--------|--------------|-------|
| `text` | text input | |
| `password` | password input | never echoed back; empty keeps the current value |
| `number` | number input | integer or decimal (point or comma); anything else is refused with 422 |
| `checkbox` | checkbox | boolean |
| `select` | select | needs `options=[("value", "Label"), ...]` |
| `textarea` | textarea | multi-line text |
| `ports` | text input | `UDP 7777, TCP 27015`; validated (UDP or TCP, 1-65535) and stored normalised. Parse it with `drivers.base.parse_ports` in `get_connection` (the generic driver does) |

## Texts and errors

- Write the driver's texts (`display_name`, `description`, field `label`, `help_text`,
  `placeholder`, option labels) **in English, ASCII**: they are the source. Their translations go in
  `locales/es.toml` (and every other language file) under derived keys:
  `driver.<driver_name>.name`, `.description`, `driver.<driver_name>.field.<key>.label|help|placeholder`
  and `driver.<driver_name>.field.<key>.option.<value>` (keys lower-cased, other characters `_`).
  `tests/unit/test_driver_texts.py` fails until every one is translated.
- Errors and notes the operator reads are catalog messages: raise
  `core.messages.MessageError(message("game.…", ...))` (or `MissingPathError` for a missing file or
  folder) with the English text added to `locales/en.toml` under `game.*` and translated. A
  `MessageError` from `get_start_command` becomes the crash reason; elsewhere it is shown as a 422
  refusal.

## Reference drivers

- `drivers/enshrouded.py`: JSON config that keeps unknown keys, all restore hooks,
  `get_connection` (query port).
- `drivers/windrose.py`: Unreal Engine 5 (`UE5DriverMixin`), log file, Steamworks DLL copy, worlds.
- `drivers/conan_exiles_enhanced.py`: three INI files, Steam Workshop mods, `get_connection` with
  game and query ports.
- `drivers/windrose.py` `get_connection`: invite code instead of ports.
- `drivers/dragonwilds.py`: Unreal INI edited line by line, a required Owner ID refused at start
  (`MessageError` from `get_start_command`), `panel_kept_fields`, ports on the command line read by
  `get_connection` from `config`, loose `.sav` files on restore.
- `drivers/bellwright.py`: everything on the command line, secrets in `get_start_environment`, a clean
  stop through the game's admin connection in `request_close`, tested against a replayed real exchange.
- `drivers/generic.py`: any executable; its ports come from a `ports` field.
- Template: [assets/driver_template.py](assets/driver_template.py). User docs: `docs/adding-drivers.md`.

## Check it loads

```powershell
.\.venv\Scripts\python.exe run.py --reload
# Startup log: "Loaded driver: <name> (<display name>)"
```
