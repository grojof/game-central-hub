# Spec Delta

## MODIFIED Requirements

### Requirement: Stopping a server
Stopping SHALL be accepted for a starting or running server, which goes to stopping. The panel
SHALL first ask the game to close as a console Ctrl+Break would, and SHALL end the game and its
child processes by force only if it still runs after the driver's grace period (60 s by default).
The server SHALL then be stopped, not crashed, and the run log SHALL say how the game ended.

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

## ADDED Requirements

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
