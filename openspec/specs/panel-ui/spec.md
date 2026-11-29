# panel-ui Specification

## Purpose

Define how the web interface reports the outcome of what the operator does: refusals and failures
shown where they acted, controls usable again after an error, an expired session handled for the
whole page, and the pinned, verified client library the interface is built on.

## Requirements

### Requirement: Refused and failed actions show their reason where the operator acted
When any action started from the panel (server controls, install and cancel, configuration,
backups, mods, SteamCMD install, deleting a server, settings) is refused or fails, the page where
the operator acted SHALL show, without a reload and without navigating away, a message saying what
happened and what to do, announced to screen readers.

#### Scenario: Restore refused while the game runs
- **GIVEN** a running server
- **WHEN** the operator asks to restore one of its backups
- **THEN** the response has status 409 and the page shows that the server must be stopped first, in the operator's language

#### Scenario: Cancel refused
- **GIVEN** an install job owned by `manage.py`
- **WHEN** the operator presses Cancel in the panel
- **THEN** the response has status 409 and the page shows why the panel cannot cancel it

#### Scenario: Delete refused
- **GIVEN** a server with an install job in progress
- **WHEN** the operator confirms deleting it
- **THEN** the response has status 409, the browser stays on the server page and shows the reason

#### Scenario: Invalid configuration value
- **WHEN** the operator saves a server configuration with text in a number field, a required field left empty, or a choice the field does not offer
- **THEN** the response has status 422, nothing is saved (today the value silently falls back to its default) and the page shows which field is wrong and why

#### Scenario: Server that does not exist
- **WHEN** the operator opens or acts on a server id that does not exist
- **THEN** the response has status 404 with a page or message saying the server was not found and a way back to the dashboard

#### Scenario: Network failure
- **GIVEN** the panel service stops answering
- **WHEN** the operator presses an action button
- **THEN** the page shows that the panel could not be reached and to retry

### Requirement: Outcomes use matching status codes
Refused and failed actions SHALL answer with the status code that matches the outcome: 404 for
something that does not exist, 409 for a conflicting state, 422 for invalid input, 429 for too
many attempts and 500 for an unexpected failure. A refusal SHALL NOT answer with status 200.

#### Scenario: Refusal status codes
- **WHEN** each action is refused for each of its known reasons in the automated tests
- **THEN** the status code is the one listed for that kind of reason and the body carries the message

### Requirement: Messages stay until dismissed
A refusal or failure message SHALL stay on the page until the operator dismisses it or starts
another action; a periodic refresh of part of the page SHALL NOT remove it.

#### Scenario: Refusal survives the status refresh
- **GIVEN** a refusal message shown on the server page
- **WHEN** the periodic status refresh runs
- **THEN** the message is still shown

### Requirement: Controls are usable again after an error
Buttons and forms the panel disables while an action is in flight SHALL be enabled again when the
action is refused, fails or cannot reach the panel, according to the server's current state.

#### Scenario: Start refused
- **GIVEN** a server whose start is refused
- **WHEN** the refusal arrives
- **THEN** the buttons allowed in the server's current state are enabled again without reloading

#### Scenario: Install request fails
- **WHEN** the install request answers with an error
- **THEN** Start, Stop, Restart and Install are enabled again according to the server's state

### Requirement: Unexpected errors are reported and logged
An unexpected failure while handling a request SHALL answer with status 500 and a message saying
that an unexpected error happened and that the panel log has the details, in the operator's
language, without exposing a stack trace to the browser. The full error SHALL be written to the
panel log with its timestamp.

#### Scenario: Unexpected exception
- **GIVEN** a route that raises an unexpected exception
- **WHEN** the operator triggers it from the panel
- **THEN** the response has status 500, the page shows the generic message, the body contains no traceback, and the panel log has the exception

### Requirement: An expired session takes the whole page to the login page
When the session has expired or is invalid, a request made by the page in the background (a
periodic refresh, a partial update or an action) SHALL make the browser open the login page as a
whole page, and SHALL NOT place the login page inside part of the page. After logging in again,
the operator SHALL return to the page they were on. A full page request SHALL be redirected to the
login page as before.

#### Scenario: Expired session during the status refresh
- **GIVEN** an open dashboard whose session expired
- **WHEN** the periodic status refresh runs
- **THEN** the browser shows the login page as a whole page, not inside the status badges

#### Scenario: Expired session during an action
- **GIVEN** a server page whose session expired
- **WHEN** the operator presses Start
- **THEN** the browser shows the login page and the game is not started

#### Scenario: Back to the same page
- **GIVEN** the login page opened from an expired session on a server page
- **WHEN** the operator logs in
- **THEN** they are back on that server page

#### Scenario: Return address stays inside the panel
- **WHEN** the login page is opened with a return address that points outside the panel
- **THEN** after logging in the operator lands on the dashboard

### Requirement: The client library is pinned and verified
The interface's client library SHALL be a vendored file of a pinned released version, the newest
of its major version line that has been public for at least 14 days when it is pinned, and its
SHA-256 SHALL match the one published for that release. The version and hash SHALL be recorded in
the repository and checked by the test suite.

#### Scenario: Vendored file changed
- **GIVEN** the vendored client library file differs from the pinned version's published hash
- **WHEN** the test suite runs
- **THEN** it fails naming the file and the expected version
