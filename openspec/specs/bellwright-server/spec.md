# bellwright-server Specification

## Purpose

How the panel installs, configures, starts, stops, connects players to and backs up a Bellwright
dedicated server, including the local admin connection it uses to save and close cleanly.

## Requirements

### Requirement: Installing and starting the Bellwright server
The panel SHALL install the game from Steam app 4664430 (anonymous) and SHALL count an install as
complete only when `Bellwright/Binaries/Win64/BellwrightServer-Win64-Shipping.exe` exists. It SHALL
start that program directly, never Steam's `BellwrightServer.exe`, in crossplay mode, with the world's
save name, the server name, the game port, the ping port, the player limit when one is set, and the
data folder `Bellwright` inside the install folder.

#### Scenario: Start command
- **GIVEN** an installed Bellwright server named "My Realm" with world "Valley", game port 7777, ping port 27265 and no player limit
- **WHEN** it is started
- **THEN** the panel runs the server program with the map `Karvenia_08?listen`, `-PlatformMode=Crossplay`, `-ServerName=My Realm`, `-SaveFile=Valley`, `-UserDir=<install>\Bellwright`, `-Port=7777`, `-PingPort=27265`, `-nullrhi`, `-unattended` and `-log`

#### Scenario: Player limit set
- **GIVEN** a Bellwright server whose Max players is 10
- **WHEN** it is started
- **THEN** the map argument is `Karvenia_08?listen?MaxSessionPlayers=10`

#### Scenario: Player limit that is not a whole number
- **GIVEN** a Bellwright server whose Max players is 2.5, 0 or -3
- **WHEN** it is started
- **THEN** the map argument is `Karvenia_08?listen` and the game keeps its own limit

#### Scenario: Server program missing
- **GIVEN** a Bellwright server whose install folder has no server program
- **WHEN** it is started
- **THEN** the start fails with the message that the game is not installed and to use Install / Update

#### Scenario: Console shows the game's log
- **GIVEN** a Bellwright server
- **WHEN** its console is opened
- **THEN** it follows `Bellwright/Saved/Logs/Bellwright.log` in the install folder

### Requirement: Bellwright secrets stay off the command line
At every start the panel SHALL pick a free TCP port on `127.0.0.1` and a new random secret for the
server's admin connection. It SHALL pass them, and the join password when one is set, only as the
environment variables `MIST_ADMIN_PORT`, `MIST_ADMIN_SECRET` and `MIST_SERVER_PASSWORD`. None of
these values SHALL appear in the command line, the install folder or a backup.

#### Scenario: Password and admin connection in the environment
- **GIVEN** a Bellwright server with the join password "letmein"
- **WHEN** it is started
- **THEN** its environment has `MIST_SERVER_PASSWORD=letmein`, a `MIST_ADMIN_PORT` that was free on 127.0.0.1, and a `MIST_ADMIN_SECRET` of 64 characters, and none of them is in the command line

#### Scenario: No join password
- **GIVEN** a Bellwright server with no join password
- **WHEN** it is started
- **THEN** its environment has no `MIST_SERVER_PASSWORD`

#### Scenario: Fresh values at every start
- **WHEN** a Bellwright server is started twice
- **THEN** each start gets its own admin secret

### Requirement: Bellwright settings in the Configuration tab
The Configuration tab SHALL edit the server name, the world name, the join password, the player
limit (empty keeps the game's limit), the game port and the ping port. The game has no settings
file of its own, so they SHALL be kept only in the panel's saved configuration and SHALL take
effect at the next start. As for every game, an empty password field SHALL keep the current
password.

#### Scenario: Saved and used at the next start
- **GIVEN** a stopped Bellwright server
- **WHEN** the operator saves the world name "Valley" and Max players 12
- **THEN** the next start passes `-SaveFile=Valley` and `MaxSessionPlayers=12`

#### Scenario: Join password kept when the field is empty
- **GIVEN** a Bellwright server with a saved join password
- **WHEN** the operator saves the form with the password field empty
- **THEN** the saved join password is unchanged

#### Scenario: Empty player limit shown empty
- **GIVEN** a Bellwright server with no player limit saved
- **WHEN** its Configuration tab is shown
- **THEN** the Max players field is empty

### Requirement: Bellwright closes through its admin connection
To stop a Bellwright server, the panel SHALL first send `shutdown` through the server's admin
connection, with the port and secret of that run, within 10 seconds in all. The request SHALL count
as not delivered when the connection or its handshake fails or the server answers `ok: false`. It
SHALL count as delivered when the server answers `ok: true`, or when the command was sent and no
valid answer came.

#### Scenario: Accepted
- **GIVEN** a running Bellwright server whose admin connection answers the handshake and then `{"ok":true,"result":{"save":"queued"}}` to `shutdown`
- **WHEN** it is stopped
- **THEN** the panel sends the secret, then the `shutdown` command, sends no Ctrl+Break, and the run log says the game was asked to save and close in its own way

#### Scenario: No admin connection
- **GIVEN** a running Bellwright server whose admin port does not accept connections
- **WHEN** it is stopped
- **THEN** the panel falls back to Ctrl+Break and the run log says the game's own request was not accepted

#### Scenario: Refused
- **GIVEN** a Bellwright server whose admin connection answers `{"ok":false,"error":"unknown_command"}`
- **WHEN** it is stopped
- **THEN** the request counts as not delivered

#### Scenario: Sent but no answer
- **GIVEN** a Bellwright server whose admin connection accepts the handshake and the `shutdown` line but never answers
- **WHEN** it is stopped
- **THEN** the request counts as delivered within 10 seconds, and no Ctrl+Break is sent

#### Scenario: Grace period
- **WHEN** the panel stops a Bellwright server
- **THEN** it gives the game 120 seconds from the start of the stop before ending it by force

### Requirement: Connecting to a Bellwright server
The panel SHALL report the game port and the ping port of a Bellwright server, both UDP, from its
saved configuration. It SHALL use 7777 and 27265 when they are missing or invalid. The game port
SHALL be the one joined to the server's addresses. Both SHALL be listed as ports to forward and
opened in Windows Firewall for the server program. The admin port SHALL never be listed or opened.

#### Scenario: Default ports
- **GIVEN** a Bellwright server with no ports saved
- **WHEN** its connection details are requested
- **THEN** they list UDP 7777 (game) and UDP 27265 (ping) and nothing else

#### Scenario: Invalid port value
- **GIVEN** a Bellwright server whose saved game port is 0
- **WHEN** its connection details are requested
- **THEN** the game port shown is 7777

### Requirement: Bellwright backups and restoring a world
A backup of a Bellwright server SHALL hold the folder `Bellwright/Saved/SaveGames`, which has the
world saves and the server identity. A restore SHALL also accept a ZIP of loose `.sav` files and
place each one in the saves folder by its file name.

#### Scenario: Backup contents
- **GIVEN** a Bellwright server with `Valley_auto.sav`, `Valley_auto.sav_backup0` and `ServerIdentity.sav`
- **WHEN** a backup is made
- **THEN** the ZIP holds those three files under `Bellwright/Saved/SaveGames`

#### Scenario: A world brought from single-player
- **GIVEN** a stopped Bellwright server and a ZIP holding only `Valley_auto.sav`
- **WHEN** the operator restores it
- **THEN** the file is placed in `Bellwright/Saved/SaveGames/Valley_auto.sav`

#### Scenario: Other loose files
- **GIVEN** a ZIP holding a loose `notes.txt`
- **WHEN** the operator restores it on a Bellwright server
- **THEN** nothing is written and the restore says the ZIP has nothing the game recognises
