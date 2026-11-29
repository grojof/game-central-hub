# game-updates Specification

## Purpose

Define how the panel learns that a Steam game it runs has a newer build on Steam, how it shows that
to the operator, and when it installs that build by itself.

## Requirements

### Requirement: The panel checks each Steam game for an update
Once a day, and when the operator presses Check now on the server page, the panel SHALL compare,
for each installed Steam server, the build of the game's public branch on Steam with the build
recorded by its installation. It SHALL NOT check a server while a job of that server is queued or
running, nor a game that is not installed or has no Steam app. A check that fails SHALL be recorded
with its reason and SHALL NOT count as an update.

#### Scenario: Newer build on Steam
- **GIVEN** an installed server whose manifest records build 26331994
- **WHEN** the check finds build 26400000 on the public branch
- **THEN** the server has a pending update from 26331994 to 26400000

#### Scenario: Up to date
- **GIVEN** an installed server whose manifest records the build Steam reports
- **WHEN** the check runs
- **THEN** the server has no pending update and the page says it is up to date, with the time of the check

#### Scenario: Install running
- **GIVEN** a server with an update job running
- **WHEN** the daily check comes
- **THEN** that server is not checked, and the others are

#### Scenario: Steam not reachable
- **WHEN** SteamCMD cannot get the app information
- **THEN** the server page says the check failed and why, and no update is shown as pending

### Requirement: A pending game update is shown
A server with a pending update SHALL show, on its page and on its dashboard card, that a game update
is available, with the installed and the new build, in the reader's language. The notice SHALL go
away once the server is updated to that build or a later check finds none.

#### Scenario: Notice on the dashboard and the server page
- **GIVEN** a server with a pending update to build 26400000
- **WHEN** the dashboard and its page are shown
- **THEN** both say a game update is available, with both builds

#### Scenario: Updated by hand
- **GIVEN** a server with a pending update
- **WHEN** the operator presses Install / Update and the job succeeds
- **THEN** the notice is gone

### Requirement: The maintenance can install game updates
Each Steam server SHALL have a setting, on unless the operator turns it off, that lets its nightly
maintenance install a pending game update. The setting SHALL be shown in the Maintenance card.

#### Scenario: Default for a new server
- **WHEN** a Steam server is created
- **THEN** installing game updates in the maintenance is on

#### Scenario: Turned off
- **GIVEN** a server with a pending update and the setting off
- **WHEN** its maintenance runs
- **THEN** the game is backed up and started again without installing the update, and the notice stays
