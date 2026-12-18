# Design

## Context

See proposal.md for the motivation. These facts were observed on a real installation of build
27321486 (2026-12-18), downloaded with the scratch SteamCMD into a temporary folder outside the
repository. It was started with `core.game_process.launch` and stopped with
`core.console_signal.send_break` or with the admin connection.

- **Steam.** `app_info_print 4664430`:
  - "Bellwright - Dedicated Server", a free Tool, Windows only (depot 4664431, 5.76 GB);
  - parent app 1812450 (the game);
  - Steam's launch entry is `disclaimer.txt`, a file that is not in the depot.

  The install has `BellwrightServer.exe` (launcher), the Steamworks DLLs, and
  `Bellwright/Binaries/Win64/BellwrightServer-Win64-Shipping.exe` with a `steam_appid.txt`
  (1812450).
- **The launcher** starts the shipping binary with the single argument `Bellwright`, as a child
  process.
- **First start with no options.**
  - The server listens on UDP 7777, creates the world "World" on map `Karvenia_08`, and writes
    `Saved/SaveGames/ServerIdentity.sav`. It logs "Server code: XXXX-XXXX", the code players keep in
    their favourites.
  - It warns twice through its `[ServerBootstrap]` messages:
    - without `-UserDir=<folder>`, every server started from the install shares saves, settings and
      server code;
    - in Steam mode without `-SteamServer=1` it is LAN only, and `-PlatformMode=Crossplay` is
      recommended.
- **Options confirmed by the log or the admin status:**
  - `Karvenia_08?listen?MaxSessionPlayers=4` gave `max_players: 4`; without it the limit is 45;
  - `-PlatformMode=Crossplay` gave "[EOSSession] Create: 1, platform mode Crossplay", listening on
    7777;
  - `-ServerName=` and `-SaveFile=` (the save is `<SaveFile>_auto.sav`, with a rolling
    `_auto.sav_backup0`);
  - `-UserDir=` moved `Saved/` (config, logs, saves) to that folder;
  - `-Port=17850` gave "listening on 17850";
  - `-PingPort=27265` gave "[Ping] Answering pings on UDP port 27265". Without it the server does not
    answer pings: the browser shows no ping.
- **Admin connection.** With `MIST_ADMIN_SECRET` and `MIST_ADMIN_PORT` in the environment, the
  server logs "Listening on 127.0.0.1:<port>". The exchange, one JSON object per line:
  1. the client sends `{"secret":"..."}`;
  2. the server answers `{"hello":true,"protocol":1,"build":"UE5-CL-0"}`;
  3. the client sends `{"id":1,"cmd":"<name>","args":{...}}`;
  4. the server answers `{"id":1,"ok":true,"result":{...}}`, or
     `{"id":1,"ok":false,"error":"unknown_command",...}`.

  Commands, from the binary's strings: `status`, `exec`, `broadcast`, `countdown`,
  `countdown_cancel`, `saveworld`, `shutdown`, `settings_get`, `settings_set`, `set_server_name`.
  - `saveworld` answered `{"saved":true}` and wrote `<world>_auto.sav`.
  - `shutdown` answered `{"save":"queued"}`, logged "shutdown: world saved, exiting", wrote the
    save, and the process exited with code 0 about 4 s later.
  - `countdown` with 5 s and no players had not ended the server after a minute.
- **Ctrl+Break.** On a loaded world, the server logged "Engine exit requested (reason: ConsoleCtrl
  RequestExit)" and was gone in 0.3 s with code `0xC000013A` (terminated by Ctrl+C or Break). The
  save file kept its previous time. An empty world pauses after a few seconds
  ("[EmptyServerPause]"), and its strings say a save happens before the pause, "at shutdown or after
  a player has played".
- **Password.**
  - With `-ServerPassword=probe-pass`, the log's `Command Line:` line contains the password.
  - The binary reads `MIST_SERVER_PASSWORD` from the environment, which the community images use.
  - Whether a client is refused without it could not be tested without a client.
- **The binary's imports:** `MSVCP140` and `VCRUNTIME140`, `DSOUND`, `OPENGL32`, and Media
  Foundation (delay-loaded). There is no `d3dx9_43` or `xinput1_3`.

## Goals / Non-Goals

**Goals:**
- A Bellwright driver whose Stop saves the world, and whose secrets never reach a log.
- Two driver hooks that any game can use: an environment for the game, and the game's own close
  request with Ctrl+Break as the fallback. Other drivers keep today's behaviour unchanged.

**Non-Goals:**
- World settings, mods, other platform modes, the server code in How to connect (proposal, out of
  scope).
- A general admin console for games.

## Decisions

### D1. Start command

`[exe, "Karvenia_08?listen[?MaxSessionPlayers=N]", "-PlatformMode=Crossplay", "-ServerName=<name>",
"-SaveFile=<world>", "-UserDir=<install>\Bellwright", "-Port=<p>", "-PingPort=<pp>", "-nullrhi",
"-unattended", "-log"]`.
- `-UserDir` points at the folder the server already uses by default, which is what its own warning
  suggests to keep the saves where they are. Each panel server has its own install folder, so
  servers never share saves.
