# panel-installer Specification

## Purpose

Define how `setup-server.ps1` installs or updates the panel on the server: the private Python
runtime it builds and when it rebuilds it, how it installs verified dependencies, which system
prerequisites it installs or only reports, which files it copies and how it protects the
installation folder.

## Requirements

### Requirement: Verified dependency installation
The installer SHALL install into the private runtime exactly the project's locked dependency set,
from Python packages verified against the hashes in the lock, using prebuilt packages only. If a
package does not match, is missing or would need to be compiled, it SHALL stop with a message that
names the package and what to do.

#### Scenario: Intact locked set
- **WHEN** the installer runs with the project's locked dependency file
- **THEN** the private runtime contains exactly the locked versions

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
- **WHEN** a later step of the installation fails
- **THEN** the installer puts the previous runtime back and tries to start the service again before exiting with an error

### Requirement: Only runtime files in the installed application
The installer SHALL copy into the application folder only the files needed to run the panel. It
SHALL NOT copy tests, specs, assistant skills, analysis, documentation, development tools,
installation scripts, caches or local environments. After a successful installation it SHALL
remove the virtual environment that earlier versions created in the application folder.

#### Scenario: Development folders excluded
- **GIVEN** the source contains `tests/`, `openspec/`, `.agents/`, `.claude/`, `analysis/`, `docs/`, `tools/` and `setup/`
- **WHEN** the installer runs
- **THEN** none of those folders appear in the application folder
- **AND** the code, templates, static files, `manage.py`, `run.py`, the prerequisites manifest and the locked dependency file are present

#### Scenario: Development leftovers removed
- **GIVEN** an earlier installation left `openspec/`, `tests/` or `analysis/` in the application folder
- **WHEN** the installer updates it
- **THEN** those folders are removed
- **AND** `config.yaml` and the deployed version stamp are kept

#### Scenario: Old virtual environment removed
- **GIVEN** an earlier installation left `.venv` in the application folder
- **WHEN** the installer updates it successfully
- **THEN** `.venv` is removed

#### Scenario: Old virtual environment kept on failure
- **GIVEN** an earlier installation left `.venv` in the application folder
- **WHEN** the update fails
- **THEN** `.venv` is still there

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

### Requirement: Private Python runtime
The installer SHALL run the panel with its own private CPython 3.14 runtime, built from the
embeddable distribution pinned in the prerequisites manifest (3.14.10) and kept in the
installation folder. It SHALL NOT install a system-wide Python, and SHALL NOT use a Python found on
the server, whatever its version.

#### Scenario: Server without Python
- **GIVEN** the server has no Python installed
- **WHEN** the installer runs
- **THEN** the panel runs with the private Python 3.14.10 runtime and no Python is installed system-wide

#### Scenario: Python 3.14 already installed
- **GIVEN** the server has a system Python 3.14.x on the PATH
- **WHEN** the installer runs
- **THEN** the panel still runs with the private runtime, and the system Python is neither used nor changed

#### Scenario: Update from a version that used the system Python
- **GIVEN** an installation whose service ran the panel from `app\.venv` built with a system Python
- **WHEN** the installer updates it
- **THEN** the service runs the panel from the private runtime
- **AND** the summary says the system Python is no longer used by the panel and is not removed by the installer

### Requirement: The runtime matches the pinned Python and lock
The installer SHALL reuse the existing private runtime only when it is intact and was built from
the pinned Python and the current dependency lock. Otherwise it SHALL build a new runtime next to
the current one while the panel keeps running, and SHALL replace the current one only once the new
one is complete. The configuration, data and game servers SHALL NOT be modified by this.

#### Scenario: Nothing changed
- **GIVEN** the private runtime was built from the pinned Python and the current lock
- **WHEN** the installer runs
- **THEN** it reuses the runtime without rebuilding it

#### Scenario: Lock changed
- **GIVEN** the dependency lock now pins a different version of a package
- **WHEN** the installer runs
- **THEN** a new runtime with the new set is built and replaces the old one
- **AND** `config.yaml`, the data folder and the game servers folder are left intact

#### Scenario: Damaged runtime
- **GIVEN** the runtime folder exists but its Python executable or its build record is missing
- **WHEN** the installer runs
- **THEN** it builds the runtime again

#### Scenario: Building the new runtime fails
- **GIVEN** the panel service is running with the current runtime
- **WHEN** building the new runtime fails
- **THEN** the installer exits with an error that says what failed
- **AND** the current runtime and the running service are unchanged

