# Design

## Context

See proposal.md for the motivation. These facts were observed on a real installation of build
27267061, downloaded with the scratch SteamCMD into a temporary folder outside the repository. It
was started with `core.game_process.launch` and stopped with `core.console_signal.send_break`, the
same code the panel uses.

- **Install.** SteamCMD `app_info_print 4019830`:
  - the app is a free Tool with Windows and Linux depots;
  - Steam launches `RSDragonwildsServer.exe`, a 230 KB launcher;
  - the launcher starts `RSDragonwilds\Binaries\Win64\RSDragonwildsServer-Win64-Shipping.exe RSDragonwilds -log`
    as a second process, seen through `psutil`, and keeps running beside it.

  The Windows depot is about 4.9 GB.
- **First start, no settings file.**
  - The server creates `RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini`. Its first
    line is the comment `;METADATA=(Diff=true, UseCommands=true)`, then the section
    `[/Script/Dominion.DedicatedServerSettings]` with `OwnerId=`, `ServerGuid`, a generated
    `ServerName` and `DefaultWorldName`, `WorldPassword=`, `PlatformPolicy=Crossplay` and
    `bAllowSendingCrashDumps=True`. Lines end in CRLF and there is no BOM.
  - With `OwnerId` empty it logs "The [OwnerId] for this server is empty. An OwnerId is required for
    normal Server operation", stays on its startup map and never opens a world.
- **Normal start, with an `OwnerId`.**
  - The server loads the save named like `DefaultWorldName` ("Loading configured world [X] from save
    slot [X]"), or creates it ("No save found for configured world [X]; creating it").
  - The save is `RSDragonwilds/Saved/SaveGames/<name>.sav`; the folder is spelled `SaveGames` on
    disk.
  - The server listens on UDP 7777 for the game and UDP 8888 for the "world settings beacon".
    `-Port=` and `-BeaconPort=` on the command line move them (17777 and 18888 were tested).
- **The settings file is rewritten at every start, once the world loads.**
  - `WorldPassword` is honoured ("PasswordProtected: true") and kept, and `ServerName` is honoured.
  - `AdminPassword` is removed every time. The binary does know the key (`AdminPassword`,
    `AdminList` and `LastUsedAdminPassword` are among its strings). The third-party Docker image
    writes it again before every start, for the same reason.
  - A `ServerName` with "ñ", written as UTF-8 or as UTF-16 with a BOM, is read correctly and written
    back as UTF-8 without a BOM.
- **Invalid `PlatformPolicy`.** The log says: "Valid values: Crossplay, PC, PlayStation, Xbox,
  Nintendo".
- **Stop.** On Ctrl+Break the server logs "Engine exit requested (reason: ConsoleCtrl RequestExit)"
  and is gone within 0.1 s. With no players the save was not rewritten on exit. The binary has
  autosave strings and saves each player's state when they log out.
- **The binary's imports:**
  - `MSVCP140` and `VCRUNTIME140`;
  - `DSOUND.dll`;
  - `OPENGL32.dll`, which is not on Server Core without App Compatibility;
  - Media Foundation (`MF`, `MFPlat`, `MFReadWrite`), delay-loaded.

  There is no `d3dx9_43` or `xinput1_3`.

## Goals / Non-Goals

**Goals:**
- A driver that starts the real server program, refuses a start that would idle without a world, and
  keeps the settings the game manages untouched.
- Keep the admin password across the game's rewrite, with the smallest change to the panel core.

**Non-Goals:**
- A general settings-file editor or TOML profile (that is `game-profiles-and-config-editor`).
- Giving `pre_start` the server's configuration, for every driver (the same planned change).

## Decisions

### D1. Start the shipping binary with `RSDragonwilds -log -Port=<p> -BeaconPort=<b>`

`server_executable` is the shipping binary, and the command repeats what Steam's launcher passes,
plus the two ports.
- **Alternative: the launcher.** Rejected: it spawns the real server as a second process, which
  breaks the panel's process tracking (the skill's rule 5, the same choice as Windrose).
- **`-NewConsole`**, which the official guide recommends, is left out. The panel already gives the
  game a console of its own with no window and reads its log file.

### D2. Ports live in the panel's configuration, not in the game's file

The game reads its ports only from the command line, so `Port` and `BeaconPort` are form fields
stored in the panel's saved configuration. `get_connection` reads them from `config` with
`valid_port(value, default)`. The purposes are "game" (joined to the addresses) and "beacon".

### D3. A small line-based editor for `DedicatedServer.ini`

Python's `configparser` is not used to write the file:
- it lowercases keys unless told otherwise;
- it drops comments, including the game's `;METADATA` line;
- it refuses the duplicate keys Unreal files may hold.

The driver reads the file and changes only `Key=value` lines inside
`[/Script/Dominion.DedicatedServerSettings]`, in place. It adds missing keys at the end of that
section, and adds the section if it is missing. Every other line keeps its text and order.
- **Reading:** UTF-16 when the file starts with a UTF-16 BOM, otherwise UTF-8 (with or without a
  BOM).