- `-nullrhi` and `-unattended` are what both community images pass: a server with no rendering and
  no dialogs.
- `-QueryPort` is not passed: in crossplay mode the server is listed through EOS, and the logs show
  no query listener.
- Empty name or world: the server keeps its own default ("World"), and the option is left out.
- An independent review of this plan (before implementation) found the stop-timing, mid-save and
  port-clash problems that D3 and D4 now address.
- **Alternative: Steam's launcher.** Rejected: it starts the real server as a child (skill rule 5).

### D2. `GameDriver.get_start_environment(install_path, config) -> dict[str, str]`

- **Default:** `{}`.
- **`game_runs.start`** passes the result to `game_process.launch(..., env=...)`. That puts it in
  the launch spec, and `core/launcher.py` starts the game with its own environment plus those
  variables.
- **Both launch paths** read the same spec: direct, through stdin, and WMI, through a temporary
  file in the run's log folder.
  - The launcher deletes that file as soon as it has read it. `game_process` deletes it again in its
    `finally`.
  - At start, the panel removes any `launch-*.json` left by a panel that died mid-launch.
  - On the WMI path, the launcher's environment is the one the Windows process service gives it,
    not the panel's.
- **The run log** writes "Environment: NAME1, NAME2" with the names only.
- **Validation (`game_process.check_env`):** names and values must be strings, names non-empty
  without `=` or NUL, values without NUL. An invalid environment is a launch failure.
- **The environment is kept with the run.** It goes in a new `server_runtime.run_env` column
  (migration 0008, a plain `add_column` as in 0006/0007), in the data folder's database, and is
  cleared when the run ends. D3 needs it to ask the game to close after a panel restart.
- **Alternative: `-ServerPassword` on the command line.** Rejected: the game prints it in its own
  log (Context), and the panel writes the command line to the run log.
- **Alternative: setting the variables in the panel's own process.** Rejected: they would leak to
  every other game and to SteamCMD, and games are started concurrently.

### D3. `GameDriver.request_close(install_path, run_env) -> bool | None`, the game's own close request

- **Base class:** returns `None`, meaning the driver has no way of its own, and the panel sends
  Ctrl+Break as today.
- **A driver that has one** receives the environment the game was started with (D2) and returns:
  - `True` when the request reached the game. That includes "sent, but no answer": the game may
    already be saving, and Ctrl+Break would end it mid-save.
  - `False` when it could not be delivered: no connection, a bad handshake, or an explicit refusal.

  It must finish within `CLOSE_REQUEST_TIMEOUT_S` (10 s) in all. An exception counts as `False`.
- **Where it is used.** `game_runs` keeps the request with the run: a callable built in `start` and
  in `reattach`, from the driver, the install path and the run's environment. `stop()`, its callers
  (routes, maintenance, reconcile) and their signatures do not change.
- **`_stop_watched`:**
  1. call the request;
  2. if it is not accepted, send Ctrl+Break;
  3. wait for the game to exit until `start + grace`, where `start` is when the stop began. The time
     the request took comes out of the grace period, so Restart (`grace + 15`) and the maintenance
     (`grace + STOP_MARGIN_S`) still see the stop finish within their wait;
  4. if the game is still there, end it by force.
- **`reattach` of a server left stopping** (the panel went down during a stop): the request is made
  again. If it is not accepted, no Ctrl+Break follows, since the game may be saving from the first
  request. It gets the grace period, then is ended by force.
- **`_stop_unwatched`** is reached only for a game the panel does not watch, after its reattach
  failed. It keeps Ctrl+Break.
- **The run log:**
  - "Asked the game to save and close in its own way";
  - "The game's own close request was not accepted; sending Ctrl+Break";
  - then, as today, "closed by itself" or "ended by force".

  These are fixed sentences: nothing the game sent goes into the run log.
- **Alternative: passing the request through `stop()` from every caller.** Rejected: it touches
  every caller, and one could be missed. The run already knows its driver.
- **Alternative: a pid-based hook.** Rejected: Bellwright's request does not use the pid.

### D4. Bellwright's admin connection

- **Fresh values at every start.** `get_start_environment` picks a free TCP port on `127.0.0.1`,
  binding port 0 and reading the port the system gives, and generates a new secret with
  `secrets.token_hex(32)`. It returns:
  - `MIST_ADMIN_PORT`;
  - `MIST_ADMIN_SECRET`;
  - `MIST_SERVER_PASSWORD`, only when a join password is set.

  Two Bellwright servers never share a port. A port or secret cannot change while the game runs.
  Nothing is written to the install folder, so a backup or restore never carries them.
- **`request_close(install_path, run_env)`** reads the port and the secret from `run_env`. Without
  them, as for a run with no environment, it returns `False`.
