# panel-updates Specification

## Purpose

Define how a version of the panel is published, how an installation knows its own version and
learns that a newer one exists, and how an operator updates it from the panel safely: verified,
backed up, and put back as it was if the update fails.

## Requirements

### Requirement: A version is published from a tag
Pushing a tag `vX.Y.Z` on a commit of `main` SHALL publish a release of that version with one
package, `game-central-hub-X.Y.Z.zip`, and the CHANGELOG section of that version as its notes. A tag
that is not `vX.Y.Z`, not on `main`, or has no CHANGELOG section SHALL publish nothing and SHALL
fail with the reason.

#### Scenario: Publish a version
- **GIVEN** a CHANGELOG with a section for 1.2.0 and a commit on `main`
- **WHEN** the tag `v1.2.0` is pushed on that commit
- **THEN** a release v1.2.0 exists with `game-central-hub-1.2.0.zip`, whose `VERSION` says `1.2.0`, and its notes are that CHANGELOG section

#### Scenario: Version missing from the CHANGELOG
- **WHEN** the tag `v1.2.1` is pushed and the CHANGELOG has no 1.2.1 section
- **THEN** no release is created and the workflow says the CHANGELOG section is missing

### Requirement: The release package holds only the panel
The package SHALL contain what an installation needs, including `setup\` and a `VERSION` file with
`X.Y.Z`. It SHALL contain no configuration, tests, development files or third-party binaries, by
the same rules as the deploy package.

#### Scenario: Nothing that is not part of the panel
- **WHEN** the package of a version is built
- **THEN** it has no `config.yaml`, `tests`, `openspec`, `.github`, `docs` or third-party executable or installer

### Requirement: The panel shows its version
The System page SHALL show the installed version. An installation made from a published package SHALL
show its `X.Y.Z`. One made any other way SHALL show that it is a development build, with its deploy
stamp when there is one.

#### Scenario: Installed from a release
- **GIVEN** an installation from `game-central-hub-1.2.0.zip`
- **WHEN** the System page is shown
- **THEN** it says version 1.2.0

#### Scenario: Installed from a checkout
- **GIVEN** an installation made by `deploy.bat` from a git checkout
- **WHEN** the System page is shown
- **THEN** it says development build and the deploy stamp

### Requirement: The panel checks for a newer version
The panel SHALL ask GitHub for the latest published release of this project once a day while the
daily check is on (on by default), and when the operator presses Check now. With the daily check
off, it SHALL ask only when Check now is pressed. The request SHALL carry nothing that identifies the
installation beyond what any HTTPS request does.

#### Scenario: Daily check off
- **GIVEN** the operator turned the daily check off
- **WHEN** a day passes
- **THEN** the panel makes no request

### Requirement: A newer version is announced
If the latest release is newer than the installed version, or the installation is a development
build, every panel page SHALL show a notice naming that version and linking to the System page, which
SHALL show the version, its notes, the time of the last check and an Update button. A failed check
SHALL be shown on the System page with its reason, and SHALL NOT show a notice.

#### Scenario: Newer version published
- **GIVEN** the panel is 1.2.0 and the latest release is 1.3.0
- **WHEN** the daily check runs
- **THEN** every page shows a notice that 1.3.0 is available, and the System page shows its notes and an Update button

#### Scenario: Up to date
- **GIVEN** the panel is 1.3.0 and the latest release is 1.3.0
- **WHEN** the operator presses Check now
- **THEN** the System page says it is up to date, with the time of the check, and no notice is shown

#### Scenario: GitHub not reachable
- **WHEN** a check cannot reach GitHub
- **THEN** the System page says the check failed and why, no notice is shown, and nothing else changes

### Requirement: Updating is refused when it is not safe
The panel SHALL refuse to start an update, saying why, and SHALL change nothing, when:
- an install, update or repair job of any server is queued or running;
- another update is in progress;
- there is no newer release.

#### Scenario: Install running
- **GIVEN** an install job is running on a server
- **WHEN** the operator presses Update
- **THEN** the update does not start and the page says to wait for the install

#### Scenario: Pressed twice
- **GIVEN** an update in progress
- **WHEN** Update is pressed again, from this or another browser
- **THEN** the second one is refused

### Requirement: Only a verified package is installed
Before changing anything, the panel SHALL download the release package and SHALL refuse it if its
SHA256 does not match the digest GitHub publishes for it, if it is larger than the published size,
if any of its entries would be written outside the folder it is unpacked to, or if it does not hold
the updater and a `VERSION` naming the release. A refused package SHALL be deleted. The installation
SHALL be left untouched and the reason shown.

#### Scenario: Package altered
- **GIVEN** a downloaded package whose SHA256 differs from the published digest
- **WHEN** the update is verified
- **THEN** it stops, the package is deleted, the panel keeps running the current version, and the page says the package did not match

#### Scenario: Entry outside the folder
- **WHEN** a package holds an entry named `..\..\Windows\evil.dll`
- **THEN** the update stops before anything is unpacked outside its folder

### Requirement: An update is backed up and runs outside the panel
Before the update, the panel SHALL save a copy of `app` and `data` in the same place and format as
`deploy.bat`, so the deploy tool's rollback lists it. The update SHALL then run, outside the panel's
service, the installer of the new version, which stops the panel, replaces it and starts it again.
Configuration, data, game servers and their saves SHALL be kept, and running games SHALL keep
running.

#### Scenario: Successful update
- **GIVEN** the panel is 1.2.0 with a game running
- **WHEN** the operator updates to 1.3.0
- **THEN** the panel comes back as 1.3.0 with the same settings, servers and users, the game kept running, and a copy of 1.2.0 is in the deploy backups

### Requirement: A failed update is put back
If the new version's installer fails, or the panel does not answer within 2 minutes after it, the
updater SHALL:
- put back the files of `app` from the copy made before the update, and start the panel again;
- if the panel still does not answer, also put back the database from that copy and start the panel
  once more;
- record that the update failed and why.

#### Scenario: Installer fails
- **GIVEN** an update whose installer fails halfway
- **WHEN** the update runs
- **THEN** the previous version's files are put back, the panel runs again as 1.2.0, and the System page says the update failed, why, and where its log is

#### Scenario: New version does not start
- **GIVEN** an update whose installer succeeds but whose panel does not answer
- **WHEN** the update runs
- **THEN** after 2 minutes the previous version's files are put back, the panel answers again, and the result says the new version did not answer

#### Scenario: Previous version needs its database back
- **GIVEN** a failed update after which the previous version does not answer with the database the new version left
- **WHEN** the updater has put the previous files back
- **THEN** it also puts back the database from the copy made before the update, the panel answers, and the result says the database was restored too

### Requirement: The operator sees the update through
After Update is confirmed, the page SHALL say that the panel is updating and will restart. It SHALL
keep waiting while the panel is down and SHALL go back to the System page when the panel answers
again. The System page SHALL then show the result of the last update: the version it went to, or
that it failed and the previous version was restored, with its time and the path of its log, in the
reader's language.

#### Scenario: Waiting for the restart
- **WHEN** the operator confirms an update
- **THEN** the page shows that the panel is updating, keeps waiting while the panel is unreachable, and shows the System page with the result once it is back

### Requirement: An update never goes back to an older database
Before changing anything, the panel SHALL compare the newest database revision a downloaded package
carries with the revision of the installed database, and SHALL refuse a package whose revision is
older, saying that it would go back to an older database. A package whose revisions cannot be read
SHALL be refused as incomplete. The installation SHALL be left untouched.

#### Scenario: Older than the installation
- **GIVEN** a development build whose database is at revision 0007, offered release 1.0.0 whose newest revision is 0006
- **WHEN** the operator presses Update
- **THEN** the update stops before anything changes, and the page says that version would go back to an older database

#### Scenario: Same database
- **GIVEN** an installation at revision 0007 and a newer release whose newest revision is 0007
- **WHEN** the operator presses Update
- **THEN** the update goes ahead
