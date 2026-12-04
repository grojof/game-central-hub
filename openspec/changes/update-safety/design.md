# Design

## Context

- **The update path (change panel-updates).** `updates.start_update` verifies and unpacks the
  package (`unpack`), backs up `app` and `data` (`backup`), and starts the package's
  `setup/update-panel.ps1`. The updater runs `setup-server.ps1` and, on a non-zero exit, restores
  the backup's `app/` entries and starts the service.
- **The installer's health check.** `setup-server.ps1` ends with `Test-Panel`, which only reports
  "Not verified: ..." and exits 0 whatever the panel does.
- **The database.** `database.migrate` refuses a database whose revision is newer than the code's
  `SCHEMA_HEAD` (a newer panel upgraded it), so an older panel does not start on it. Revisions are
  linear four-digit strings (`0001`…`0007`). The files in `migrations/versions/` start with them, and
  each declares `revision = "000N"`. A migration copies `hub.db` to `hub.db.<rev>.bak` first.
- **The owner's server.** It runs `main` (development build, database 0007); the latest release is
  1.0.0 (newest revision 0006).

## Goals / Non-Goals

**Goals:**
- never install a version older than the database;
- never record an update as done while the panel does not answer;
- put the previous version back so that it answers.

**Non-Goals:**
- versioning development builds;
- hiding the notice of an older release on a development build (pressing Update is refused, with
  the reason);
- checking more than "the login page answers".

## Decisions

### D1. The package's newest revision against the installed one

**Reading the package.** After unpacking, `updates.unpack` reads the package's revisions from
`migrations/versions/*.py`: the `revision = "NNNN"` line of each file, read as text and never
imported. The package's newest is the highest number.

**Reading the installation.** The installed revision is that of the running panel's database,
`database.current_revision()` (alembic's `version_num`, read through the existing engine), which
is the running code's `SCHEMA_HEAD` once it has started.

**The refusal.** If the package's newest revision is lower, the package and staging folder are
deleted and the update is refused with `update.verify.older_schema` (found, installed), as a 422.
A package without `migrations/versions`, or one whose revisions cannot be read, is refused as
incomplete (`update.verify.incomplete`), like a missing updater.

**Why the database and not the version.** A development build has no version to compare, but it
always has a database revision. And going back to an older database is exactly what breaks: an
older version with the same revision would start fine.

### D2. The updater waits for the panel to answer

`start_update` passes the panel's port (`cfg["app"]["port"]`, the one it serves on) as
`-Port <n>`. `update-panel.ps1` then works like this:

1. **Run the installer.** If it fails, or if the panel does not answer after it, the update has
   failed.
2. **Check the panel answers.** `Wait-PanelAnswer -Port -Seconds`: `GET http://127.0.0.1:<port>/login`
   every 3 s until an HTTP answer (any status) or the time runs out. The default is 120 s.
   `Invoke-WebRequest` is mocked in the Pester tests.
3. **Restore the app.** Stop the service, put back `app/`, start it, and wait up to 120 s for an
   answer.
4. **Restore the database too,** if the panel still does not answer:
   - stop the service and put back `data/hub.db` from the backup;
   - first move the database the new version left (and its `-wal`/`-shm` files) to
     `hub.db.failed-update`, rather than deleting it, so it can still be inspected;
   - start the service and wait again.
5. **Record the result.** On failure, the reason lists each step and whether the panel answered in
   the end. The "never leave the panel down" `finally` start is kept.

**Restoring the database loses** what was written between the backup and the update: minutes, in an
update the operator started. That is acceptable, and only happens when the panel would otherwise
stay down.

**Why not make `setup-server.ps1` fail its health check.** `deploy.bat` and first installs use that
installer too, and on a slow first start (building the Python runtime) "not verified" is not an
error there. The updater is the one that knows it replaced a working panel.

### D3. HTTPS: `core/https.py` with `truststore`

`https.context()` returns `truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)`. On Windows, truststore
hands the server's chain to `CertGetCertificateChain`. That is the same verification a Windows
browser does, including the automatic root update, so it finds roots the store does not hold yet.
Hostname checking and `CERT_REQUIRED` stay on.

`https.urlopen(url, headers, timeout)` is the one opener:
- `connection.fetch_trace` uses it;
- `updates._open` uses it, and stays the `OPEN` that the test barrier replaces;
- `steamcmd_manager` downloads SteamCMD through it, streaming to the file as `urlretrieve` did.

No other module opens HTTPS: a unit test searches the code for `urlopen`, `urlretrieve` and
`create_default_context` outside `core/https.py`.

**The dependency.** `truststore` 0.10.5 is the newest release older than 14 days (released
2026-10-12; MIT; pure Python; supports Python 3.10+). It goes in `requirements.in`, and both locks
are regenerated with `uv pip compile`. `pip-audit` runs because the locks change, and
`setup-server.ps1` adds `truststore` to `RuntimeSmokeImports`, so a runtime without it is rebuilt.

**Why not:**
- *`certifi`*: a CA bundle of its own goes stale, and ignores the operator's own trust (a company
  proxy's root installed in Windows).
- *Calling `certutil` in the installer to sync roots*: it needs network access at install time,
  and still misses roots added later.

**Workaround until 1.1.0.** On a server that runs a panel without this fix, running
`Invoke-WebRequest` once against each site makes Windows fetch the missing roots into the store.
The docs give it as the manual step.

### D4. The testing rule

`AGENTS.md`'s "Test in tiers" becomes:
- while developing, run only the tests of the code being changed, plus the Pester tests of any
  PowerShell touched;
- the full pytest suite (`--cov`), the Pester suite, `pip-audit` and installer-e2e run in CI on the
  pull request, which is the gate;
- a full local run is kept for changes that touch many parts at once.

`docs/setup-dev-windows.md` says the same. Task lists stop asking for a local full run and say
"the full suites pass in CI".

### D5. Tests

- **Python:**
  - `unpack` refuses a package whose newest revision is lower than the installed one, and accepts
    an equal or higher one;
  - it refuses a package without readable revisions;
  - the command passes `-Port`;
  - `current_revision` returns the head on a migrated test database.
- **Pester:**
  - the success path waits for an answer;
  - no answer leads to the app restore and a second wait;
  - still no answer leads to the database restore (the failed database is kept aside);
  - the reasons and the `finally` start.
- **installer-e2e:** a package whose installer succeeds but whose `main.py` exits at once. The
  update must be recorded as failed, the previous files must be back, and the panel must answer.

## Risks / Trade-offs

- **No end-to-end test of the on-demand root fetch.** It would need a machine without a given root
  and network access, so the tests check that every request uses the truststore context, and that a
  certificate failure stays a failure. installer-e2e runs a real check against GitHub with the
  installed runtime.

- **2 minutes is a guess.** A first start after a runtime rebuild can take longer than the panel's
  usual seconds. But the runtime is built before the service stops (phase 4), so the start itself
  stays short. The wait is a parameter, `-AnswerSeconds`.
- **The revision read is textual.** A migration file that does not follow the `revision = "NNNN"`
  shape makes the package incomplete. Every migration in this repository follows it, and a unit
  test checks that the repository's own migrations parse.

## Migration Plan

None. The checks apply to updates started from the panel after this version is installed. The
owner's server, which runs `main`, gets them when it updates to the version that carries them
(1.1.0), and that update itself goes forward (0007 to 0007).

## Open Questions

- None.
