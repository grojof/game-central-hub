# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
