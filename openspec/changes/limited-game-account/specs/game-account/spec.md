# Spec Delta

## Purpose

Run the game servers under a limited Windows account that the panel manages, so a flaw in a game
reached from the internet cannot take over the machine, the panel or its data.

## ADDED Requirements

### Requirement: The games' account
When `app.limited_game_account` is on (the default) and the panel runs as LocalSystem, the panel
SHALL keep a local account `gamehub-games` that belongs to no group but Users. The account SHALL
hold only the right to log on as a batch job, and SHALL be denied local, remote desktop and network
logons. The panel SHALL create the account when it is missing and set it up again when its rights
are missing.

#### Scenario: First start of a game
- **GIVEN** a machine with no `gamehub-games` account
- **WHEN** the panel starts a game
- **THEN** the account exists, it is in no group but Users, it has the batch logon right, and the interactive, remote desktop and network logon rights are denied to it

#### Scenario: Logging on to Windows with it is refused
- **GIVEN** the games' account set up by the panel
- **WHEN** someone tries to log on to Windows with it interactively
- **THEN** Windows refuses the logon

### Requirement: Its password is never stored
Before logging the games' account on, the panel SHALL set a new random password of at least 24
characters, keep it in memory only for that logon, and never write it to a file, the database, a log
or the command line.

#### Scenario: A new password for every launch
- **WHEN** the panel starts two games one after the other
- **THEN** each launch sets a different password, and neither appears in the data folder, the database or the run logs

### Requirement: Games run under the games' account
With the account ready, the panel SHALL start every game under it, with its driver's environment
variables. The panel SHALL first give the account Modify permission on that server's install folder
only. The rest of the panel's folders SHALL stay out of its reach. Stopping (the driver's own
request, Ctrl+Break, the forced end), re-attaching after a panel restart and crash capture SHALL work
as for a game run as LocalSystem.

#### Scenario: The game runs as the limited account
- **GIVEN** a server whose game is started with the account ready
- **WHEN** the game is running
- **THEN** its process belongs to `gamehub-games` and it sees its driver's environment variables

#### Scenario: It can write its folder and nothing of the panel
- **GIVEN** a game running under the games' account
- **WHEN** it tries to write in its own install folder, in `C:\Windows`, and in the panel's data folder
- **THEN** only the write in its own install folder succeeds

#### Scenario: Stop as before
- **GIVEN** a game running under the games' account
- **WHEN** it is stopped
- **THEN** it receives Ctrl+Break (or its driver's own request), closes by itself, and the server is stopped

#### Scenario: After a panel restart
- **GIVEN** a game started under the games' account before the panel restarted
- **WHEN** the panel starts again and then stops it
- **THEN** the panel re-attaches to it and stops it as before

### Requirement: The game still starts when the account cannot be used
When the account cannot be prepared or used, the panel SHALL start the game as LocalSystem as
before, and SHALL say so on the server page and in the run log. The notice SHALL say that the game is
not running under the limited account, the reason, and what the operator can do. It SHALL exist in
every UI language and SHALL clear at the next start that uses the account. With
`app.limited_game_account` off, games SHALL start as LocalSystem with no notice.

#### Scenario: The panel is not LocalSystem
- **GIVEN** the panel running under an ordinary user account, as on a development PC
- **WHEN** it starts a game
- **THEN** the game starts as that user, and the server page and the run log say the limited account could not be used and why

#### Scenario: Setting turned off
- **GIVEN** `app.limited_game_account: false`
- **WHEN** a game is started
- **THEN** it starts as the panel's own account, the account is not created, and there is no notice

#### Scenario: The notice clears
- **GIVEN** a server showing the notice
- **WHEN** a later start uses the games' account
- **THEN** the notice is gone

### Requirement: The account path is tested as LocalSystem
The continuous integration SHALL run the real account path as LocalSystem on a disposable Windows
machine. That run covers creating the account, its rights, the refused interactive logon, a test
game under the account, its folder permissions, Ctrl+Break, the forced end and the re-attach.

#### Scenario: The LocalSystem job
- **WHEN** a pull request changes the launcher, the games' account or the job itself
- **THEN** a CI job runs those checks as LocalSystem through a scheduled task and fails if any of them fails
