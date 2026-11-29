# Design

## Context

- **How an update works today.** `deploy.ps1` (`Invoke-InstallOrUpdate`):
  - packages the checkout with `New-DeployPackage`, using `setup/runtime-exclude.txt`, keeping
    `setup\`, and stamping `DEPLOYED_VERSION.txt` with date and short SHA;
  - copies `app` and `data` into `<root>\deploy\backups\app-<yyyyMMdd_HHmmss>.zip` and keeps 5;
  - runs the package's `setup\setup-server.ps1` from a staging folder;
  - on failure, offers `Invoke-Rollback -Latest`: it stops the service, extracts the copy's `app/`
    entries and starts the service again.
- **What `setup-server.ps1` already does.** It runs its phases 1-4 while the panel keeps running.
  In phase 5 it stops the service, copies the application, swaps the runtime and defines the
  service, starting the previous one again if that phase fails. Phase 6 starts the service.
  `InstallerOnlyExclusions` leaves `setup` out of `app`, so an installed panel has no `setup\`
  folder.
- **Games survive a panel restart.** They are launched detached (`core/game_process.launch`:
  `CREATE_BREAKAWAY_FROM_JOB`, with a WMI fallback) and re-attached on start. That launcher is
  generic: a command, a working folder and a console log.
- **The panel has no version.** `pyproject.toml` says 0.1.0 and the System page shows none.
  `DEPLOYED_VERSION.txt` is a deploy stamp, kept out of `app` by the installer and copied in
  afterwards by `deploy.ps1`.
- **The panel's internet use.** Its only outgoing request is `connection.fetch_trace`: fixed HTTPS
  URL, verified TLS, short timeout, bounded read, sent only on a button press. The conftest blocks
  real network access.
- **The service.** It runs as LocalSystem through WinSW (`gamehub_service`), and `C:\gamehub` is
  writable only by Administrators and SYSTEM (change 4).

## Goals / Non-Goals

**Goals:**

- Publishing is one tag push for the owner.
- Updating is one confirmed button press for the operator.
- The update is verified, backed up, rolled back on failure, and visible afterwards.
- It reuses the installer and the deploy tool's backup format: one update path, not two.

**Non-Goals:**

- pre-releases or channels;
- picking an older version in the panel;
- automatic installs;
- an offline update from the panel;
- signatures beyond GitHub's published digest;
- updating a panel that does not run as its service (development).

## Decisions

### D1. The version: a `VERSION` file in the package

**What it is.** The release build writes `VERSION` (`X.Y.Z`) at the package root. It is not in
git (`.gitignore`), and the installer copies it into `app` like any file.

**How the panel reads it.** `core/version.installed()` returns:
- `Version(number="1.2.0", release=True)` from `VERSION`;
- otherwise `Version(number=None, release=False, stamp=<DEPLOYED_VERSION.txt text or None>)`.

The System page shows "Version 1.2.0", or "Development build (stamp)".

**Comparing.** Versions compare as integer triples. A development build counts as older than any
release, so it is offered the latest (spec "A newer version is announced").

`pyproject.toml`'s version becomes 1.0.0 for consistency. It is not read at run time.

**Why not:**
- *Reading pyproject*: it is not installed (excluded) and is not tied to a published package.
- *git describe*: there is no git on servers.

### D2. Publishing: `release.yml` on tags, the deploy package rules

**The packaging code.** `New-DeployPackage` and `Read-RuntimeExclusion` move from `deploy.ps1` to
`setup/package.ps1`, which `deploy.ps1` and the new `setup/build-release.ps1` dot-source. The
package rules stay in one place.

**`build-release.ps1 -Version X.Y.Z -OutputDir <dir>`:**
- builds `game-central-hub-X.Y.Z.zip` with `New-DeployPackage -IncludeConfig:$false`, in a release
  mode that writes `VERSION` instead of `DEPLOYED_VERSION.txt`;
- extracts the `## [X.Y.Z]` section of `CHANGELOG.md` (up to the next `## [`) into `notes.md`, and
  fails if it is missing or empty;
- lists the package entries and fails on any `*.exe`, `*.dll`, `*.msi`, `*.cab`, `*.whl` or
  `*.zip` (no third-party binaries; the repository already has none).

Neither mode copies a `VERSION` or `DEPLOYED_VERSION.txt` it finds in the project folder: each package
writes its own, so a stray file can never make a git deploy look like a release.

**`.github/workflows/release.yml`:**
- runs on `push: tags: ['v*']`, on `windows-latest` (the same .NET ZIP code as the deploy tool),
  with actions pinned by SHA as in `ci.yml`;
- has `permissions: contents: write` on its only job;
- checks that the tag matches `^v\d+\.\d+\.\d+$` and that its commit is an ancestor of
  `origin/main`;
- runs `build-release.ps1`, then `gh release create <tag> <zip> --title "Game Central Hub X.Y.Z"
  --notes-file notes.md --verify-tag`.

GitHub records each asset's SHA256 as `digest` in the API (assets uploaded since June 2025).

