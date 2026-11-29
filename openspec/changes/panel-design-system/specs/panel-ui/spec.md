## ADDED Requirements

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
