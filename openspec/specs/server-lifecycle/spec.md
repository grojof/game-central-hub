# server-lifecycle Specification

## Purpose

Define the stored state of each game server and how it changes: starting and stopping, capturing
why a game stopped, keeping a log of every run, and keeping games running and tracked across panel
restarts.

## Requirements

### Requirement: Each server has a stored state
Each game server SHALL have one stored state: not installed, installing, stopped, starting,
running, stopping or crashed. It SHALL persist across panel restarts. Every page and command that
shows a server SHALL show this state, and an active job SHALL be shown together with it.

#### Scenario: New server
- **WHEN** a server is created and its game has not been installed yet
- **THEN** its state is not installed

#### Scenario: Install in progress
- **GIVEN** an install job is running for a server
- **WHEN** the server's state is requested
- **THEN** it is installing, together with the job's progress

#### Scenario: Installed game
- **GIVEN** an install job for a server succeeded
- **WHEN** the server's state is requested
- **THEN** it is stopped

### Requirement: Starting a server
Starting SHALL be accepted only for a server that is stopped or crashed and has no active job. The
server SHALL go to starting and, once the game process is running, to running. A start that cannot
launch the game SHALL leave the server crashed with the reason.

#### Scenario: Start an installed server
- **GIVEN** a stopped server with no active job
- **WHEN** it is started
- **THEN** its state becomes running and the process id of the game is stored

#### Scenario: Start a server that is not installed
- **GIVEN** a server whose state is not installed
- **WHEN** a start is requested
- **THEN** nothing is launched and the response says the game must be installed first

#### Scenario: Start an already running server
- **GIVEN** a running server
- **WHEN** a start is requested again, including two requests at the same time
- **THEN** only one game process exists for that server

#### Scenario: Executable cannot be launched
- **GIVEN** a stopped server whose game executable cannot be launched
- **WHEN** it is started
- **THEN** its state becomes crashed with a reason saying the game could not be launched

### Requirement: Stopping a server
Stopping SHALL be accepted for a starting or running server, which goes to stopping. The panel
SHALL first ask the game to close, in its own way when its driver has one, otherwise as a console
Ctrl+Break would, and SHALL end it and its child processes by force only if it still runs after the
driver's grace period (60 s by default). The server SHALL then be stopped, not crashed, and the run
log SHALL say how the game ended.

#### Scenario: Stop a running server
- **GIVEN** a running server
- **WHEN** it is stopped
- **THEN** no process of that game remains and its state is stopped

#### Scenario: Game that closes when asked
- **GIVEN** a running game that saves and exits when it receives Ctrl+Break
- **WHEN** it is stopped
- **THEN** it exits by itself before the grace period ends, it is not killed, and the run log says it closed by itself

#### Scenario: Game that ignores the request
- **GIVEN** a running game that ignores Ctrl+Break
- **WHEN** it is stopped and the grace period passes
- **THEN** the game and its child processes are ended by force, the server is stopped, and the run log says it was ended by force

#### Scenario: Game with its own close request
- **GIVEN** a running game whose driver asks it to close its own way, and the game accepts
- **WHEN** it is stopped
- **THEN** no Ctrl+Break is sent, the game exits by itself, and the run log says it was asked to close its own way and closed by itself

#### Scenario: Its own close request fails
- **GIVEN** a running game whose driver's close request is refused or raises an error
- **WHEN** it is stopped
- **THEN** the panel sends Ctrl+Break as for any other game, and the run log says the game's own request failed

#### Scenario: Its own request accepted but the game stays
- **GIVEN** a running game that accepts its driver's close request but does not exit
- **WHEN** the grace period passes
- **THEN** the game and its child processes are ended by force and the run log says so

#### Scenario: The grace period counts from the start of the stop
- **GIVEN** a game whose driver's close request takes 3 seconds and is accepted, with a grace period of 5 seconds, and the game never exits
- **WHEN** it is stopped
- **THEN** the game is ended by force about 5 seconds after the stop began, not 8

#### Scenario: Stopped after a panel restart
- **GIVEN** a game started before the panel restarted, whose driver has its own close request
- **WHEN** it is stopped
- **THEN** the panel uses that close request first, with the environment the game was started with

#### Scenario: Panel restarted in the middle of a stop
- **GIVEN** a server left stopping when the panel went down, whose driver has its own close request that is no longer accepted
- **WHEN** the panel starts again
- **THEN** no Ctrl+Break is sent, the game gets its grace period to finish, and it is ended by force only after it

### Requirement: Crashes are captured
When a game process ends without being stopped by the panel, the server SHALL become crashed and
SHALL store the exit code, the end time, a reason in plain language and the last 50 lines the game
printed to its console or wrote to its log file during that run. These SHALL stay available after
the process ends and after a panel restart, until the next start.

#### Scenario: Game exits with -1
- **GIVEN** a running game server
- **WHEN** the game exits on its own with code -1 (4294967295)
- **THEN** the server is crashed, its reason says the game stopped with its own error and to check its configuration and its last lines
- **AND** the last lines of that run are shown with it

#### Scenario: Game cannot load a DLL
- **GIVEN** a running game server
- **WHEN** the game exits with code 0xC0000135
- **THEN** the server is crashed with a reason saying a required DLL is missing and what to install

#### Scenario: Game fails within a second
- **GIVEN** a game that writes an error and exits less than one second after it starts
- **WHEN** it is started
- **THEN** the stored last lines include that error

#### Scenario: Unknown exit code
- **WHEN** a game exits on its own with a code the panel does not recognise
- **THEN** the server is crashed with the code in decimal and hexadecimal and its last lines

