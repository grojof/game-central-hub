# Proposal

## Why

The owner wants to host **RuneScape: Dragonwilds** on the same box as the other games. Jagex
released a free dedicated server for Windows and Linux on Steam (app 4019830, anonymous SteamCMD,
[official guide](https://dragonwilds.runescape.com/news/how-to-dedicated-servers)). The panel has
no driver for it, and the generic driver cannot cover it:
- the server does not open a world without the owner's Player ID in its settings file;
- it removes the admin password from that file each time it starts;
- it listens on a second port that players need open, the world settings beacon.

Everything below was checked on a real installation of the current build (27267061). The server ran
on the developer's PC through the panel's own launch and stop code, outside the repository:
- the executable and the arguments it accepts;
- the settings file the server writes and rewrites;
- the ports it listens on and the save it creates;
- that it closes by itself on the panel's close request.

This follows the plan of [analysis/2026-11-28-redesign.md](../../../analysis/2026-11-28-redesign.md)
section 5 (one driver per game until `game-profiles-and-config-editor`; anonymous SteamCMD only).

## What Changes

- **A new game in the "Add server" list: RuneScape: Dragonwilds.**
  - It is installed and updated with **Install / Update**, like the other Steam games (app 4019830,
    about 4.9 GB).
  - The panel starts the server program itself, `RSDragonwilds/Binaries/Win64/RSDragonwildsServer-Win64-Shipping.exe`,
    not Steam's launcher, which starts it as a second process. Its log
    (`RSDragonwilds/Saved/Logs/RSDragonwilds.log`) is shown in the console.
- **Configuration tab.** The game's settings file is
  `RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini`. Its fields:
  - **Owner ID** (required): the operator's Player ID, from the bottom of the game's Settings menu.
  - **Server name**.
  - **World name**: the save the server loads, created on the first start if it does not exist.
  - **Admin password**: players who enter it in the game's Server Management become admins.
  - **World password**: empty for an open server.
  - **Platforms**: Crossplay, PC, PlayStation, Xbox or Nintendo.

  Two more fields, **Game port** (UDP 7777) and **World settings port** (UDP 8888), are passed to
  the server when it starts. Every other line of the file is kept as the game wrote it.
- **A start without an Owner ID is refused.** The server page says what is missing and where the
  operator finds it. The server would otherwise run without a world while the panel shows it as
  running.
- **The admin password survives.** The server deletes it from its file at every start, so the panel
  keeps its own copy and writes it back before each start. Saving the form with the field empty
  keeps the current password, as for the other games.
- **How to connect and the firewall.** Players find the server by its name in the game's server
  list. The official guide says the server shows in that list but cannot be joined when its ports
  are not forwarded. Both ports are listed as ports to forward and are opened in Windows Firewall
  for the server program (spec `game-firewall`).
- **Backups and restore.** A backup holds the saves (`RSDragonwilds/Saved/SaveGames`), the settings
  file and the moderation list (bans). A ZIP with only loose `.sav` files is accepted and restored
  into the saves folder. That is how the operator brings a world from single-player, with the world
  name set to the file's name.
- **Stop.** The server closes by itself when the panel asks it to. In the tests it took less than a
  second.
- **Docs.** `docs/games.md` gets the game's row, a section on what the operator does the first time,
  and a note on importing a world. `CHANGELOG.md` gets the user-visible entry.

Out of scope:
- **Max players.** The game's limit is 6. A command-line override exists only in a third-party
  container, and its effect could not be verified without players.
- **A world selector.** The world is chosen by its name in the World name field.
- **Mods** and the third-party UE4SS loader.
- **Clearing a password from the panel.** An empty field keeps the current one, the same limitation
  as the other games' passwords.
- **The Linux server.**

## Capabilities

### New Capabilities
- `dragonwilds-server`: how the panel installs, configures, starts, stops, connects players to and
  backs up a RuneScape: Dragonwilds dedicated server. It includes the owner ID check and keeping the
  admin password the game removes from its own file.

### Modified Capabilities
(none: the firewall, the connection block, the console, the backups and the update checks already
work for any driver that declares its executable, ports, log and backup paths)

## Impact

- **New driver:** `drivers/dragonwilds.py`.
- **Panel core:**
  - a driver can name password fields that the game removes from its own file;
  - saving the configuration form takes those from the panel's saved copy when the game's file no
    longer has them (`drivers/base.py`, `routers/servers.py`).
- **Catalogs:** `locales/en.toml` and `locales/es.toml` get the driver's texts and the
  missing-owner message.
- **Tests:**
  - unit tests for the driver's settings file, start command, connection and restore;
  - a test of the form keeping the stripped password;
  - the driver contract tests, which now include it.

  One fixture: the settings file the real server generated, which holds no personal data.
- **Docs and changelog:** `docs/games.md`, `CHANGELOG.md`, and the `game-hub-driver` skill (the new
  driver hook).
- **Windows prerequisites** (from the binary's imports): Visual C++ runtime, App Compatibility
  (OpenGL32), Media Foundation and DirectSound. It does not use the old DirectX 9 files.
- **Existing installations:** nothing to migrate.
- **Dependencies and binaries:** none new; nothing from the game is committed.