- **The protocol client** (`_admin_command(port, secret, cmd)`), all within 10 s:
  1. connect to `127.0.0.1:port`;
  2. send the secret line, then read the hello line, which must be JSON with `"hello": true`;
  3. send the command line, then read one reply line;
  4. lines are capped at 64 KB.

  For `shutdown`:
  - a failure before the command was sent returns `False`;
  - an explicit `"ok": false` returns `False`;
  - a timeout or a broken reply after the command was sent returns `True` (D3).
- **Grace period:** `stop_grace_s = 120`. The real server needed about 4 s with an empty world. A
  big world with players needs more, and waiting longer costs nothing unless the game hangs, while
  a kill during the save is the worst outcome.
- **Alternative: an Admin port field.** Rejected: two servers would default to the same port, and
  changing it while the game runs would make Stop miss the game.
- **Alternative: a secret file in the install folder.** Rejected: read access to that folder, which
  the operator chooses, would be enough to control the server (the admin connection has `exec`).
- **Alternative: `countdown`.** Rejected: in the test it did not end the server within a minute.
- **Alternative: `saveworld` then Ctrl+Break.** Rejected: two requests, and a race with a player's
  last actions, when `shutdown` saves and exits in one.

### D5. Configuration, connection and backups

- **Fields:**
  - `ServerName`: text. Line breaks, NUL and `"` are removed.
  - `SaveFile`, labelled "World name": text. The help says the save is `<name>_auto.sav`.
  - `ServerPassword`, labelled "Join password": password. As for every game, an empty field keeps
    the current one, so a password cannot be removed from the form. This is the existing limitation
    of password fields, stated in the help and the docs.
  - `MaxPlayers`: number with no default. Only a whole number of 1 or more is passed. Anything else,
    or empty, leaves the game's limit, 45.
  - `Port`: number, 7777.
  - `PingPort`: number, 27265.
- **No game file.** `read_config_file` is not defined, so the saved copy is the source, and an
  empty password field keeps the saved one (the router's default).
- **Form template.** An empty number field shows as empty instead of "None": a value is shown only
  when it is not None. A small fix in `templates/server_detail.html`, with a test.
- **`get_connection`:** UDP `Port` with purpose "game", UDP `PingPort` with purpose "ping", through
  `valid_port`.
- **`get_backup_paths`:** `[Bellwright/Saved/SaveGames]`.
- **`restore_fallback_path`:** a loose `*.sav` goes to `Bellwright/Saved/SaveGames/<file name>`, the
  same rule as Dragonwilds.
- **`prerequisites`:** `("vc_runtime", "app_compat", "media_foundation", "dsound")`.

## Risks / Trade-offs

- [The admin protocol is undocumented and could change in an update] → A request that cannot be
  delivered falls back to Ctrl+Break, which stops the game (without the final save) as today. The
  run log says so, and a test pins the recorded exchange.
- [The join password could not be tested with a client] → The variable name comes from the binary
  and from an image used in production. The docs ask the owner to check it after the first session.
- [A free port found at start could be taken by another program before the game binds it] → The
  game then logs "Cannot listen on 127.0.0.1", Stop falls back to Ctrl+Break, and the run log says
  so. The window is a few seconds.
- [The run's environment, with the password and the admin secret, is stored in the database] → It
  sits next to `config_json`, which already holds every game's passwords, in the data folder that
  only administrators and LocalSystem can read. It is cleared when the run ends.
- [Only Delete, or a grace period that runs out, ends the game by force] → Delete does not keep the
  world, and 120 s covers a save.

## Security

- **Inputs.**
  - Name and world go as single arguments in a list, never through a shell. Line breaks, NUL and
    quotes are removed.
  - Ports are integers through `valid_port`.
  - The password goes only to the environment.
- **Secrets.**
  - The password and the admin secret never reach the command line, the run log (names only), the
    console, the install folder or the backups.
  - They live in the run's environment in the database (D2). The WMI launch file holds them only
    until the launcher reads it.
- **Network.** The admin client connects only to `127.0.0.1`, at the port the panel chose, with the
  secret the panel generated. It reads at most 64 KB per line, and the whole request is bounded by
  10 s.
- **Process.** The game runs as LocalSystem like the others. Nothing from the game is committed.

## Migration Plan

- **Migration 0008** adds `server_runtime.run_env` (nullable Text) with a plain `add_column`, and
  its downgrade drops it. Existing runs have none, so they are stopped with Ctrl+Break as before.
- **Other drivers** keep today's behaviour: no environment, and no close request of their own.
- **Rolling back the panel version** removes the driver. Bellwright servers then show "not supported
  by this panel version", and their files stay on disk.

## Windows Server Core and PowerShell 5.1

No PowerShell changes. On Server Core the game needs App Compatibility (`OPENGL32.dll`), Media
Foundation and `dsound.dll`, like Windrose and Dragonwilds. The System page lists them.
