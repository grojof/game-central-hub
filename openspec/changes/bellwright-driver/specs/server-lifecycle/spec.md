# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
