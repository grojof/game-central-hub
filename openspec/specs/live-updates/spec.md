# live-updates Specification

## Purpose

Define how the open pages of the panel learn what changes on the servers: state, process figures
and install progress arrive as they change instead of being asked for every few seconds, with a
fallback when the live connection is not available, and without letting open pages hold the
service or outlive the session.

## Requirements

### Requirement: State and progress arrive as they change
While the dashboard or a server page is open, the panel SHALL send it each server's state (with its
next step), the game's CPU and memory figures while it runs, and the progress or result of the
install job, without the page asking for them. A change SHALL appear within 2 seconds whatever
caused it: an action on this page, another browser, the command-line tool or the game ending.

#### Scenario: Started from another browser
- **GIVEN** a server page open in one browser
- **WHEN** the server is started from another browser
- **THEN** within 2 seconds the first page shows the server running and its stop and restart buttons usable, without reloading or polling

#### Scenario: A crash reaches the dashboard
- **GIVEN** the dashboard open with a running server
- **WHEN** the game ends on its own
- **THEN** within 2 seconds its card shows the crashed state with its next step

#### Scenario: Install progress from the command line
- **GIVEN** a server page open
- **WHEN** an install job for that server is started and advances from the command-line tool
- **THEN** the page shows the job's phase and percentage as they change, and its result when it ends

### Requirement: Only changes are sent
A live page SHALL receive a state or progress update only when it differs from the last one it
received. The CPU and memory figures of a running game SHALL be sent at most every 5 seconds.
While nothing changes, only a periodic keep-alive SHALL be sent.

#### Scenario: Nothing changes
- **GIVEN** a server page open on a stopped server
- **WHEN** a minute passes with no change
- **THEN** the page receives no state updates, only keep-alives

#### Scenario: Figures of a running game
- **GIVEN** a server page open on a running server
- **WHEN** 30 seconds pass
- **THEN** the page receives at most 7 figure updates and no repeated state

### Requirement: The pages keep working without the live connection
When the live connection cannot be opened or drops, the page SHALL go on updating by asking at the
previous intervals (5 seconds for state, 2 seconds for an active install), SHALL show a discreet
note that updates are delayed, and SHALL return to live updates by itself when the connection is
possible again. A page SHALL never show a state older than the last one it received.

#### Scenario: Connection refused
- **GIVEN** the panel refuses new live connections (limit reached)
- **WHEN** a server page is opened
- **THEN** it shows the current state, updates it every 5 seconds and shows the delayed-updates note

#### Scenario: Connection back
- **GIVEN** a page that fell back to asking
- **WHEN** a live connection becomes possible again
- **THEN** within a minute the page is live again, stops asking and the note disappears

### Requirement: Live connections need a session and end with it
A live connection SHALL be accepted only with a valid session. It SHALL end when the session
expires or is ended (logout, password changed elsewhere). The page SHALL then take the operator to
the login page, as any other expired request does. A live connection SHALL never send data of a
server that does not exist.

#### Scenario: No session
- **WHEN** a live connection is requested without a valid session
- **THEN** it is refused with status 401 and no event is sent

#### Scenario: Session ends while connected
- **GIVEN** a page with an open live connection
- **WHEN** the session expires or the password is changed from another browser
- **THEN** the connection ends within the keep-alive interval and the page opens the login page

#### Scenario: Unknown server
- **WHEN** a live connection for a server that does not exist is requested
- **THEN** it is refused with status 404

### Requirement: Live connections cannot hold the service
The panel SHALL bound the number of live connections open at once (in total and per browser
session) and SHALL refuse more with status 503, which pages treat as "fall back to asking". Every
open live connection SHALL end when the browser goes away, and all of them SHALL end within a few
seconds when the service stops or restarts, so stopping the service never waits for an open page.

#### Scenario: Too many connections
- **GIVEN** the maximum number of live connections open for one session
- **WHEN** one more is requested
- **THEN** it is refused with status 503 and the earlier ones keep working

#### Scenario: Service stops with pages open
- **GIVEN** pages with open live connections
- **WHEN** the service is stopped
- **THEN** the panel process exits within 10 seconds

#### Scenario: Browser closed
- **WHEN** the browser that opened a live connection is closed
- **THEN** the panel stops sending to it and releases it within the keep-alive interval
