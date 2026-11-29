# server-console Specification

## Purpose

Define how the operator reads a server's output from the panel: a console that follows the output
live only while asked to, reading as little as possible, from the game's own log or from the
console output the panel captures, and downloading those logs and the run and job logs as files.

## Requirements

### Requirement: The console is live only on request
The console SHALL show new output as it is written only after the operator presses **Live**. While
live, it SHALL pause by itself when the browser tab is hidden, after 10 minutes without any
activity on the page, and when the operator leaves the page. It SHALL say that it is paused and
that **Live** resumes it. While no console is live for a server, the panel SHALL not read that
server's output files for the console.

#### Scenario: Going live
- **GIVEN** a running server whose output receives new lines
- **WHEN** the operator presses **Live**
- **THEN** the console shows the last lines and then each new line within 2 seconds of it being written

#### Scenario: Tab hidden
- **GIVEN** a live console
- **WHEN** the browser tab is hidden
- **THEN** the console pauses, says so, and the panel stops reading the file within 2 seconds; when the operator comes back and presses **Live**, it continues from the latest lines

#### Scenario: Nobody watching
- **GIVEN** a server page open with the console not live
- **WHEN** the game writes to its log for a minute
- **THEN** the panel opens no output file of that server for the console during that minute

#### Scenario: Idle page
- **GIVEN** a live console and no keyboard, mouse or touch activity on the page
- **WHEN** 10 minutes pass
- **THEN** the console pauses and says why

### Requirement: The console reads only what it needs
Showing the last lines of an output SHALL read from the end of the file, never the whole file, and
following it SHALL read only the bytes added since the last read. Each read SHALL be bounded, and
the page SHALL keep at most a bounded number of lines, dropping the oldest.

#### Scenario: Large log
- **GIVEN** a game log of 500 MB
- **WHEN** the operator loads the last 500 lines or presses **Live**
- **THEN** the lines appear within 2 seconds and the panel reads at most a few hundred kilobytes of the file

### Requirement: The console copes with any output
When more is written at once than one read takes, the console SHALL catch up over the following
reads, or skip ahead and say how much it skipped. A file that is replaced or emptied SHALL be
followed from its start. A line longer than the limit SHALL be cut and marked as cut. Bytes that
are not valid text SHALL be shown as replacement characters and never stop the console.

#### Scenario: Log rotated
- **GIVEN** a live console on a game log
- **WHEN** the game replaces the file with a new, shorter one
- **THEN** the console continues with the new file's lines from its first line

#### Scenario: Burst of output
- **GIVEN** a live console
- **WHEN** the game writes more in one second than the console reads at once
- **THEN** the console either shows every line over the next reads or marks the gap, and the page never holds more than its line limit

#### Scenario: Binary garbage
- **WHEN** the followed file contains bytes that are not valid text
- **THEN** they are shown as replacement characters and the console keeps following

### Requirement: Two sources of output
The console SHALL offer the game's own log file when the game declares one, and the console output
that the panel captures for every run. It SHALL start with the game log when there is one,
otherwise with the console output. A source that does not exist yet SHALL be shown as a message
saying when it appears, not as an error or an empty console.

#### Scenario: Generic server
- **GIVEN** a generic server that has run
- **WHEN** its page is opened
- **THEN** the console offers its console output and can show and follow it

#### Scenario: No output yet
- **GIVEN** a server that has never run
- **WHEN** the operator loads or follows a source
- **THEN** the console says the output appears after the first start

### Requirement: Logs can be downloaded
The operator SHALL be able to download the game log, the captured console output of the last run,
the last run log and each job log as files. Each file SHALL be named after the server, the source
and its date, contain the file as it is on disk, and be sent without loading it whole in memory.

#### Scenario: Download the game log
- **GIVEN** a server whose game log exists
- **WHEN** the operator presses the download button for it
- **THEN** the browser saves a file named after the server, "game-log" and the date, with the same bytes as the file on disk

#### Scenario: Download a job log
- **GIVEN** a finished install job with a log
- **WHEN** the operator downloads it
- **THEN** the browser saves the job's log file

### Requirement: Downloads send only the panel's own logs
The panel SHALL send only files from the places it keeps them for that server: the game log the
driver declares, and the panel's run and job folders. A log that does not exist SHALL be answered
with a message saying it does not exist yet and when it appears.

#### Scenario: Missing log
- **WHEN** the operator downloads the console output of a server that has never run
- **THEN** the answer has status 404 and says the output appears after the first start

#### Scenario: Another server's job
- **WHEN** a job log is requested through a server the job does not belong to
- **THEN** the answer has status 404 and no file is sent