**Starting at 1.0.0.** For the first release, the owner moves `[Unreleased]` to `## [1.0.0] -
<date>` (docs/releasing.md).

### D3. Checking: one fixed HTTPS request, stored result

**The request.** `core/updates.fetch_latest()` sends a GET to
`https://api.github.com/repos/grojof/game-central-hub/releases/latest`, a constant in code. It uses:
- headers `Accept: application/vnd.github+json` and `User-Agent: game-central-hub`, which is
  generic: no version, host or user;
- verified TLS, a 10 s timeout and a 1 MB read limit;
- the same client shape as `fetch_trace`.

The latest endpoint already leaves out drafts and pre-releases. The answer is reduced to a
`Release`:
- the tag and version;
- the notes, capped at 20,000 characters;
- the release URL;
- the asset `game-central-hub-<version>.zip`, with its download URL, size and `digest`.

A release without that asset or without a `sha256:` digest counts as "no installable release", and
the check says so.

**The stored result.** `data/update-check.json` holds:
- `checked_at`;
- `release`, or null;
- `error`, a stored message.

It is written atomically and cached in memory by modification time.

**When.** `scheduler.run`'s tick calls `updates.check_if_due(now, cfg)` (it records the check at the
scheduler's `now`), which checks when the
daily check is on (`app.check_updates`, default true) and the last check is older than 24 h or
missing. **Check now** calls `updates.check(cfg)` at once. Neither runs while `GAMEHUB_UNATTENDED=0`,
since the scheduler is off; Check now still works, through the injectable fetcher.

**Tests.** `updates.FETCH` is injectable, and an autouse conftest fixture fails any test that
reaches the real one. The fakes answer with a recorded real GitHub release JSON (trimmed) in
`tests/fixtures/`.

### D4. The notice and the System page

**The notice.** `core.web` adds a template global, `update_notice(request)`. For a logged-in page,
it returns the newer version when the stored check found one. `base.html` shows it as one line:
"Version 1.3.0 is available. See System." It is not shown while an update runs.

**The Updates card.** The System page gets an **Updates** card (`partials/updates.html`). It shows:
- the installed version;
- the last check (time, or failure and reason);
- the newer version with its notes as plain preformatted text (escaped; no Markdown rendering, so no
  HTML injection from a release body);
- **Check now**;
- **Update**, with an `hx-confirm` naming the version and saying the panel restarts;
- the **Check for updates every day** checkbox (`POST /system/updates/settings`, saved to
  `config.yaml` like `manage_firewall`);
- the result of the last update.

### D5. Applying: verify and back up in the panel, install outside it

`POST /system/update` runs `updates.start_update(cfg)` in a thread.

**1. Refuse, changing nothing (409 with a message):**
- any active job (`jobs.active_jobs()`);
- an update already in progress (D6);
- no newer release in a fresh check;
- the panel not running as its Windows service (`updates.running_as_service()`: the
  `gamehub_service` process is an ancestor of the panel process). Development panels update with
  `deploy.bat`;
- less free space on the install drive than three times the package size.

**2. Download** to `<root>\deploy\updates\game-central-hub-<v>.zip.part`:
- streamed, and stopped beyond the published size;
- only over HTTPS, from `github.com` or `*.githubusercontent.com` after redirects.

Then check the SHA256 against the digest, and rename the file.

**3. Verify the contents and extract** to `<root>\deploy\updates\staging-<v>`. Refuse if:
- an entry resolves outside that folder, or is absolute or a drive path;
- `setup\update-panel.ps1` or `setup\setup-server.ps1` is missing;
- `VERSION` is not `<v>`.

A refused package and its folder are deleted.

**4. Back up** `app` and `data` into `<root>\deploy\backups\app-<yyyyMMdd_HHmmss>.zip`, with the
same entry layout as `deploy.ps1` (`app/...`, `data/...`, without `.venv` or `__pycache__`), and
keep the 5 newest. `deploy.bat` option 9 then lists it. `hub.db` is copied with SQLite's backup
API, so the copy is consistent while the panel runs. Files locked by the service are skipped, as the
deploy tool does.

**5. Write the result file** (D6) as `running`. Start the updater with `core/game_process.launch`:

```
powershell.exe -NoProfile -ExecutionPolicy Bypass -File <staging>\setup\update-panel.ps1
    -Package <staging> -Backup <backup zip> -InstallRoot <root> -AppDir <app>
    -ServiceName gamehub_service -ResultFile <data>\update-result.json -From <current version>
```

Its console goes to `<root>\logs\update-<stamp>.log`. The launch breaks away from the service's job
(WMI as fallback), so stopping the service does not end the updater: the same reason games survive.
Its identity (pid, creation time, executable) is stored in the result file.

**Paths.** `<root>` is the parent of the app folder (`C:\gamehub`), and `<data>` is
`paths.data`.

### D6. `setup/update-panel.ps1` and the result file

