# deploy-tool Specification

## Purpose

Define how the deploy tool (`deploy.ps1` and its server-side CLI `manage.py`) prepares and sends
the panel to a server, either locally or remotely over WinRM.

## Requirements

### Requirement: Package contains only what is needed
The package the tool sends to the server SHALL contain only what the installer needs to install
and run the panel: the application code, its templates and static files, `manage.py`, `run.py`,
the locked dependency file, the prerequisites manifest and the `setup/` folder. It SHALL NOT
include tests, specs, assistant skills, analysis, documentation, development tools, caches or
local environments.

#### Scenario: Package contents
- **GIVEN** the project contains `tests/`, `openspec/`, `.agents/`, `.claude/`, `analysis/`, `docs/`, `tools/` and a local virtual environment
- **WHEN** the tool builds the package
- **THEN** the package has no entry under any of those folders
- **AND** it contains `main.py`, `manage.py`, `run.py`, the locked dependency file, the prerequisites manifest and `setup/setup-server.ps1`

#### Scenario: Update without configuration
- **GIVEN** the server already has `config.yaml`
- **WHEN** the tool builds the package for an update
- **THEN** the package does not contain `config.yaml`

### Requirement: Same exclusions as the installer
The deploy tool and the installer SHALL take the exclusion list from one versioned source, so
what the package leaves out and what the installer does not copy cannot diverge. The only allowed
difference is that the package does include `setup/`, which the installer needs to run.

#### Scenario: New exclusion
- **GIVEN** a folder is added to the shared exclusion list
- **WHEN** the tool builds a package and the installer copies the application
- **THEN** that folder is missing both from the package and from the installed application

### Requirement: Prerequisites travel in the package only when chosen
The package SHALL contain prerequisites and Python packages only when the operator chooses to
include them, and then only files from the project's cache that match the manifest or the
dependency lock. Files left in the old `setup/redist/` folder SHALL never be included.

#### Scenario: Prerequisites not requested
- **GIVEN** the project's cache holds verified prerequisites
- **WHEN** the tool builds a package without including the prerequisites
- **THEN** the package contains no prerequisite and no Python package

#### Scenario: Files left in the old redist folder
- **GIVEN** the project has files in `setup/redist/` from an earlier version
- **WHEN** the tool builds the package
- **THEN** the package contains nothing from `setup/redist/`

### Requirement: Administration commands use the panel's runtime
The deploy tool SHALL run `manage.py` on the server with the panel's private Python runtime. On a
server not yet updated to it, the tool SHALL use the virtual environment that server's panel still
runs from. If neither exists, it SHALL say the panel is not installed and run nothing.

#### Scenario: Running a command after the update
- **GIVEN** a server updated to the private runtime
- **WHEN** the operator runs an administration command from the deploy tool
- **THEN** the command runs with the private runtime

#### Scenario: Server still on the old layout
- **GIVEN** a server whose panel still runs from `app\.venv`
- **WHEN** the deploy tool reads its state before updating it
- **THEN** the command runs with `app\.venv`

#### Scenario: Panel not installed
- **GIVEN** a server with neither the private runtime nor `app\.venv`
- **WHEN** the operator runs an administration command from the deploy tool
- **THEN** the tool says the panel is not installed and to install it first, and runs nothing

### Requirement: Updating says running games keep running
When the deploy tool updates a panel while game servers are running, it SHALL say that they keep
running while the panel restarts. It SHALL NOT tell the operator to stop them first.

#### Scenario: Update with a game running
- **GIVEN** a server with a game running
- **WHEN** the operator chooses to update the panel
- **THEN** the tool lists the running games and says they keep running while the panel restarts
