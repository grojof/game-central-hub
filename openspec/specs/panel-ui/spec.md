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

### Requirement: One consistent visual design
Every page and fragment of the panel SHALL be built from one shared set of design values (colours,
spacing, type, radii) and components (cards, buttons, badges, form fields, alerts, tabs), in the
dark theme chosen by the owner, with no font files shipped and no assets loaded from the internet.

#### Scenario: Shared components everywhere
- **WHEN** each page is rendered (dashboard, server page with every tab, add server, settings, system, login, password change, error page)
- **THEN** its buttons, badges, cards and fields use the shared component classes, verified by an automated test that finds no hand-styled control outside them

#### Scenario: No external assets
- **WHEN** any page is loaded
- **THEN** every stylesheet, script, font and icon comes from the panel itself

### Requirement: Readable for everyone
Text and controls SHALL meet WCAG 2.2 AA contrast (4.5:1 for text, 3:1 for large text and control
boundaries) against the surfaces they are shown on, every interactive element SHALL show a visible
focus indicator when reached with the keyboard, state SHALL never be conveyed by colour alone, and
animations SHALL stop when the system asks for reduced motion.

#### Scenario: Contrast of the design values
- **WHEN** the automated test computes the contrast of every text and boundary colour pair the design defines
- **THEN** each pair meets its WCAG AA minimum

#### Scenario: Keyboard focus
- **WHEN** the operator moves through the server page with the Tab key
- **THEN** every focused control shows a visible focus ring and the order follows the layout

#### Scenario: Reduced motion
- **GIVEN** a browser that prefers reduced motion
- **WHEN** a page with animated status dots or progress is shown
- **THEN** no element animates

### Requirement: Usable on a phone
Every page SHALL be usable at a 375-pixel-wide screen without horizontal scrolling of the page,
with the navigation reachable from a menu button.

#### Scenario: Phone width
- **WHEN** each page is opened at 375 × 812 pixels
- **THEN** the page does not scroll horizontally and its main actions are visible or reachable from the menu

### Requirement: State shown with the next step
Wherever a server's state is shown, it SHALL be shown with a short phrase and, when the operator
has something to do, what to do next (for example install it, start it, see why it crashed, wait
for the install), in the reader's language and not by colour alone.

#### Scenario: Every state has its phrase
- **WHEN** a server is shown in each of its states (not installed, installing, stopped, starting, running, stopping, crashed)
- **THEN** the badge shows the state's name and the next-step phrase defined for it

#### Scenario: Crashed server
- **GIVEN** a crashed server
- **WHEN** its card or page is shown
- **THEN** the badge says it crashed and points to the reason shown on the server page

### Requirement: Server cards with live figures
The dashboard SHALL show each server as a card with its game, state with next step, how to connect
and, while it runs, the CPU and memory used by its game process. Figures SHALL come only from the
process the panel verified as the game (identity check) and SHALL be absent when it is not running.

#### Scenario: Running server
- **GIVEN** a running server
- **WHEN** the dashboard is shown and refreshed
- **THEN** its card shows the game process's CPU percentage and memory, formatted in the reader's language

#### Scenario: Stopped server
- **GIVEN** a stopped server
- **WHEN** the dashboard is shown
- **THEN** its card shows no CPU or memory figures

### Requirement: Step guide for a new server
Until a server has run once, its page SHALL show the steps install, configure, open ports and
start, each marked done or pending from the server's real state (open ports from the operator's
confirmation, since the panel cannot check the router), with the action for the next pending
step. A game without automatic install or without ports to open SHALL skip those steps.

#### Scenario: New Steam server
- **GIVEN** a server just added for a Steam game
- **WHEN** its page is opened
- **THEN** the guide shows four steps with install as the next one and its button

#### Scenario: Installed server
- **GIVEN** a server whose install succeeded and has never been started
- **WHEN** its page is opened
- **THEN** install is marked done and configure is the next step

#### Scenario: Ports confirmed by the operator
- **GIVEN** an installed and configured Enshrouded server
- **WHEN** the operator marks the ports step as done
- **THEN** the step stays done after a reload and start becomes the next step

#### Scenario: Server that has run
- **GIVEN** a server that has been started at least once
- **WHEN** its page is opened
- **THEN** the guide is not shown

### Requirement: Settings grouped by what they affect
The settings page SHALL group its settings into security, network, SteamCMD, paths, session and
system sections. Every setting that only applies after a restart of the panel SHALL say so next to
it, and the system section SHALL show the free and total space of the drives that hold the games
and the panel's data.

#### Scenario: Restart hint
- **WHEN** the settings page is shown
- **THEN** every path setting and the session settings carry a "applies after a restart" hint

#### Scenario: Disk space
- **WHEN** the system section is shown
- **THEN** it shows the free and total space of the games drive and of the data drive, in the reader's units

### Requirement: The data folder is not changed by accident
Changing the data folder SHALL require the operator to confirm that the database is not moved and
that the panel will start with the database found in the new folder. Without that confirmation
the data folder SHALL stay as it was and the page SHALL say why.

#### Scenario: Data folder changed without confirmation
- **WHEN** the settings are saved with a different data folder and without the confirmation
- **THEN** the response has status 422, the data folder is unchanged and the message explains the confirmation

#### Scenario: Data folder changed with confirmation
- **WHEN** the settings are saved with a different data folder and the confirmation
- **THEN** the new folder is saved and the page says it applies after a restart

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
