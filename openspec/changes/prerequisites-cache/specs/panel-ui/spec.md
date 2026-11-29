# Spec Delta

## ADDED Requirements

### Requirement: The System page shows the game prerequisites
The System page SHALL list each prerequisite that games need, as named in the prerequisites
manifest. For each one it SHALL show whether it is present, which games need it and, when it is
missing, what happens and what the operator can do, in the reader's language and not by colour
alone. Presence SHALL be checked each time the page is opened, with no network access.

#### Scenario: Everything present
- **GIVEN** every prerequisite the manifest names for games is present
- **WHEN** the System page is opened
- **THEN** each one is listed as present

#### Scenario: dsound.dll missing
- **GIVEN** `dsound.dll` is missing from the Windows folder
- **WHEN** the System page is opened
- **THEN** that prerequisite is listed as missing, with the games that need it (Unreal Engine games such as Windrose) and what the operator can do

#### Scenario: Old Visual C++ runtime
- **GIVEN** the installed Visual C++ x64 runtime is older than the pinned version
- **WHEN** the System page is opened
- **THEN** Visual C++ is listed as outdated, with the installed and the required version and that running the installer updates it

#### Scenario: Fixed without reinstalling
- **GIVEN** a prerequisite was listed as missing
- **WHEN** the operator installs it by hand and opens the System page again
- **THEN** it is listed as present

#### Scenario: Both languages
- **WHEN** the System page is opened in English and in Spanish
- **THEN** every prerequisite's name, state and advice is shown in that language
