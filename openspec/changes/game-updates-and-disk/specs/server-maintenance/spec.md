# Spec Delta

## MODIFIED Requirements

### Requirement: Nightly maintenance stops, backs up and starts the game
At each server's maintenance time (server local time), the panel SHALL stop a running game with a
clean stop, create a backup marked as automatic, install a pending game update when its setting
allows it, and start the game again if it was running. A stopped or crashed game SHALL be backed up
and updated the same way and left as it was. The maintenance SHALL be on for every server at 05:00
unless the operator changes or turns it off.

#### Scenario: Running game at its maintenance time
- **GIVEN** a running server whose maintenance time is 05:00
- **WHEN** it is 05:00
- **THEN** the game is stopped cleanly, an automatic backup is created, and the game is running again

#### Scenario: Pending game update
- **GIVEN** a running server with a pending game update and the setting on
- **WHEN** its maintenance runs
- **THEN** the game is stopped, backed up, updated by an update job, and running again on the new build, and the result says it was updated

#### Scenario: Stopped game
- **GIVEN** a stopped server whose maintenance time is 05:00
- **WHEN** it is 05:00
- **THEN** an automatic backup is created and the server stays stopped

#### Scenario: Default for a new server
- **WHEN** a server is created
- **THEN** its maintenance is on at 05:00 and keeps 7 automatic backups

#### Scenario: Maintenance turned off
- **GIVEN** a server whose maintenance the operator turned off
- **WHEN** its former maintenance time comes
- **THEN** nothing happens to it

### Requirement: A failed backup does not leave the game down
If the backup or the game update fails, the panel SHALL still start a game it stopped, and the last
maintenance result SHALL say what failed and why. No update SHALL be installed without the backup of
that maintenance. If the game cannot be stopped within its grace period it
SHALL be stopped by force before the backup, as a normal stop does.

#### Scenario: Backup disk full
- **GIVEN** a running server whose backup cannot be written
- **WHEN** its maintenance runs
- **THEN** the game is running again and the last result says the backup failed, with the reason

#### Scenario: Backup fails before an update
- **GIVEN** a running server with a pending update whose backup cannot be written
- **WHEN** its maintenance runs
- **THEN** the update is not installed, the game is running again, and the result says the backup failed

#### Scenario: Game update fails
- **GIVEN** a running server with a pending update that SteamCMD fails to install
- **WHEN** its maintenance runs
- **THEN** the game is started again and the result says the update failed, with the reason

### Requirement: Maintenance settings and results on the server page
The server page SHALL let the operator turn the maintenance on or off, set its time and how many
automatic backups to keep, and, for a Steam server, whether it installs game updates. It SHALL show
the next run and the result of the last one (done, updated, skipped with why, or what failed and
why) in the reader's language. The Backups tab SHALL mark automatic backups as such.

#### Scenario: Change the time
- **WHEN** the operator sets the maintenance time to 04:30 and saves
- **THEN** the setting is stored and the page shows the next run at 04:30

#### Scenario: Invalid values
- **WHEN** the operator saves a time of 25:00 or a number of backups of 0
- **THEN** nothing is saved and the form says which value is wrong and what is allowed

#### Scenario: Automatic backup marked
- **GIVEN** a server with one manual and one automatic backup
- **WHEN** its Backups tab is shown
- **THEN** the automatic one is marked automatic, in text, and the manual one is not

#### Scenario: Game updates setting
- **WHEN** the operator turns off installing game updates for a Steam server and saves
- **THEN** the setting is stored, and a generic server shows no such setting
