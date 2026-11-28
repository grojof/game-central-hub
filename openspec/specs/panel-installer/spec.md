# panel-installer Specification

## Purpose

Define how `setup-server.ps1` installs or updates the panel on the server: which Python version it
uses, how it prepares the virtual environment, how it installs verified dependencies and which
files it copies.

## Requirements

### Requirement: Supported Python version
The installer SHALL run the panel with CPython 3.14. If a Python 3.14.x is already present on the
server it SHALL use it; otherwise it SHALL install the configured default patch version (3.14.10).
It SHALL never use another minor version of Python.

#### Scenario: Python 3.14 already installed
- **GIVEN** the server has Python 3.14.x
- **WHEN** the installer runs
- **THEN** it uses that Python without installing another

#### Scenario: Only another Python version present
- **GIVEN** the server only has Python 3.12
- **WHEN** the installer runs
- **THEN** it installs Python 3.14.10 and uses it for the panel

#### Scenario: No Python 3.14 and Python installation disabled
- **GIVEN** the server has no Python 3.14 and the installer is told not to install Python
- **WHEN** the installer runs
- **THEN** it exits with an error saying Python 3.14 is missing and how to install it
- **AND** it does not modify the installed application

### Requirement: Virtual environment matches the Python version
The application's virtual environment SHALL be built with the Python 3.14 in use. If an existing
one was built with another minor version, or is incomplete, the installer SHALL recreate it; the
configuration, data and game servers SHALL NOT be modified by this.

#### Scenario: Virtual environment from another version
- **GIVEN** the existing virtual environment was built with Python 3.12
- **WHEN** the installer runs
- **THEN** the virtual environment is recreated with Python 3.14
- **AND** `config.yaml`, the data folder and the game servers folder are left intact

#### Scenario: Correct virtual environment
- **GIVEN** the existing virtual environment is Python 3.14
- **WHEN** the installer runs
- **THEN** it reuses it without recreating it

#### Scenario: Damaged virtual environment
- **GIVEN** the virtual environment folder exists but its Python executable or its `pyvenv.cfg` is missing, or the Python it was built from no longer exists
- **WHEN** the installer runs
- **THEN** it recreates it

### Requirement: Verified dependency installation
The installer SHALL install exactly the project's locked dependency set, checking the hash of
every package and using prebuilt packages only. If a package does not match, is missing or would
need to be compiled, it SHALL stop with a message that names the package and what to do.

#### Scenario: Intact locked set
- **WHEN** the installer runs with the project's locked dependency file
- **THEN** the virtual environment contains exactly the locked versions

#### Scenario: Hash mismatch
- **GIVEN** a downloaded package does not match its locked hash
- **WHEN** the installer runs
- **THEN** it exits with an error naming the package
- **AND** it does not report the installation as complete

#### Scenario: Dependency file without hashes
- **GIVEN** the dependency file lists a package without its hash (for example it was replaced by an unlocked one)
- **WHEN** the installer runs
- **THEN** it exits with an error naming the package and installs nothing

#### Scenario: Package that would need compiling
- **GIVEN** there is no prebuilt package for the server for a locked dependency
- **WHEN** the installer runs
- **THEN** it exits with an error naming the package instead of trying to compile it

#### Scenario: Failure after stopping the service
- **GIVEN** the panel service was running and the installer stopped it to update
- **WHEN** installing the dependencies fails
- **THEN** the installer tries to start the service again before exiting with an error

### Requirement: Only runtime files in the installed application
The installer SHALL copy into the application folder only the files needed to run the panel. It
SHALL NOT copy tests, specs, assistant skills, analysis, documentation, development tools,
installation scripts, caches or local environments.

#### Scenario: Development folders excluded
- **GIVEN** the source contains `tests/`, `openspec/`, `.agents/`, `.claude/`, `analysis/`, `docs/`, `tools/` and `setup/`
- **WHEN** the installer runs
- **THEN** none of those folders appear in the application folder
- **AND** the code, templates, static files, `manage.py`, `run.py` and the locked dependency file are present

#### Scenario: Development leftovers removed
- **GIVEN** an earlier installation left `openspec/`, `tests/` or `analysis/` in the application folder
- **WHEN** the installer updates it
- **THEN** those folders are removed
- **AND** the virtual environment, `config.yaml` and the deployed version stamp are kept

### Requirement: Configuration preserved on updates
If the application folder already has a `config.yaml`, the installer SHALL keep it and SHALL NOT
overwrite it with the source's. On a fresh installation it SHALL copy the source's.

#### Scenario: Update with existing configuration
- **GIVEN** the installed application has a `config.yaml` with its own `secret_key`
- **WHEN** the installer runs from a source that brings another `config.yaml`
- **THEN** the installed `secret_key` does not change

#### Scenario: Fresh installation
- **GIVEN** the application folder has no `config.yaml`
- **WHEN** the installer runs
- **THEN** the source's `config.yaml` is copied