### Requirement: Visual C++ runtime by version
The installer SHALL read the version of the installed Visual C++ 2015-2022 x64 runtime from
Windows, and SHALL install the pinned version only when none is installed or the installed one is
older. An installed newer version SHALL count as present.

#### Scenario: Same or newer version installed
- **GIVEN** the installed Visual C++ x64 runtime is the pinned version or newer
- **WHEN** the installer runs
- **THEN** it does not obtain or run the Visual C++ installer

#### Scenario: Older version installed
- **GIVEN** the installed Visual C++ x64 runtime is older than the pinned version
- **WHEN** the installer runs
- **THEN** it installs the pinned version

#### Scenario: Restart requested
- **WHEN** the Visual C++ installer reports that Windows must restart to finish
- **THEN** the installer continues and the summary says to restart Windows before starting games

#### Scenario: Visual C++ installer fails
- **WHEN** the Visual C++ installer ends with an error code
- **THEN** the installer reports the code and that games may not start, and continues with the rest of the installation

### Requirement: Game DLLs are checked, never copied
The installer SHALL NOT copy operating system files into the Windows folder. After installing the
Windows components and the DirectX runtime, it SHALL check the files that games need. For each one
still missing, it SHALL say which games may not start and what the operator can do.

#### Scenario: dsound.dll missing on Server Core
- **GIVEN** a Server Core installation where `dsound.dll` is still missing after the Windows components are installed
- **WHEN** the installer finishes
- **THEN** the summary says that Unreal Engine games such as Windrose may not start, and what the operator can do
- **AND** no `dsound.dll` was copied into the Windows folder

#### Scenario: Copy left by an earlier installer
- **GIVEN** an earlier installer copied `dsound.dll` into the Windows folder
- **WHEN** the installer runs
- **THEN** it leaves that file as it is

#### Scenario: Everything present
- **GIVEN** every file games need is present
- **WHEN** the installer finishes
- **THEN** the summary reports the game prerequisites as complete

### Requirement: WinSW is pinned and verified
The service wrapper SHALL be the WinSW version pinned in the manifest, verified by its hash. A
copy already on the server, as the wrapper or as the service executable, that does not match
SHALL be replaced.

#### Scenario: Old or unknown wrapper on the server
- **GIVEN** the server has a WinSW copy that does not match the pinned hash
- **WHEN** the installer runs
- **THEN** the service is installed with the pinned, verified WinSW

#### Scenario: Wrapper already correct
- **GIVEN** the server's WinSW copy matches the pinned hash
- **WHEN** the installer runs
- **THEN** WinSW is not downloaded

### Requirement: Only administrators can change the installation
The installer SHALL set the permissions of the installation folder so that only the built-in
Administrators group and SYSTEM have access, with full control, inherited by everything inside it.
Permissions inherited from the parent folder SHALL be removed. The groups SHALL be identified
independently of the Windows display language.

#### Scenario: Fresh installation
- **WHEN** the installer creates the installation folder
- **THEN** its permissions list only Administrators and SYSTEM, with full control inherited by its contents, and nothing inherited from the parent

#### Scenario: Existing installation with inherited permissions
- **GIVEN** an installation folder that grants modify access to Authenticated Users through inheritance from `C:\`
- **WHEN** the installer updates it
- **THEN** Authenticated Users and Users no longer have any access to it or to its contents

#### Scenario: Windows in another language
- **GIVEN** a Windows in Spanish, where the group is called "Administradores"
- **WHEN** the installer sets the permissions
- **THEN** they are set without error, for the same groups

#### Scenario: Installation folder that is not dedicated to the panel
- **GIVEN** the installation folder given to the installer is a drive root or a Windows, program or user profile folder
- **WHEN** the installer runs
- **THEN** it exits with an error saying the installation needs a folder of its own, before changing any permissions or files

### Requirement: Old per-game firewall rules removed
The installer SHALL remove the firewall rules that earlier versions of the Enshrouded driver
created (named `GameHub Enshrouded UDP <port>`, open to any program), because the panel now keeps
its own per-server rules. It SHALL NOT remove any other rule.

#### Scenario: Update over a server with an old rule
- **GIVEN** a server with the rules `GameHub Enshrouded UDP 15637` and `GameHub Enshrouded UDP 17061`
- **WHEN** the installer runs
- **THEN** both rules are gone and the panel's own rule and every other rule are unchanged

#### Scenario: No old rule
- **GIVEN** a server without such rules
- **WHEN** the installer runs
- **THEN** it reports nothing about them and goes on
