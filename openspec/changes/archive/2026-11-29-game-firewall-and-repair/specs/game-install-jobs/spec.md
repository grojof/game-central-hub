# Spec Delta

## ADDED Requirements

### Requirement: Repair from the server page
The server page of a game installed with SteamCMD SHALL offer a Repair action that, after the
operator confirms, starts a repair job (every file validated). It SHALL follow the same rules,
refusals, progress, log and result as Install / Update, and SHALL be available only while the game
is installed and stopped and no job is active. Panel messages that advise repairing the game SHALL
name this action.

#### Scenario: Repair an installed game
- **GIVEN** an installed and stopped Enshrouded server
- **WHEN** the operator presses Repair and confirms
- **THEN** a repair job starts, its progress is shown like an install's, and SteamCMD is asked to validate every file

#### Scenario: Repair while the game runs
- **GIVEN** a running server
- **WHEN** the Repair action is requested
- **THEN** it is refused saying to stop the server first, and no job is created

#### Scenario: Repair not offered
- **GIVEN** a server that is not installed, or a generic server
- **WHEN** its page is shown
- **THEN** no Repair action is offered

#### Scenario: Cancel the confirmation
- **WHEN** the operator presses Repair and does not confirm
- **THEN** no job is created
