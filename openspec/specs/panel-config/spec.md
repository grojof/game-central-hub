# panel-config Specification

## Purpose

Define where the panel's configuration (`config.yaml`) lives, how all of its components find it,
and how it is read and written without losing or corrupting data.

## Requirements

### Requirement: Single configuration location
The panel SHALL use exactly one configuration file: the one named by the `GAMEHUB_CONFIG`
environment variable when it is set and not empty, otherwise `config.yaml` in the application
folder. The path SHALL be resolved to an absolute path once at startup.

#### Scenario: No environment variable
- **GIVEN** `GAMEHUB_CONFIG` is not set
- **WHEN** the panel starts
- **THEN** it reads `config.yaml` from the application folder

#### Scenario: Environment variable set
- **GIVEN** `GAMEHUB_CONFIG` points to a valid configuration file outside the application folder
- **WHEN** the panel starts
- **THEN** it uses the values from that file
- **AND** it neither reads nor modifies the `config.yaml` in the application folder

#### Scenario: The log names the file in use
- **WHEN** the panel starts
- **THEN** its startup log states the absolute path of the configuration file in use

### Requirement: Every component uses the same configuration
The web server, its launcher, the settings page, SteamCMD path persistence and the admin CLI
(`manage.py`) SHALL read and write exactly the file resolved by "Single configuration location".

#### Scenario: Saving settings with an injected configuration
- **GIVEN** `GAMEHUB_CONFIG` points to a temporary file
- **WHEN** an administrator saves the settings page
- **THEN** the change is stored in that temporary file
- **AND** the `config.yaml` in the application folder does not change

#### Scenario: Installing SteamCMD with an injected configuration
- **GIVEN** `GAMEHUB_CONFIG` points to a temporary file
- **WHEN** a SteamCMD installation started from the panel succeeds and its path is saved
- **THEN** the path is stored in that temporary file and in no other file

#### Scenario: The CLI honours the injected configuration
- **GIVEN** `GAMEHUB_CONFIG` points to a temporary file
- **WHEN** `manage.py secure` runs
- **THEN** the new `secret_key` is written to that temporary file

#### Scenario: The launcher honours the injected configuration
- **GIVEN** `GAMEHUB_CONFIG` points to a file whose `app.port` differs from the application folder's file
- **WHEN** the panel is started with the launcher without a port argument
- **THEN** it listens on the port from that file

### Requirement: Startup with a missing or invalid configuration
If the configuration file does not exist, cannot be read or is not valid YAML, the panel and the
CLI SHALL refuse to start with a message that states the path, what is wrong and what to do, and
SHALL exit with a non-zero code; a traceback SHALL NOT be the only message.

#### Scenario: File does not exist
- **GIVEN** the resolved path does not exist
- **WHEN** the panel starts
- **THEN** it exits with a non-zero code
- **AND** the message states the path searched and to create the file or fix `GAMEHUB_CONFIG`

#### Scenario: Invalid YAML
- **GIVEN** the file exists but its content is not valid YAML
- **WHEN** the panel or `manage.py` starts
- **THEN** it exits with a non-zero code
- **AND** the message states the path and the line of the error

#### Scenario: Content is not a mapping
- **GIVEN** the file is valid YAML but empty or with a list at the root
- **WHEN** the panel starts
- **THEN** it exits with a non-zero code with a message saying the file does not have the expected format

### Requirement: Safe configuration writes
Every write of the configuration file SHALL be atomic: the file holds either the complete previous
content or the complete new content, never a partial one. If a write fails, the previous content
SHALL be kept and the action that requested the write SHALL report the failure to the user.

#### Scenario: Write failure
- **GIVEN** writing the new file fails (for example, disk full or no permission)
- **WHEN** an administrator saves the settings page
- **THEN** the configuration file keeps its previous content intact
- **AND** the page reports that the settings could not be saved and what to check, instead of confirming the save

#### Scenario: No leftover temporary files
- **WHEN** a write finishes, successfully or not
- **THEN** no temporary file remains next to the configuration file

### Requirement: Unmanaged keys are preserved
Saving the configuration from any component SHALL keep the keys and values that component does not
change, including keys unknown to the panel.

#### Scenario: Foreign keys preserved
- **GIVEN** the file contains a key the panel does not know
- **WHEN** an administrator saves the settings page
- **THEN** the unknown key and its value are still in the file
