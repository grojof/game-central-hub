---
type: reference
title: "Supported games"
description: "Per-driver reference — SteamCMD App IDs, ports, configuration files, backup paths and known issues on Windows Server."
tags: [drivers, enshrouded, windrose, conan-exiles, dragonwilds, bellwright, steamcmd, ports]
audience: operator
related: [adding-drivers.md, backups.md, setup-production.md]
---

# Supported games

| Driver | Game | Server App ID | Ports | Config editable in the panel |
|--------|-------|-----------------|---------|-----------------------------|
| `enshrouded` | Enshrouded | 2278520 | `queryPort` UDP (15637 by default) | `enshrouded_server.json` |
| `windrose` | Windrose | 4129620 | P2P (no fixed port) | `R5/ServerDescription.json` |
| `conan_exiles_enhanced` | Conan Exiles Enhanced | 443030 | 7777 UDP game, 27015 UDP query | `ConanSandbox/Saved/Config/WindowsServer/*.ini` |
| `dragonwilds` | RuneScape: Dragonwilds | 4019830 | 7777 UDP game, 8888 UDP world settings | `RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini` |
| `bellwright` | Bellwright | 4664430 | 7777 UDP game, 27265 UDP ping | None: the panel's own fields |
| `generic` | Any executable | — | The game's own | `.exe` path and arguments |

All Steam drivers are installed and updated with **Install / Update** (anonymous SteamCMD).

**Stop asks the game to close first.** The panel sends it what Ctrl+Break in its console would, so a
game that handles it saves and exits. If it is still running after 60 seconds, the panel ends it and
every process it started, as before. The run log says which happened: "closed by itself" or "ended
by force". None of the games has RCON. Tell the panel's maintainer if a game is always ended by
force, so its waiting time can be shortened.

**Windows Firewall.** Before each start, the panel opens the game's ports for that game's program
only: one rule per server and protocol, named `Game Central Hub - server <id> (UDP|TCP)`. The rule
is replaced when the ports change and removed when you delete the server. Turn this off in
**Settings → Network** if you manage the firewall yourself. If a rule cannot be created, the game
starts anyway and its page says which ports to open by hand, until a later start succeeds. You still
forward the ports on the router.

## How players connect