**The result file.** `<data>\update-result.json` holds:
- `status`: `running`, `succeeded` or `failed`;
- `from` and `to`;
- `started_at` and `finished_at`;
- `log`, the log path;
- `reason`, English text from the installer;
- `updater`, the identity.

**The updater, in the new package:**
1. Waits 3 s, so the panel's HTTP answer leaves.
2. Runs `setup-server.ps1 -InstallRoot -AppDir -ServiceName` from the package, with all output to
   its log.
3. On exit code 0, writes `succeeded`. The installer has already started the new service, and
   `VERSION` came in with the application.
4. Otherwise:
   - stops the service, if it is running;
   - extracts the backup's `app/` entries over `app`, as `Invoke-Rollback -Latest` does;
   - starts the service;
   - writes `failed` with the reason (the last error line of the installer).

   Each of these steps is in its own try, so one failure does not skip the restart. The service is
   started in a `finally`, so the panel is never left down.
5. Deletes the package and staging folder (keeping the backup).

It is written against Windows PowerShell 5.1, ASCII, and checked by PSScriptAnalyzer like the other
setup scripts. Found while implementing it:
- **Its log uses `Write-Host`,** which the launcher also sends to the log file. With `Write-Output`, the
  installer's lines became part of what `Invoke-Installer` returned (a real-run test caught it).
- **`-InstallerArgument` passes extra switches to `setup-server.ps1`.** The panel passes none; the
  end-to-end test passes the `-Skip...` switches it installed with.

**An update in progress.** `status` is `running` and the updater identity still matches a live
process (`process_watch.matches`). A `running` file whose updater is gone is reported as
interrupted, and does not block a new update.

**When the panel starts,** it only reads this file: the System page shows the last result. Nothing
needs reconciling, because the updater either finished or the service was started by its `finally`.

### D7. Waiting for the restart in the browser

Update answers with the "Updating to X.Y.Z" panel, which polls `GET /system/update/status` every 3 s:
- the route is authenticated and answers JSON `{status, to}`;
- a network error or 502/503 while the service is down means "still updating";
- `succeeded` or `failed` means it reloads `/system`.

The session cookie survives the restart: the `secret_key` is in `config.yaml`, which is kept. After
10 minutes without an answer, the page says to check the service and the log path. The texts come
from the catalog through `t()` in `panel.js`, as the other scripts do.

### D8. Texts

New catalog keys:
- `system.updates.*`: the card, the notice, the refusals, the results, the waiting panel;
- the stored messages `update.check_failed`, `update.no_package`, `update.refused.*`,
  `update.verify.*`, `update.failed`, `update.succeeded`.

All in English and Spanish.

## Risks / Trade-offs

**Authenticity rests on GitHub.** The digest proves the file is the one GitHub published for that
release, not who published it. Someone who takes over the owner's GitHub account can publish a
malicious version, and every panel that updates would install it as SYSTEM. Mitigations:
- the repository is fixed in code, and only releases with the exact asset name are considered;
- installs happen only on a person's confirmation;
- `SECURITY.md` and `docs/releasing.md` ask for 2FA on the owner account and tag protection.

Signing (Sigstore or a key in the panel) is left as a follow-up if the project grows.

**The new version's updater is trusted.** The updater comes from the package being installed, as
`deploy.bat` runs the package's installer today. Same trust, same verification.

**Locked files in the backup.** As in `deploy.ps1`, files the running panel holds open may be
skipped. `hub.db` is the only one that matters, and it is copied with the backup API.

**The panel is down for about a minute,** during phase 5, while games keep running. The waiting
page says so.

**WMI fallback on a locked-down host.** If neither breakaway nor WMI is allowed, the launch fails
before anything changes, and the page says to use `deploy.bat`.

**A development build is offered the latest release.** That is intended: it turns a git deploy into a
release install. The card states the installed build.

## Migration Plan

- **The panel version with this change** is the first that can update itself. It is installed with
  `deploy.bat` as usual.
- **After the merge,** the owner publishes v1.0.0 (docs/releasing.md). From then on, panels update
  from the UI.
- **Rollback:**
  - `deploy.bat` option 9 lists the UI updates' backups;
  - turning the daily check off stops the requests;
  - no data format changes (no migration).

## Security

- **Outgoing requests** go only to the fixed GitHub API URL and to the asset URL it names, only
  over HTTPS with verified TLS, only to `github.com` or `*.githubusercontent.com`, with bounded
  size and time.
- **Authentication.** Every update route requires a logged-in user. Update, Check now and the setting
  are POSTs. The session cookie is `SameSite=Lax`, so a POST from another site does not carry it
  (the panel's existing protection; there is no CSRF token).
- **The package** is verified by digest and size before use, and extracted with path checks. It
  runs only from `<root>\deploy\updates`, inside the admin-only `C:\gamehub`.
- **Release notes** are shown as escaped text, never as HTML.
- **The updater's arguments** are paths the panel builds from its own configuration and a version
  it validated as `\d+\.\d+\.\d+`. None comes from the request.

## Open Questions

- None for this change. Signing releases (Sigstore attestations checked by the panel) is a possible
  later change.
