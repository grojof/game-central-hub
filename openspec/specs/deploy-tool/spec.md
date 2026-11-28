# deploy-tool Specification

## Purpose

Define how the deploy tool (`deploy.ps1` and its server-side CLI `manage.py`) prepares and sends
the panel to a server, either locally or remotely over WinRM.

## Requirements

### Requirement: Package contains only what is needed
The package the tool sends to the server SHALL contain only what the installer needs to install
and run the panel: the application code, its templates and static files, `manage.py`, `run.py`,
the locked dependency file and the `setup/` folder. It SHALL NOT include tests, specs, assistant
skills, analysis, documentation, development tools, caches or local environments.

#### Scenario: Package contents
- **GIVEN** the project contains `tests/`, `openspec/`, `.agents/`, `.claude/`, `analysis/`, `docs/`, `tools/` and a local virtual environment
- **WHEN** the tool builds the package
- **THEN** the package has no entry under any of those folders
- **AND** it contains `main.py`, `manage.py`, `run.py`, the locked dependency file and `setup/setup-server.ps1`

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
