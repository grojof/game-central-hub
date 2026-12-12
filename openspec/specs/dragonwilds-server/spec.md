# dragonwilds-server Specification

## Purpose

How the panel installs, configures, starts, stops, connects players to and backs up a RuneScape:
Dragonwilds dedicated server, including the settings the game itself rewrites at every start.

## Requirements

### Requirement: Installing and starting the Dragonwilds server
The panel SHALL install the game from Steam app 4019830 (anonymous) and SHALL count an install as
complete only when the server program `RSDragonwilds/Binaries/Win64/RSDragonwildsServer-Win64-Shipping.exe`
exists. It SHALL start that program directly, not Steam's launcher, with the game port and the world
settings port the operator set, and SHALL show the game's own log in the console.

#### Scenario: Start command
- **GIVEN** an installed Dragonwilds server with an Owner ID, game port 7777 and world settings port 8888
- **WHEN** it is started
- **THEN** the panel runs the server program with the project name `RSDragonwilds`, `-log`, `-Port=7777` and `-BeaconPort=8888`

#### Scenario: Ports changed by the operator
- **GIVEN** a Dragonwilds server whose game port is 17777 and world settings port is 18888
- **WHEN** it is started
- **THEN** the command carries `-Port=17777` and `-BeaconPort=18888`

#### Scenario: Server program missing
- **GIVEN** a Dragonwilds server whose install folder has no server program
- **WHEN** it is started
- **THEN** the start fails with the message that the game is not installed and to use Install / Update

#### Scenario: Console shows the game's log
- **GIVEN** a Dragonwilds server
- **WHEN** its console is opened
- **THEN** it follows `RSDragonwilds/Saved/Logs/RSDragonwilds.log` in the install folder

### Requirement: A Dragonwilds server needs its Owner ID to start
The panel SHALL refuse to start a Dragonwilds server whose settings have no Owner ID. The refusal
SHALL say that the Owner ID is missing, that it is the operator's Player ID shown at the bottom of the
game's Settings menu, and to enter it in the Configuration tab. The refusal SHALL exist in every UI
language.

#### Scenario: No Owner ID
- **GIVEN** a Dragonwilds server whose settings file and saved configuration have no Owner ID
- **WHEN** the operator starts it
- **THEN** the game is not launched and the server page shows the missing Owner ID message as the reason

#### Scenario: Owner ID only in the saved configuration
- **GIVEN** a Dragonwilds server with no settings file yet and an Owner ID in the panel's saved configuration
- **WHEN** it is started
- **THEN** the game is launched and its settings file holds that Owner ID

### Requirement: Dragonwilds settings in the Configuration tab
The Configuration tab SHALL show and edit these entries of the section
`[/Script/Dominion.DedicatedServerSettings]` of `RSDragonwilds/Saved/Config/WindowsServer/DedicatedServer.ini`:
`OwnerId`, `ServerName`, `DefaultWorldName`, `AdminPassword`, `WorldPassword` and `PlatformPolicy`
(Crossplay, PC, PlayStation, Xbox or Nintendo). Saving SHALL keep every other line of the file as it
was. It SHALL create the file when it does not exist, and SHALL refuse to change a file it cannot
read.

#### Scenario: Read the file the game wrote
- **GIVEN** the settings file the real server generated, with server name `Server-35264` and world name `World-36262`
- **WHEN** the Configuration tab is opened
- **THEN** it shows that server name, that world name and the platform Crossplay

#### Scenario: Save keeps what the panel does not manage
- **GIVEN** a settings file with `ServerGuid` and `bAllowSendingCrashDumps` lines and its first comment line
- **WHEN** the operator saves a new server name
- **THEN** the file has the new server name and still has those lines unchanged

#### Scenario: First save creates the file
- **GIVEN** a Dragonwilds server whose settings file does not exist
- **WHEN** the operator saves the form
- **THEN** the file is created with the section and the values entered

#### Scenario: Unreadable file
- **GIVEN** a settings file that is not valid text
- **WHEN** the operator saves the form
- **THEN** the save is refused with the message that the file cannot be read and was not changed, and the file is left as it was

#### Scenario: Platform outside the list
- **WHEN** the form is submitted with a platform that is not one of the five
- **THEN** the save is refused with the invalid choice message

### Requirement: The Dragonwilds admin password survives the game's rewrite
The game removes `AdminPassword` from its settings file each time it starts. The panel SHALL keep
the admin password in its saved configuration and SHALL write it into the settings file before every
start. Saving the form with the admin password field empty SHALL keep the current password even when
the game's file no longer has it.

#### Scenario: Written back before the start
- **GIVEN** a Dragonwilds server whose saved configuration has an admin password and whose settings file has none
- **WHEN** it is started
- **THEN** the settings file has that admin password when the game is launched

#### Scenario: Empty field after the game removed it
- **GIVEN** a saved admin password, and a settings file the game rewrote without it
- **WHEN** the operator saves the form with the admin password field empty
- **THEN** the saved configuration still has the admin password

#### Scenario: Other games are not affected
- **GIVEN** an Enshrouded server whose admin group was removed from its file by hand, and a saved copy that still has its password
- **WHEN** the operator saves the form with the password field empty
- **THEN** the password is not brought back from the saved copy

### Requirement: Connecting to a Dragonwilds server
The panel SHALL report the game port and the world settings port of a Dragonwilds server, both UDP,
from its saved configuration. It SHALL use 7777 and 8888 when they are missing or invalid. The game
port SHALL be the one joined to the server's addresses. Both SHALL be listed as ports to forward and
opened in Windows Firewall for the server program.

#### Scenario: Default ports
- **GIVEN** a Dragonwilds server with no ports saved
- **WHEN** its connection details are requested
- **THEN** they list UDP 7777 (game) and UDP 8888 (world settings)

#### Scenario: Invalid port value
- **GIVEN** a Dragonwilds server whose saved game port is 70000
- **WHEN** its connection details are requested
- **THEN** the game port shown is 7777

### Requirement: Dragonwilds backups and restoring a world
A backup of a Dragonwilds server SHALL hold the folder `RSDragonwilds/Saved/SaveGames`, the settings
file and the moderation list `RSDragonwilds/Saved/ServerModerationData.json` when it exists. A restore
SHALL also accept a ZIP of loose `.sav` files and place each one in the saves folder.

#### Scenario: Backup contents
- **GIVEN** a Dragonwilds server with a world save, a settings file and a moderation list
- **WHEN** a backup is made
- **THEN** the ZIP holds the save, the settings file and the moderation list

#### Scenario: A world brought from single-player
- **GIVEN** a stopped Dragonwilds server and a ZIP holding only `MyWorld.sav`
- **WHEN** the operator restores it
- **THEN** the file is placed in `RSDragonwilds/Saved/SaveGames/MyWorld.sav`

#### Scenario: Other loose files
- **GIVEN** a ZIP holding a loose `notes.txt`
- **WHEN** the operator restores it on a Dragonwilds server
- **THEN** that file is not written anywhere and the restore says the ZIP has nothing the game recognises

### Requirement: Stopping a Dragonwilds server
Stop SHALL ask the Dragonwilds server to close the way Ctrl+Break in its console would. It SHALL end
the server by force only if it is still running after the standard waiting time. This was verified
on a real installation: the server logs `Engine exit requested (reason: ConsoleCtrl RequestExit)` and
exits in under a second. The automated tests cover only the waiting time the driver declares.

#### Scenario: Waiting time
- **WHEN** the panel stops a Dragonwilds server
- **THEN** it waits the standard 60 seconds before ending it by force
