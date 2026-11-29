# server-maintenance Specification

## Purpose

Define the nightly maintenance the panel runs for each game server without anyone at the keyboard:
when it runs, how it stops, backs up and starts the game, which automatic backups it keeps, what it
does when it cannot run, and what the operator sees and can change.

## Requirements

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

### Requirement: Maintenance never runs twice or over a job
A server's maintenance SHALL run at most once per day. It SHALL NOT run while an install, update or
repair job of the server is queued or running; it SHALL then be skipped for that day and the result
SHALL say why. A maintenance missed while the panel was not running SHALL run when the panel comes
back within one hour of its time, and SHALL otherwise be skipped until the next day.

#### Scenario: Job running at the maintenance time
- **GIVEN** a server with an install job running at 05:00
- **WHEN** it is 05:00
- **THEN** the game is not stopped, no backup is made, and the last maintenance result says it was skipped because of the job

#### Scenario: Panel back 20 minutes late
- **GIVEN** the panel was not running at 05:00 and starts at 05:20
- **WHEN** the panel starts
- **THEN** the maintenance of that day runs once

#### Scenario: Panel back hours late
- **GIVEN** the panel was not running at 05:00 and starts at 09:00
- **WHEN** the panel starts
- **THEN** the maintenance of that day does not run and runs again the next day at 05:00

#### Scenario: Two ticks in the same minute
- **WHEN** the panel checks the schedule twice within the maintenance minute
- **THEN** the maintenance runs once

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

### Requirement: Only automatic backups are pruned
After a maintenance backup, the panel SHALL delete the server's oldest automatic backups beyond the
number the operator chose (7 unless changed, from 1 to 100). Manual, uploaded and imported backups
SHALL never be deleted by this.

#### Scenario: Eighth automatic backup
- **GIVEN** a server with 7 automatic backups and 2 manual ones, keeping 7
- **WHEN** its maintenance creates a new automatic backup
- **THEN** the oldest automatic backup is deleted (file and record), and the 2 manual ones remain

#### Scenario: Keep fewer
- **GIVEN** a server with 7 automatic backups
- **WHEN** the operator sets it to keep 3 and the next maintenance runs
- **THEN** 3 automatic backups remain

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