- **Writing:** UTF-8 without a BOM and CRLF line ends, which is what the game writes.
- **A file that cannot be decoded:** reading it returns nothing, and writing it raises
  `game.config.unreadable` (skill rule 7).

### D4. The Owner ID check is in `get_start_command`

`get_start_command(install_path, config)` is the only driver hook that receives the saved
configuration, and a `MessageError` it raises becomes the crash reason shown on the server page
(`game_runs._crash_at_launch`).
1. It takes the Owner ID from the game's file, or from `config` when the file has none.
2. With neither, it raises `game.dragonwilds.owner_missing`.
3. Before returning the command, it writes `OwnerId`, when only `config` has it, and
   `AdminPassword`, from `config`, into the file (D5).
- **Alternative: let the server start and idle.** Rejected: the panel would show a "running" server
  that nobody can join.
- **Alternative: a new hook `pre_start(install_path, config)`.** Rejected for now: it changes the
  contract of every driver, and that is planned in `game-profiles-and-config-editor`.

### D5. Password fields the game strips: `GameDriver.panel_kept_fields`

`save_config` takes the previous values from the game's file when the driver reads one, so a
password removed by hand is not brought back from a stale database copy (the Enshrouded case).
Dragonwilds' admin password is the opposite case: the game removes it itself.
- A new class attribute `panel_kept_fields: tuple[str, ...] = ()` names such fields. In
  `save_config`, for each name in it that the game's file lacks, the previous value comes from the
  saved configuration.
- Every other driver keeps today's behaviour; a test pins down that the Enshrouded case is
  unchanged.
- The driver writes the admin password back before each start (D4). It also writes it on save, so
  the file is right until the next start.
- **Alternative: a side file next to the game's settings, written by the panel.** Rejected: it is a
  second plaintext copy of the password in the game folder, and another file to back up.
- **Alternative: merge the database copy for every password field, for every driver.** Rejected: it
  reverses the Enshrouded decision recorded in `save_config`.

### D6. Backups: saves, settings and moderation list; loose `.sav` files on restore

- `get_backup_paths` returns:
  - `RSDragonwilds/Saved/SaveGames`;
  - `RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini`;
  - `RSDragonwilds/Saved/ServerModerationData.json` (bans; the server logs that it reads this file
    at start).

  A path that does not exist is skipped, as for Windrose's `ServerDescription.json`.
- `restore_fallback_path` maps a loose `*.sav` entry, at any depth, to
  `RSDragonwilds/Saved/SaveGames/<file name>`. It skips everything else.
- There is no `pre_restore` or `post_restore`: the saves are one file per world, so a restored world
  never mixes with the files of another one.

### D7. Defaults and texts

- **Fields and defaults:**
  - `OwnerId`: text, required.
  - `ServerName`: text.
  - `DefaultWorldName`: text. The help says the save with this name is loaded and created if
    missing.
  - `AdminPassword` and `WorldPassword`: password.
  - `PlatformPolicy`: select, Crossplay by default.
  - `Port`: number, 7777.
  - `BeaconPort`: number, 8888.
- `stop_grace_s` stays at 60: the server closes in under a second, so the default costs nothing.
- `prerequisites = ("vc_runtime", "app_compat", "media_foundation", "dsound")`.

## Risks / Trade-offs

- [Whether the world is saved on Stop with players connected could not be tested without a client]
  → The run log records "closed by itself". The owner checks after the first play session that the
  world kept its progress (the docs say so). If it did not, a later change can add a longer wait or a
  save request.
- [A future game update may rename keys or start keeping `AdminPassword`] → The driver only adds and
  replaces its own keys. If the game keeps the password, writing it again changes nothing.
- [The game-port join address is not how players usually join (they use the server list)] → The
  docs say so. The address is still what the operator forwards on the router.
- [The admin password is stored in plaintext in the panel database and in the game's file] → The
  same as every other game's passwords. The panel database and the game folder are readable only by
  administrators and LocalSystem.

## Security

- **Form input.** It goes only into the game's own settings file and the command-line port numbers.
  The ports are integers validated by `valid_port`. Values written into the file are single lines:
  carriage returns and line feeds are removed, so a field cannot add a key or a section. The process
  is started with an argument list, never through a shell.
- **Files.** Paths are fixed and relative to the install folder. The restore fallback places a
  `.sav` by its file name only (no directories from the ZIP). The restorer already rejects unsafe ZIP
  entries.
- **Process.** The server runs as LocalSystem like the other games. Nothing from the game is
  committed or redistributed.

## Migration Plan

Nothing to migrate: it is a new driver, and the new class attribute defaults to an empty tuple.
Rolling back the panel version removes the driver. Existing Dragonwilds servers then show "This
server's game is not supported by this panel version" (`server.driver_missing`), and their files
stay on disk.

## Windows Server Core and PowerShell 5.1

No PowerShell changes. On Server Core the game needs App Compatibility for `OPENGL32.dll`, like
Windrose. The System page and the installer summary already list it for the games that declare
`app_compat`.