Each server page has a **How to connect** block with:
- the local addresses, for players in your network;
- the public address, for players outside it (set it in Settings > Network, see
  [configuration.md](configuration.md#public-address-and-detect));
- the ports to forward.

Each address comes joined with the game's port and has a **Copy** button that copies exactly
`address:port`. The dashboard cards show the main one.

| Game | Players join with | Ports to forward |
|------|-------------------|------------------|
| Enshrouded | `address:queryPort` in the server browser or *Join by IP* | `queryPort` UDP |
| Conan Exiles Enhanced | `address:Port` with *Direct connect* | `Port` UDP (game) and `QueryPort` UDP |
| Windrose | The invite code, shown after the first start | None (peer to peer) |
| RuneScape: Dragonwilds | The server's name in the game's server list | **Game port** UDP and **World settings port** UDP. The server shows in the list without them, but players cannot join |
| Bellwright | The server's name in the game's server browser | **Game port** UDP and **Ping port** UDP (without the ping port the browser shows no ping) |
| Generic | Whatever the game uses | The ones you enter in its **Ports** field (e.g. `UDP 7777, TCP 27015`); without them the panel does not know them |

A new server also shows a step guide: install, configure, open the ports, start. The panel cannot
see your router, so the ports step is ticked when you press **Done, they are open**. The guide
disappears once the server has started.

## Server states

| State | Meaning | What you can do |
|-------|---------|-----------------|
| Not installed | The game files are not there (or not complete) | **Install / Update** |
| Installing | An install, update or repair job is running; the page shows its phase and progress | Wait, or **Cancel**. Start, backup, restore and delete wait until it ends |
| Stopped | Installed and not running | Start, update, back up, restore |
| Starting / Running | The game is running; its output goes to its run log | Stop, restart |
| Crashed | The game ended on its own; the page shows why and its last lines | Read the reason, fix it, start again |

Games keep running when the panel or its service restarts (for example during an update); the panel
finds them again when it starts. If a game ended while the panel was not running (the machine
restarted, for example after Windows Update), it is shown as crashed with that explanation, and
started again if its automatic restart is on.

## Running unattended

Each server's **Configuration** tab has a **Maintenance** card. Both are on for every server, and can
be turned off there:

- **Start the game again if it crashes.** 10 seconds after a crash the panel starts it again. The
  page says when, and why it crashed. If it crashes 3 times within 10 minutes, the panel stops trying
  and the page says so; start it yourself once the cause is fixed. A game you stop is never started
  again by the panel. The same applies after the machine or the panel restarts.
- **Nightly maintenance** (05:00 unless you change it, server time). The panel stops a running game
  cleanly, backs it up and starts it again, so the game is down for a minute or two. A stopped game
  is only backed up. The maintenance is skipped while an install, update or repair runs. If the panel
  was not running at that time, it runs when the panel comes back within an hour, and otherwise the
  next day. If the backup fails, the game is started again anyway. The card shows the next run and
  what happened the last time.

The automatic backups and how many are kept: [backups.md](backups.md#automatic-backups).

## Game updates

When a game is updated on Steam, players' clients update by themselves, and most games then refuse
them on a server that still runs the old build. The panel watches for that:

- **The check.** Once a day it asks Steam (with SteamCMD, anonymously, as an install does) for the
  build of each installed Steam game, one server at a time. It never checks while an install,
  update or repair runs. **Check now** on the server page checks at once.
- **The notice.** When Steam has a newer build, the server page and its card on the dashboard say
  "A game update is available", with both build numbers. A check that fails is shown on the
  server page with its reason; it does not count as an update.
- **Installed in the maintenance.** If **Install game updates in the maintenance** is on (the
  default, on the **Maintenance** card), the nightly maintenance checks again, backs the game up,
  installs the update, and starts the game. The maintenance takes longer while the update
  downloads. If the update fails, the game is started again on the build it had, and the card says
  why. **Install / Update** still works at any time.

## Disk space

The dashboard and **System** warn when a drive holding the games, the backups or the panel's data
has less than 10 GB or 10 % free. Installing or updating a game needs at least 2 GB free on the
games drive, or it is refused before SteamCMD starts, saying how much is free. Backups hold only
save files and settings, so they take little room.

States, figures and install progress update by themselves while the page is open, also when the
change comes from another browser or from `manage.py`. If the live connection is not possible, for
example behind a proxy that buffers it, the page says updates are delayed and refreshes every few
seconds.

## The console and the logs

The **Console** tab shows either source:
- **Game log:** the game's own log file, for games that write one.
- **Console output:** what the game printed in its last run. Every game has it, generic ones
  included.

What you can do with it:
- **Load log** shows the last lines (200 to 1,000) without reading the whole file, however large it
  is.
- **Live** follows the output as it is written. It pauses by itself when you switch to another tab,
  leave the page or do nothing for 10 minutes, and after 30 minutes in any case; press **Live**
  again to continue. While nobody watches, the panel does not read the log at all.
- The page keeps the last 2,000 lines. When a game writes more than can be shown at once, the
  console says how much it skipped.
- **Download** saves the selected log as a file. The crash report also lets you download the run
  log, and an install result its job log.

## When an install fails

The install only counts as done when SteamCMD reports success **and** the game is complete on disk.
The panel says what happened; the job log (link under the result) has every SteamCMD line.

| Message says | What to do |
|--------------|-----------|
| The game was not downloaded (SteamCMD ended without a result) | Start the install again; it was already tried 3 times. Check the server's internet connection |
| Needs a Steam account that owns it | Check that the App ID is the **dedicated server's**; games that need an account are not supported yet |
| Steam has no dedicated server for Windows with this App ID | Check the App ID |
| Its server program is missing | Press **Repair** on the server page: SteamCMD checks every file and downloads what is missing or damaged (saves and settings are kept) |
| SteamCMD stopped working for 20 minutes | Start it again; if it repeats, check disk space and connection |
| Interrupted because the panel stopped | Start it again |

## When a server crashes

The reason comes from the game's exit code; the last lines usually say exactly what is wrong.

| Exit code | Usual cause |
|-----------|-------------|
| `-1` (4294967295) | The game rejected its own configuration or could not start its network (ports, IP, invalid config). The last lines say which |
| `0xC0000135` | A DLL is missing: Visual C++ Redistributable or, on Server Core, App Compatibility (see Windrose below) |
| `0xC0000005` | The game crashed: **Repair** the files, check mods |
| `0xC000007B` | Damaged or wrong-architecture DLL: **Repair** the files |

## Enshrouded

- **Executable:** `enshrouded_server.exe`, with `cwd` in the installation folder. Windows only.
- **Config:** `enshrouded_server.json`, which the server generates on first startup. The panel
  edits the name, players (1-16), `queryPort`, bind IP, difficulty preset, chat and the
  passwords of the *Admin*, *Friend* and *Guest* groups. It keeps everything else (`gameSettings`,
  `tags`, `bannedAccounts`, other groups).
  - Empty password = keep the current one. A group that doesn't exist is only created if you give it a password.
  - **Each group needs a different password.** With two equal passwords the server stops at once
    with `Internal Error: user groups passwords must be unique` and exit code `-1`.
  - Since Content Update #2 there is no global `password` or `gamePort`: access goes through
    `userGroups` and the only port is `queryPort`.
  - `gameSettings` only applies with the `Custom` preset; you edit it by hand in the JSON.
  - The server rewrites the JSON when it shuts down: **edit the config with the server stopped**.
- **Logs:** `logs/enshrouded_server.log`, plus its console, both in the panel's run log. A
  configuration error is printed only on the console, before the log file exists.
- **Backup:** `savegame/` + `enshrouded_server.json`. Restoring old backups: [backups.md](backups.md).

## Windrose

- **Executable:** `R5/Binaries/Win64/WindroseServer-Win64-Shipping.exe -log`. The
  `WindroseServer.exe` wrapper launches another process and exits, which breaks status tracking, so
  it is only used as a last resort.
- **Before starting:** writes `steam_appid.txt`, copies the Steamworks DLLs from SteamCMD and
  clears the RocksDB `LOCK` files left behind by a hard kill.
- **Config:** `R5/ServerDescription.json`. The world selector reads
  `R5/Saved/SaveProfiles/Default/RocksDB/<version>/Worlds/`.
- **Logs:** `R5/Saved/Logs/R5.log`.
- **Backup:** `ServerDescription.json`, `Saved/SaveProfiles`, `Saved/Config/WindowsServer`.

### Windrose closes on startup with `rc=3221225781`

That code is `0xC0000135`: a DLL or a runtime is missing.

First look at **System** in the panel: *Prerequisites for games* lists what Windrose needs from
Windows, whether each one is present and what to do. The same list closes the installer's summary
(`manage.py prerequisites` prints it too). In order:

1. **Visual C++ Redistributable x64.** `setup-server.ps1` installs the version pinned in
   `prerequisites.json` when the installed one is missing or older; run it again to update.
2. **Server Core App Compatibility** (`OPENGL32.dll`) and **Media Foundation**
   (`ResampleDmo.dll`). `setup-server.ps1` installs them; it may ask you to restart Windows.
3. **DirectX End-User Runtime** (`d3dx9_43.dll`, `xinput1_3.dll`). `setup-server.ps1` installs
   Microsoft's June 2010 offline package.
4. **DirectSound (`dsound.dll`).** It is part of Windows itself, not of DirectX, and Windows
   Server Core does not include it; Windows Server with Desktop Experience does. The installer
   **never copies system files from another Windows**: it reports the file as missing. A copy an
   earlier version of the installer put in `System32` is left as it is.
5. If it still fails, identify the DLL: run the server by hand from its folder, or use
   Process Monitor (filter `Result is NAME NOT FOUND`, `Path ends with .dll`) or
   [Dependencies](https://github.com/lucasg/Dependencies) against the executable.

## Conan Exiles Enhanced

- **Executable:** `ConanSandbox/Binaries/Win64/ConanSandboxServer-Win64-Shipping.exe -log -Port -QueryPort -MaxPlayers`.
- **Config:** `Engine.ini` (ports, name, password), `ServerSettings.ini` (admin, PvP,
  region…), `Game.ini` (multipliers).
- **Mods:** the panel's *Mods* tab. It downloads from the Workshop (app 440900), copies `.pak` +
  `.ucas`/`.utoc` to `ConanSandbox/Mods/` and references them in `modlist.txt` as `*<file>.pak`.
- **Backup:** `Saved/game.db`, `Saved/Config/WindowsServer`, `Saved/Mods`.

## RuneScape: Dragonwilds

Jagex's free dedicated server (Steam app 4019830, about 4.9 GB). Up to 6 players; plan 2 GB of RAM
plus 1 GB per player.

**Adding it:**

1. On the dashboard, **Add server**. Choose **RuneScape: Dragonwilds** as the **Server type**, give
   it a name and keep the install folder the panel suggests.
2. On its page, press **Install / Update** and wait for the download to finish.
3. In the **Configuration** tab, enter at least the **Owner ID** (see below) and an **Admin
   password**, then save.
4. On the router, forward the **Game port** and the **World settings port** (UDP 7777 and 8888 by
   default) to this machine. The panel opens them in Windows Firewall by itself.
5. Press **Start**. The first start creates the world named in **World name**. Players find the
   server by its name in the game's server list.

**Details:**

- **Before the first start**, fill in the **Configuration** tab:
  - **Owner ID** (required). It is your Player ID: in the game, open **Settings** and copy it from
    the bottom of the menu. Without it the server never opens a world, so the panel refuses to
    start it and says so.
  - **Admin password.** Players who enter it in **Pause menu > Settings > Server Management** become
    admins. The game deletes it from its settings file every time it starts; the panel keeps its
    own copy and writes it back before each start, so you only enter it once.
  - **World password** (optional) and **Platforms** (Crossplay by default).
- **Executable:** `RSDragonwilds/Binaries/Win64/RSDragonwildsServer-Win64-Shipping.exe RSDragonwilds -log -Port=<game port> -BeaconPort=<world settings port>`.
  Steam's `RSDragonwildsServer.exe` only launches that program as a second process, which breaks
  status tracking, so the panel never uses it.
- **Config:** `RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini`. The panel changes
  only its own lines and keeps the rest of the file as the game wrote it. The game rewrites the file
  at every start, so changes take effect at the next start. The two ports are not in this file: the
  panel passes them when it starts the server.
- **Worlds:** the server loads the save named like **World name** from
  `RSDragonwilds/Saved/SaveGames/` (`<name>.sav`), and creates it on the first start if it does not
  exist.
- **Bringing a world from single-player:**
  1. Stop the server.
  2. On your PC, take the `.sav` file of the world from
     `%LOCALAPPDATA%\RSDragonwilds\Saved\SaveGames\`.
  3. Put it in a ZIP and restore it on the server's **Backups** tab. A ZIP of loose `.sav` files is
     placed in the saves folder.
  4. Set **World name** to the file's name without `.sav`, and start the server.
- **Logs:** `RSDragonwilds/Saved/Logs/RSDragonwilds.log`.
- **Backup:** `Saved/SaveGames`, the settings file and `Saved/ServerModerationData.json` (bans).
- **Stop:** the server closes by itself within a second when the panel asks it to. It does not save
  at that moment; it saves as it plays and saves each player when they leave. After your first real
  session, check that the world kept its progress after a Stop, and tell the panel's maintainer if
  it did not.
- **Windows Server Core:** like Windrose, it needs App Compatibility (`OPENGL32.dll`), Media
  Foundation and `dsound.dll`. **System → Prerequisites for games** lists what is missing.

## Bellwright

Donkey Crew's free dedicated server (Steam app 4664430, about 5.8 GB, Windows only). It appears in
the game's own server browser (crossplay).

**Adding it:**

1. On the dashboard, **Add server**. Choose **Bellwright** as the **Server type**, give it a name and
   keep the install folder the panel suggests.
2. On its page, press **Install / Update** and wait for the download to finish.
3. In the **Configuration** tab, set at least the **Server name** and, if you want one, a **Join
   password**. Save.
4. On the router, forward the **Game port** and the **Ping port** (UDP 7777 and 27265 by default) to
   this machine. The panel opens them in Windows Firewall by itself.
5. Press **Start**. The first start creates the world named in **World name** (`World` if empty).
   Players find the server by its name in the game's server browser.

**Details:**

- **Configuration:** server name, world name, join password, max players (empty keeps the game's
  limit, 45), game port and ping port. The game has no settings file: the panel passes everything
  when it starts the server, so changes take effect at the next start.
  - The join password, once set, cannot be removed from the form: an empty field keeps the current
    one, as for every game's passwords.
  - The world's rules (raids, hunger, damage and so on) are not in the panel yet.
- **Stop saves the world through the game's admin connection.** The server does **not** save when
  it is closed like the other games (Ctrl+Break): it is ended at once and loses what happened since
  its last save. So the panel asks it through its own admin connection, which saves the world and
  exits; Stop, Restart and the nightly maintenance all do this. That connection listens on this
  computer only (`127.0.0.1`), on a port and with a key the panel chooses anew at every start; it is
  never opened in the firewall. If it does not answer, the panel falls back to Ctrl+Break and the
  run log says so. The server gets up to 120 seconds to save.
- **The server also saves by itself** when the last player leaves (it then pauses the empty world)
  and as players play.
- **Executable:** `Bellwright/Binaries/Win64/BellwrightServer-Win64-Shipping.exe`, never Steam's
  `BellwrightServer.exe`, which only starts that program as a second process. The join password and
  the admin key reach the server through its environment, so they never appear in the run log or in
  the game's own log.
- **Server code:** the game gives each server a code that players keep in their favourites. It is
  in the console: search for `Server code:`. It is kept in `Bellwright/Saved/SaveGames/ServerIdentity.sav`,
  which the backups include, so restoring a backup keeps the same code.
- **Logs:** `Bellwright/Saved/Logs/Bellwright.log`.
- **Backup:** `Bellwright/Saved/SaveGames`: the world (`<World name>_auto.sav`), its previous copy
  (`_auto.sav_backup0`) and `ServerIdentity.sav`.
- **Bringing a world from single-player:**
  1. Stop the server.
  2. On your PC, take the world's `.sav` from `%LOCALAPPDATA%\Bellwright\Saved\SaveGames\`.
  3. Rename it to `<World name>_auto.sav` (for example `World_auto.sav`), put it in a ZIP and
     restore it on the server's **Backups** tab. A ZIP of loose `.sav` files is placed in the saves
     folder.
  4. Start the server.
- **After your first real session**, check that:
  - players are asked for the join password;
  - the world kept its progress after a Stop;
  - the server shows its ping in the browser.

  Tell the panel's maintainer if one of them does not.
- **Windows Server Core:** like Windrose, it needs App Compatibility (`OPENGL32.dll`), Media
  Foundation and `dsound.dll`. **System → Prerequisites for games** lists what is missing.

## Add another game

See [adding-drivers.md](adding-drivers.md).
