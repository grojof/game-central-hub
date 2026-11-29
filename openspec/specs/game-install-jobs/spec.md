# game-install-jobs Specification

## Purpose

Define how game servers are installed and updated with SteamCMD as recorded jobs: one at a time
per server, verified against what is really on disk, with plain-language results, retries for
transient failures and a persistent log, whether started from the panel or from `manage.py`.

## Requirements

### Requirement: Installs and updates are recorded jobs
Every install or update SHALL be recorded as a job with its server, kind (install, update or
repair), status (queued, running, succeeded, failed, cancelled or interrupted), start and end
times, progress and a result message. The record SHALL persist across panel restarts and be
readable by the panel and by `manage.py`.

#### Scenario: Job outcome survives a panel restart
- **GIVEN** an install job for a server has finished as succeeded
- **WHEN** the panel is restarted and the server page is opened
- **THEN** the panel shows that the last install succeeded, when it ended and its result message

#### Scenario: Progress is visible while downloading
- **GIVEN** an install job is running and SteamCMD reports download progress
- **WHEN** the server's job status is requested
- **THEN** it reports the job as running with the latest progress percentage

### Requirement: One active job per server
At most one job SHALL be queued or running per server at any time, for the panel and `manage.py`
together. A request for another job on a server with an active job SHALL be refused with a
message naming the active job, and SHALL NOT start SteamCMD.

#### Scenario: Second install from the panel
- **GIVEN** an install job is running for a server
- **WHEN** another install or update is requested for the same server from the panel
- **THEN** the request is refused, saying an install is already in progress
- **AND** only one SteamCMD session runs for that server

#### Scenario: Install from manage.py while the panel installs
- **GIVEN** an install job started from the panel is running for a server
- **WHEN** `manage.py install-game` is run for the same server
- **THEN** it exits with a non-zero code and a message saying an install is already in progress, without starting SteamCMD

#### Scenario: Other servers are not blocked
- **GIVEN** an install job is running for one server
- **WHEN** an install is requested for a different server
- **THEN** that install starts

### Requirement: Actions refused while a job is active
While a server has an active job, starting, restarting, backing up, restoring or deleting that
server SHALL be refused by the panel and by `manage.py`, with a message saying what is in progress
and that the action can be retried when it ends. The refusal SHALL NOT depend on the browser.

#### Scenario: Start during an install
- **GIVEN** an install job is running for a server
- **WHEN** a start request for that server reaches the panel, even from a page loaded before the install began
- **THEN** the game is not started and the response says the install must finish first

#### Scenario: Restore during an install
- **GIVEN** an install job is running for a server
- **WHEN** a restore of a backup into that server is requested
- **THEN** nothing is restored and the response says the install must finish first

#### Scenario: Delete during an install
- **GIVEN** an install job is running for a server
- **WHEN** deleting that server is requested
- **THEN** the server and its files are kept and the response says the install must finish first

### Requirement: Installs are verified on disk
An install, update or repair SHALL succeed only when SteamCMD reports the app as fully installed
or already up to date, the app's manifest in the install folder reports it as fully installed,
and the game's declared server executable exists. SteamCMD's exit code alone SHALL NOT make a job
succeed or fail.

#### Scenario: SteamCMD exits with 0 without downloading
- **GIVEN** SteamCMD exits with code 0 but its output has no success line for the app and the install folder has no complete manifest
- **WHEN** the install job ends
- **THEN** the job fails with a message saying the game was not downloaded and that the install can be retried

#### Scenario: Complete install
- **GIVEN** SteamCMD reports the app fully installed, the manifest reports it fully installed and the server executable exists
- **WHEN** the install job ends
- **THEN** the job succeeds and the server becomes stopped and ready to start

#### Scenario: Executable missing after a reported success
- **GIVEN** SteamCMD reports success and the manifest is complete but the declared server executable is not in the install folder
- **WHEN** the install job ends
- **THEN** the job fails, naming the missing executable

#### Scenario: Server already up to date
- **GIVEN** the game is already installed and current
- **WHEN** an update job runs
- **THEN** the job succeeds with a message saying the game was already up to date

### Requirement: SteamCMD self-update completes first
Before downloading a game, the job SHALL let SteamCMD finish updating itself, so that a SteamCMD
relaunch during its self-update cannot end the job before the download starts.

#### Scenario: Fresh SteamCMD updates itself
- **GIVEN** SteamCMD has just been installed and updates itself on its first run
- **WHEN** an install job runs
- **THEN** the game download starts only after SteamCMD has finished updating
- **AND** the job's result reflects the download, not the self-update

### Requirement: Full validation only when needed
A first install and an explicit repair SHALL ask SteamCMD to validate every file; an update of an
already installed game SHALL NOT, so that it does not overwrite the game's own configuration files
or take the time of a full validation.

#### Scenario: Update does not validate
- **GIVEN** a game that is already installed
- **WHEN** an update job runs
- **THEN** SteamCMD is not asked to validate the files

#### Scenario: Repair validates
- **WHEN** a repair job runs
- **THEN** SteamCMD is asked to validate every file

