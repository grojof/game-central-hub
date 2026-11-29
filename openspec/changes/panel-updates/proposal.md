# Proposal

## Why

Today a new version of the panel reaches the server only through `deploy.bat`: someone with the
project on a PC packages it and pushes it over WinRM, or copies it to the server. The owner wants to
publish versions himself and let his friend, who runs the server, update with one button from the
panel. The owner agreed to this when it replaced change 8 (full release distribution) in the plan
after change 4, on condition that it stays simple.

The panel has the pieces already:
- `setup-server.ps1` updates an installation in place and keeps config and data;
- `deploy.ps1` backs up `app` and `data` and can roll back;
- games keep running while the panel restarts.

What is missing:
- a published, verifiable package of each version;
- a way for the panel to know its own version (today only a date stamp in `DEPLOYED_VERSION.txt`);
- a way to start the update from the panel without the update killing itself when it stops the
  service.

## What Changes

- **Versions are published from a tag.** The owner moves the CHANGELOG's Unreleased notes under the
  new version and pushes a tag `vX.Y.Z`. A GitHub Actions workflow then:
  - checks the tag, that it is on `main`, and that the CHANGELOG has that version;
  - builds `game-central-hub-X.Y.Z.zip` with the same rules as the deploy package (the code and
    `setup\`; no config, no tests, no third-party binaries) and a `VERSION` file;
  - publishes it as a GitHub Release, with that CHANGELOG section as its notes.

  The first version is **v1.0.0** (owner's choice).
- **The panel knows its version.** It reads `VERSION`. An installation made from a git checkout with
  `deploy.bat` has none, and shows "development build" with its deploy stamp.
- **Checking for updates:**
  - once a day, and with **Check now** in **System**, the panel asks GitHub for the latest release
    of this project (owner's choice);
  - if it is newer, every page shows a short notice that links to **System**, where the version,
    its notes and an **Update** button are shown;
  - the daily check can be turned off there. Nothing else in the request identifies the
    installation.
- **Updating only when someone presses Update** (owner's choice), after a confirmation. The panel:
  - refuses while an install, update or repair job runs;
  - downloads the ZIP, checks its SHA256 against the digest GitHub publishes for it, and checks
    its contents;
  - backs up `app` and `data` the way `deploy.bat` does, so the deploy tool's rollback lists this
    copy too;
  - starts the new version's updater outside the panel's service.

  The updater runs that version's `setup-server.ps1`. If it fails, it puts the previous files back
  and starts the panel again. The page waits for the panel to come back. Games keep running, as in
  any panel restart. Afterwards **System** says what happened, with the log.
- `deploy.bat` keeps working as before and stays the way to update a server without internet.
- Out of scope:
  - pre-releases and channels;
  - choosing an older version from the panel (rollback stays in `deploy.bat`, option 9);
  - unattended installs;
  - signing the package beyond GitHub's digest (see design, Security);
  - offline update from the panel.

## Capabilities

### New Capabilities

- `panel-updates`:
  - the published release and its contents;
  - the panel's version;
  - the daily and manual check, and the notice;
  - updating from the panel: refusals, verification, backup, the detached updater, rollback on
    failure, and the result shown afterwards.

### Modified Capabilities

(none: the installer's own update path and the deploy tool keep their behaviour; the panel reuses
them)

## Impact

- **Code:**
  - new `core/version.py` (the installed version);
  - new `core/updates.py`: the GitHub check (one HTTPS client like `connection.fetch_trace`), the
    stored check result, download and verification, the backup, and starting the updater through
    `core/game_process.launch` (the detached start the games use);
  - `core/scheduler.py` (the daily check on the existing tick);
  - `routers/system.py` and `templates/system.html` (version, check, update, result);
  - `templates/base.html` (the notice);
  - `routers/settings.py`, or the System page, for the daily-check setting (`app.check_updates`);
  - the locales.
- **Setup:**
  - new `setup/update-panel.ps1` (the updater, shipped in every package);
  - new `setup/build-release.ps1`, which reuses the deploy package rules (`New-DeployPackage` gains
    a release mode that writes `VERSION`).
- **CI:**
  - new `.github/workflows/release.yml` (on tags only, `contents: write`);
  - installer-e2e covers an update from a release package: success, and a failing one that is
    rolled back.
- **Tests:**
  - every outgoing request goes through an injectable fetcher, which the conftest blocks.
- **Docs:**
  - new `docs/releasing.md` (how the owner publishes a version);
  - `docs/deploy.md` (updating from the panel, `deploy.bat` as the fallback);
  - `docs/architecture.md`;
  - `docs/configuration.md` (`app.check_updates`);
  - `SECURITY.md` (what the digest does and does not prove);
  - the hub-core skill;
  - CHANGELOG.
- **Systems:**
  - one HTTPS request a day to `api.github.com` per installation, unless turned off;
  - the download from GitHub when updating.
