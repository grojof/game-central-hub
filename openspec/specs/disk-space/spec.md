# disk-space Specification

## Purpose

Define how the panel warns that a drive it uses is running out of space, and how it keeps the
operations that need gigabytes (installing and updating games) from starting when they cannot fit.
Backups hold only save files and settings, which take little space, so they are not checked.

## Requirements

### Requirement: Low disk space is announced
The dashboard and the System page SHALL warn when a drive that holds the games folder, the backups
folder or the panel's data folder has less than 10 GB or less than 10 % of its size free. The warning
SHALL name the drive, what the panel keeps on it, and its free space, in the reader's language. A
drive that holds several of them SHALL be named once.

#### Scenario: Backups drive almost full
- **GIVEN** the backups folder on a drive of 500 GB with 8 GB free
- **WHEN** the dashboard is shown
- **THEN** it warns that the drive of the backups has 8 GB free

#### Scenario: Enough space
- **GIVEN** every drive the panel uses has more than 10 GB and 10 % free
- **WHEN** the dashboard is shown
- **THEN** there is no disk warning

### Requirement: SteamCMD jobs need room on the games drive
An install, update or repair, from the button or from the nightly maintenance, SHALL be refused
before SteamCMD starts when the drive of the server's folder has less than 2 GB free, saying how much
is free and to make room first.

#### Scenario: Games drive full
- **GIVEN** a games drive with 1 GB free
- **WHEN** the operator presses Install / Update
- **THEN** no job starts and the page says the drive has 1 GB free and needs at least 2 GB
