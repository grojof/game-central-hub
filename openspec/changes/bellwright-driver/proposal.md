# Proposal

## Why

The owner wants to host **Bellwright** (Donkey Crew). Its dedicated server arrived with the update of
7 December 2026 and has changed several times since. It is a free Steam tool, app 4664430: Windows
only, anonymous SteamCMD, about 5.8 GB. The panel has no driver for it.

The current build (27321486) was downloaded with the scratch SteamCMD and run through the panel's
own launch code, outside the repository. Two of its behaviours are unlike any game the panel runs
today:

- **Stop loses progress.** On the panel's close request (Ctrl+Break), the server is terminated in
  under half a second with code `0xC000013A`, and its save file is not touched. It saves only:
  - before it pauses an empty world;
  - after players have played;
  - through its own **admin connection**: a TCP listener on `127.0.0.1`, enabled by the environment
    variables `MIST_ADMIN_SECRET` and `MIST_ADMIN_PORT`. Its `shutdown` command answered
    `{"save":"queued"}`, logged `shutdown: world saved, exiting`, and the server exited with code 0
    in about 4 s.
- **Secrets must not go on the command line.** The join password can be passed as
  `-ServerPassword=...`, but the server then prints it in its log, in the `Command Line:` line. That
  log is what the panel's console shows and lets the operator download. The server also reads the
  password from the environment variable `MIST_SERVER_PASSWORD`, which the community images use.

The panel today launches games with a command and a folder only, and stops every game with
Ctrl+Break. This change adds the two things Bellwright needs, in a form any later driver can use,
and the driver itself.

An independent review of the first version of this plan, before any code, moved the admin port
and secret out of the form and the install folder, and bounded the stop's timing (design D3, D4).

The owner chose:
- **Stop:** through the admin connection, falling back to Ctrl+Break when it does not answer.
- **World settings:** the 23 world rules (raids, hunger, damage…) go in a later change.

Plan context: [analysis/2026-11-28-redesign.md](../../../analysis/2026-11-28-redesign.md) section 5
(one driver per game until `game-profiles-and-config-editor`; anonymous SteamCMD only).

## What Changes

- **A new game in the "Add server" list: Bellwright.**
  - **Install and update:** with **Install / Update**, like the other Steam games.
  - **Start:** the panel runs the server program itself,
    `Bellwright/Binaries/Win64/BellwrightServer-Win64-Shipping.exe`, never Steam's
    `BellwrightServer.exe`, which starts it as a second process.
  - **Options passed:** the map, with the player limit when one is set, and crossplay mode. With
    crossplay the server is listed in the game's server browser; Steam mode without extra options is
    LAN only, as the server's own log warns. Also the server name, the world's save name, the game
    port and the ping port. Finally its own data folder (`-UserDir`), which the server asks for, so
    its saves and settings stay in `Bellwright/Saved`.
- **Configuration tab:**
  - **Server name**;
  - **World name** (the save, created on the first start);
  - **Join password**: as for every game, an empty field keeps the current one;
  - **Max players**: empty keeps the game's own limit, 45;
  - **Game port** (UDP 7777);
  - **Ping port** (UDP 27265, for the browser's ping column).

  The game has no settings file of its own, so the panel's saved copy is the only one.
- **Secrets reach the game through its environment, not its command line.**
  - A driver can give environment variables for the game's process, in a new driver hook.
  - Their values never appear in the run log, the console or the command line.
  - Bellwright receives its join password and its admin secret this way.
- **Stop, Restart and the nightly maintenance close Bellwright cleanly.**
  - A driver can ask its game to close its own way, in a new driver hook. The panel tries it
    first and falls back to Ctrl+Break when the request fails.
  - It then waits the driver's grace period and ends the game by force after it, as today.
  - Bellwright's request is the admin connection's `shutdown`, which saves the world first.
  - The run log says which way the game was asked to close.
  - The time the request takes, at most 10 s, counts toward the grace period, so Restart and the
    maintenance never wait longer than today.
- **The admin connection's port and secret are new at every start.** The panel picks a free local
  port and a random secret, and keeps them with the run: in the panel's database, cleared when the
  run ends. That way it can still close the game after a panel restart or update. Nothing is
  written to the install folder, and there is no admin field to set.
- **How to connect and the firewall:** the game port and the ping port, both UDP. Players find the
  server by name in the game's server browser.
- **Backups:** the saves (`Bellwright/Saved/SaveGames`: the world `<name>_auto.sav`, its rolling
  `_backup0` copy, and `ServerIdentity.sav`, which holds the server code players keep in their
  favourites). A ZIP of a single-player `.sav` is restored into the saves folder.
- **Docs:** `docs/games.md` (steps to add it, connection, stop, backups, bringing a world from
  single-player), the README table, `THIRD_PARTY_NOTICES.md`, `docs/adding-drivers.md` and the
  driver skill (the two new hooks), and `CHANGELOG.md`.

Out of scope:
- **The 23 world settings** (a later change, owner's decision).
- **Showing the server code** in How to connect (it is in the game's log).
- **Workshop mods.**
- **Platform modes other than crossplay** (Steam LAN, PlayStation, Xbox).
- **`-ServerFpsCap`** and **`-NoPauseWhenEmpty`**: the game's defaults are kept. Pausing an empty
  world is what saves it when the last player leaves.
- **Beta branches** (the `preview` branch).

## Capabilities

### New Capabilities
- `bellwright-server`: how the panel installs, configures, starts, stops, connects players to and
  backs up a Bellwright dedicated server, including its admin connection and its secrets.

### Modified Capabilities
- `server-lifecycle`:
  - "Stopping a server": a game whose driver has its own close request is asked that way first, and
    Ctrl+Break is the fallback;
  - a new requirement: environment variables a driver gives reach the game, and their values are
    never written to the run log.

## Impact

- **New driver:** `drivers/bellwright.py`.
- **Panel core:**
  - `drivers/base.py`: two optional hooks, the start environment and the close request;
  - `core/game_process.py` and `core/launcher.py`: an environment in the launch spec, for both the
    direct path and the WMI path;
  - `core/game_runs.py`: the start passes the environment and keeps it with the run; the stop and
    the reattach after a panel restart use the close request. The callers of `stop` do not change;
  - migration 0008: `server_runtime.run_env`, the environment of the current run;
  - `templates/server_detail.html`: an empty number field shows empty, not "None".
- **Catalogs:** `locales/en.toml` and `locales/es.toml` get the driver's texts.
- **Tests:**
  - driver unit tests;
  - the launcher's environment (direct and WMI paths) with a real child process that prints it;
  - the stop with a fake close request (accepted, refused, raising, and a game that ignores it);
  - the admin protocol against a fake listener that replays the recorded exchange.
- **Windows prerequisites,** from the binary's imports: Visual C++ runtime, DirectSound, App
  Compatibility (OpenGL32) and Media Foundation.
- **Existing installations:** nothing to migrate. Other games still stop with Ctrl+Break and start
  with the panel's own environment.
- **Dependencies and binaries:** none new; nothing from the game is committed.
