# panel-database Specification

## Purpose

Define how the panel's database records its schema version and upgrades itself in place, so that
updating the panel never loses users, servers, backups or history.

## Requirements

### Requirement: Schema version is recorded
The database SHALL record the version of its schema. A database created before versioning existed
SHALL be recognised as the first version.

#### Scenario: Database from before versioning
- **GIVEN** a database created by an earlier panel version, without a recorded schema version
- **WHEN** the panel starts
- **THEN** it is recognised as the first schema version and upgraded from there

### Requirement: Upgrades happen in place and keep data
On start the panel SHALL upgrade an older database to the current schema version, one version at
a time, keeping every existing user, server and backup record. Each upgrade step SHALL either
complete fully or leave the database as it was.

#### Scenario: Upgrade an existing installation
- **GIVEN** a database of the first version with users, servers and backup records
- **WHEN** the panel starts
- **THEN** the database is at the current version and every user, server and backup record is unchanged

#### Scenario: Upgrade step fails
- **GIVEN** an upgrade step that fails part-way
- **WHEN** the panel starts
- **THEN** the database is left at its previous version with its data unchanged, and the panel stops with a message saying the database could not be upgraded and that the previous panel version still works with it

#### Scenario: Current database
- **GIVEN** a database already at the current version
- **WHEN** the panel starts
- **THEN** no upgrade step runs

### Requirement: Newer databases are not touched
If the database's schema version is newer than the panel supports, the panel SHALL NOT start and
SHALL NOT modify it, and SHALL say that the database belongs to a newer panel version.

#### Scenario: Rolled-back panel
- **GIVEN** a database upgraded by a newer panel version
- **WHEN** an older panel version starts with it
- **THEN** the panel stops with a message saying the database is from a newer version, and the database is unchanged

### Requirement: Panel and manage.py share the schema
`manage.py` SHALL apply the same schema checks and upgrades as the panel before using the
database, so that either can run first after an update.

#### Scenario: manage.py first after an update
- **GIVEN** a database of the first version and an updated panel that has not started yet
- **WHEN** a `manage.py` command that uses the database runs
- **THEN** the database is upgraded and the command works
