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
Stopping SHALL be accepted for a starting or running server. The server SHALL go to stopping and,
once the game process and every process it started have ended, to stopped. A server stopped this
way SHALL NOT be reported as crashed.

#### Scenario: Stop a running server
- **GIVEN** a running server
- **WHEN** it is stopped
- **THEN** no process of that game remains and its state is stopped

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