### Requirement: Every run has a persistent log
Every start of a game SHALL write a log file under the panel's data folder containing, with a
timestamp per line, everything the game printed to its console and wrote to its own log file during
that run, plus the start, stop or crash. Run logs older than the retention limit SHALL be deleted.

#### Scenario: Log of a crashed run
- **GIVEN** a game that crashed
- **WHEN** the operator opens the log of that run, also after a panel restart
- **THEN** it contains the game's output with times and the crash with its reason

#### Scenario: Log file the game recreates
- **GIVEN** a game that deletes and recreates its log file when it starts
- **WHEN** it is started
- **THEN** the run log contains the lines of the new file from its first line

### Requirement: Games keep running when the panel restarts
A running game SHALL keep running when the panel or its service is restarted, stopped for an
update, or ends unexpectedly. Only an explicit stop of that server, or stopping the machine, SHALL
stop it.

#### Scenario: Panel service restarted
- **GIVEN** a running game server
- **WHEN** the panel's service is restarted
- **THEN** the game process keeps running with the same process id

#### Scenario: Panel process killed
- **GIVEN** a running game server
- **WHEN** the panel's process and the processes it started directly are killed
- **THEN** the game process keeps running

### Requirement: Reconciliation on panel start
When the panel starts it SHALL check every server recorded as starting, running or stopping. A game
whose recorded process still exists with the same creation time and executable SHALL be re-attached
and shown as running, its output followed again. A game that is no longer running SHALL be recorded
as crashed with a reason saying it ended while the panel was not running. A process id now used by
another program SHALL NOT be adopted.

#### Scenario: Game still running after a panel restart
- **GIVEN** a running game server and the panel is restarted
- **WHEN** the panel starts
- **THEN** the server is running, it can be stopped from the panel, and its new output reaches its run log

#### Scenario: Game ended while the panel was down
- **GIVEN** a running game server that exits while the panel is not running
- **WHEN** the panel starts
- **THEN** the server is crashed with a reason saying it ended while the panel was not running, and Start is available

#### Scenario: Process id reused by another program
- **GIVEN** a recorded game process id that, after a reboot, belongs to a different program
- **WHEN** the panel starts
- **THEN** that program is not adopted or stopped, and the server is not shown as running

### Requirement: Panel log lines have timestamps
Every line the panel writes to its own log SHALL start with the date and time, so that it can be
correlated with job and run logs.

#### Scenario: Service log
- **WHEN** the panel writes a line to its log
- **THEN** the line starts with the date and time

### Requirement: Automatic restart after a crash
When a server with automatic restart on crashes, the panel SHALL start it again after 10 seconds,
unless it already crashed 3 times in the last 10 minutes; it then stays crashed and the server page
SHALL say that automatic restart gave up. The page SHALL say when and why a game was restarted.
Automatic restart SHALL be on for every server unless the operator turns it off.

#### Scenario: Crash with automatic restart on
- **GIVEN** a running server with automatic restart on
- **WHEN** the game crashes
- **THEN** about 10 seconds later it is running again and the page says it was restarted after a crash, with the crash reason

#### Scenario: Crash loop
- **GIVEN** a game that crashes right after every start
- **WHEN** it has crashed 3 times within 10 minutes
- **THEN** it is not started again, it stays crashed, and the page says automatic restart gave up after 3 crashes

#### Scenario: Automatic restart off
- **GIVEN** a server whose automatic restart the operator turned off
- **WHEN** the game crashes
- **THEN** it stays crashed

#### Scenario: Stopped by the operator
- **WHEN** the operator stops a server with automatic restart on
- **THEN** it is not started again

### Requirement: Games start again after the panel or the machine restarts
When the panel starts, it SHALL start again every server with automatic restart on that was
running when the panel or the machine stopped and whose game is no longer running. A game still
running SHALL be re-attached as today, not started twice.

#### Scenario: Machine restarted by Windows Update
- **GIVEN** a running server with automatic restart on, and the machine restarts
- **WHEN** the panel service starts again
- **THEN** the game is running again and the page says it was restarted after the panel was not running

#### Scenario: Panel restarted while the game kept running
- **GIVEN** a running game and a restart of only the panel service
- **WHEN** the panel starts again
- **THEN** it re-attaches to the game and does not start a second one

### Requirement: Environment variables a driver gives reach the game
When a driver gives environment variables for its game, the panel SHALL start the game with the
launcher's environment plus those variables, on every launch path, and SHALL keep them with the run
until it ends, so the game can be asked to close after a panel restart. The run log, the console and
the command line SHALL show at most their names, never their values.

#### Scenario: Variables reach the game
- **GIVEN** a driver that gives `GAME_SECRET=abc123` for its game
- **WHEN** the game is started
- **THEN** the game process sees `GAME_SECRET=abc123` together with the rest of the launcher's environment

#### Scenario: Values are never logged
- **GIVEN** a driver that gives `GAME_SECRET=abc123`
- **WHEN** the game is started
- **THEN** the run log has no `abc123`

#### Scenario: Launched through Windows (WMI)
- **GIVEN** the panel must launch games through Windows' process service, because its own job does not allow a game to outlive it
- **WHEN** a game whose driver gives `GAME_SECRET=abc123` is started
- **THEN** the game process sees `GAME_SECRET=abc123`, and the temporary file that carried the launch request no longer exists

#### Scenario: Games without variables
- **GIVEN** a driver that gives no environment variables
- **WHEN** its game is started
- **THEN** it gets the launcher's environment unchanged, as before this change