### Requirement: Known failures are explained
When SteamCMD reports a known failure, the job SHALL fail with a message saying what happened
and what to do. Failures that are not recognised SHALL fail with a generic
message and the last lines of SteamCMD's output. Only failures whose text has been recorded from
real SteamCMD output SHALL be recognised.

#### Scenario: Game needs a Steam account
- **GIVEN** the app cannot be downloaded with the anonymous account
- **WHEN** the install job ends
- **THEN** the job fails saying the game requires a Steam account that owns it, which the panel does not support yet

#### Scenario: Unrecognised failure
- **GIVEN** SteamCMD fails with output the panel does not recognise
- **WHEN** the install job ends
- **THEN** the job fails with a generic message and the last lines of SteamCMD's output

### Requirement: Transient failures are retried
A job that fails in a way recorded as transient (for example a SteamCMD session that ends before
reporting a result) SHALL be retried automatically, at most three attempts in total, waiting
longer before each retry. Known permanent failures SHALL NOT be retried.

#### Scenario: Session cut off once
- **GIVEN** the first SteamCMD session ends without reporting a result and the second one completes the install
- **WHEN** the install job runs
- **THEN** the job succeeds and its log shows the retry

#### Scenario: Permanent failure is not retried
- **GIVEN** SteamCMD reports that the app needs a Steam account
- **WHEN** the install job runs
- **THEN** SteamCMD is run only once and the job fails

#### Scenario: Retries exhausted
- **GIVEN** every attempt ends without a result
- **WHEN** the third attempt ends
- **THEN** the job fails saying it was tried three times, with the last lines of output

### Requirement: Stalled jobs end
A job whose SteamCMD session shows no sign of work for 20 minutes (no output, no new entry for the
app in SteamCMD's own log and no growth of the install folder) SHALL be stopped, killing SteamCMD
and any process it started, and SHALL fail saying it stalled and can be retried.

#### Scenario: Long silent download is not a stall
- **GIVEN** SteamCMD prints nothing until it exits, but its own log or the install folder keep changing
- **WHEN** the download takes longer than 20 minutes
- **THEN** the job keeps running and is not stopped

#### Scenario: SteamCMD hangs
- **GIVEN** SteamCMD stops working during an install (no output, no log entry, no folder growth)
- **WHEN** 20 minutes pass that way
- **THEN** SteamCMD and its child processes are no longer running
- **AND** the job fails saying it stalled

### Requirement: Jobs can be cancelled
A queued or running job SHALL be cancellable from the panel. Cancelling SHALL stop SteamCMD and
any process it started and mark the job cancelled; the server SHALL then show as not installed or
stopped depending on whether a complete install was already present.

#### Scenario: Cancel a running install
- **GIVEN** an install job is running
- **WHEN** the operator cancels it
- **THEN** SteamCMD is no longer running, the job is cancelled and a new job can be started for that server

### Requirement: Every job has a persistent log
Every job SHALL write a log file under the panel's data folder, one timestamped line per output
line, including retries, the final verification and the result. The log SHALL be available after
the job ends and after a panel restart, and logs older than the retention limit SHALL be deleted.

#### Scenario: Log after a failed install
- **GIVEN** an install job failed
- **WHEN** the operator opens that job's log after restarting the panel
- **THEN** it shows every SteamCMD line with its time and the reason the job failed

#### Scenario: Old logs are removed
- **GIVEN** job logs older than the retention limit exist
- **WHEN** the panel starts
- **THEN** those logs are deleted and newer ones are kept

### Requirement: Interrupted jobs are recorded
If the process that runs a job (the panel or `manage.py`) ends while the job is active, the job
SHALL be marked interrupted when the panel next starts, and any SteamCMD process it left running
for that server SHALL be stopped. A job whose owner process is still running SHALL NOT be marked
interrupted.

#### Scenario: Panel restarted during an install
- **GIVEN** an install job started from the panel was running when the panel stopped
- **WHEN** the panel starts again
- **THEN** the job is shown as interrupted, no SteamCMD process for that server remains, and a new install can be started

#### Scenario: Install from manage.py still running
- **GIVEN** an install job started by a `manage.py` process that is still running
- **WHEN** the panel starts
- **THEN** the job stays running and the server stays locked until `manage.py` finishes

### Requirement: Repair from the server page
The server page of a game installed with SteamCMD SHALL offer a Repair action that, after the
operator confirms, starts a repair job (every file validated). It SHALL follow the same rules,
refusals, progress, log and result as Install / Update, and SHALL be available only while the game
is installed and stopped and no job is active. Panel messages that advise repairing the game SHALL
name this action.

#### Scenario: Repair an installed game
- **GIVEN** an installed and stopped Enshrouded server
- **WHEN** the operator presses Repair and confirms
- **THEN** a repair job starts, its progress is shown like an install's, and SteamCMD is asked to validate every file

#### Scenario: Repair while the game runs
- **GIVEN** a running server
- **WHEN** the Repair action is requested
- **THEN** it is refused saying to stop the server first, and no job is created

#### Scenario: Repair not offered
- **GIVEN** a server that is not installed, or a generic server
- **WHEN** its page is shown
- **THEN** no Repair action is offered

#### Scenario: Cancel the confirmation
- **WHEN** the operator presses Repair and does not confirm
- **THEN** no job is created
