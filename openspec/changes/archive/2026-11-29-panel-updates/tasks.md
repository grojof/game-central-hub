# Tasks

## 1. Publishing a version (`panel-updates` "A version is published from a tag", "The release package holds only the panel")

- [x] 1.1 Move `New-DeployPackage` and `Read-RuntimeExclusion` from `setup/deploy.ps1` to `setup/package.ps1`, dot-sourced by `deploy.ps1`; the existing Pester tests of the deploy package must keep passing unchanged.
- [x] 1.2 Write failing Pester tests for `setup/build-release.ps1`:
  - `-Version 1.2.0` builds `game-central-hub-1.2.0.zip` with `VERSION` = `1.2.0`, with `setup\` and no `DEPLOYED_VERSION.txt` or `config.yaml`;
  - the notes are the `## [1.2.0]` CHANGELOG section, up to the next version;
  - a missing or empty section fails with the reason;
  - a version that is not `X.Y.Z` fails;
  - a package entry that is an `.exe`, `.dll`, `.msi`, `.cab`, `.whl` or `.zip` fails the build;
  - nothing from `tests`, `openspec`, `docs` or `.github` is in it.

  Scenarios: "Publish a version", "Version missing from the CHANGELOG", "Nothing that is not part of the panel". Verify they fail; implement the release mode of `New-DeployPackage` and `build-release.ps1`; verify they pass with PSScriptAnalyzer and the ASCII check.
- [x] 1.3 Add `.github/workflows/release.yml` (tags `v*` only; `contents: write` on its job; actions pinned by SHA; the tag format and the ancestor-of-`origin/main` checks; `build-release.ps1`; `gh release create --verify-tag`). Extend `tests/unit/test_ci_workflows.py` with failing checks first (it runs only on tags, only that job can write, the pins), then make them pass. Add `VERSION` to `.gitignore` and set `pyproject.toml` to 1.0.0.

## 2. The panel's version (`panel-updates` "The panel shows its version")

- [x] 2.1 Write failing unit tests for `core/version.installed()` and the comparison:
  - `VERSION` gives a release;
  - only `DEPLOYED_VERSION.txt` gives a development build with its stamp;
  - neither gives a development build;
  - a malformed `VERSION` counts as development;
  - 1.10.0 > 1.9.3;
  - a development build is older than any release.

  Verify they fail; implement; verify they pass.

## 3. Checking for updates (`panel-updates` "The panel checks for a newer version", "A newer version is announced")

- [x] 3.1 Record a real GitHub `releases/latest` JSON from a public repository (trimmed, with an asset `digest`) in `tests/fixtures/`. Add the autouse conftest barrier on `updates.FETCH` and a `fake_github` fixture that serves releases and assets. Write failing unit tests for `updates.parse_release`:
  - the asset by its exact name;
  - the `sha256:` digest;
  - notes capped;
  - a release without the asset or the digest is "no installable release";
  - a non-`X.Y.Z` tag is ignored.

  Verify they fail; implement; verify they pass.
- [x] 3.2 Write failing tests for `updates.check` and `check_if_due` with a fake clock and fetcher:
  - the result stored atomically in `data/update-check.json`;
  - an error stored as a message and no release;
  - due after 24 h, not before;
  - never while `app.check_updates` is false;
  - the request's URL and headers (fixed URL, generic User-Agent, nothing else).

  Scenarios: "Daily check off", "GitHub not reachable". Verify they fail; implement, including the scheduler tick call; verify they pass.
- [x] 3.3 Write failing API tests in EN and ES:
  - with a newer release stored, every page shows the notice linking to System (scenario "Newer version published");
  - with none, or after a failed check, no notice;
  - the System page's Updates card shows the installed version, the last check, the notes escaped (a body with `<script>` shows as text), and Update;
  - Check now stores a fresh result (scenario "Up to date");
  - the daily-check setting saves to `config.yaml`.

  Verify they fail; implement D4 (template global, `base.html`, `partials/updates.html`, routes, texts); verify they pass with the i18n, shared-components and no-text-outside-catalog tests.

## 4. Starting an update (`panel-updates` "Updating is refused when it is not safe", "Only a verified package is installed", "An update is backed up and runs outside the panel")

- [x] 4.1 Write failing tests for the refusals; each answers 409 with its message and changes nothing (no download, no backup, no launch):
  - an active job;
  - an update in progress (result `running` with a live updater identity);
  - no newer release;
  - not running as the service;
  - not enough free space.

  Also: a stale `running` result with a dead updater does not block. Scenarios: "Install running", "Pressed twice". Verify they fail; implement; verify they pass.
- [x] 4.2 Write failing tests for the download and verification, using the fake GitHub serving real ZIPs built in the test:
  - a matching digest is accepted;
  - a different digest is refused and the file deleted (scenario "Package altered");
  - a larger body than the published size is cut off and refused;
  - a redirect to a host other than `github.com`/`*.githubusercontent.com` or to `http:` is refused;
  - an entry with `..`, an absolute path or a drive is refused before anything is written outside staging (scenario "Entry outside the folder");
  - a missing updater or installer, or a `VERSION` that is not the release, is refused.

  Verify they fail; implement; verify they pass.
- [x] 4.3 Write failing tests for the backup:
  - the `app-<stamp>.zip` has `app/...` and `data/...` entries in the deploy tool's layout, without `.venv` or `__pycache__`;
  - `hub.db` in it opens and has the panel's rows while the panel's engine is open;
  - only the 5 newest backups are kept.

  Add a Pester test that `deploy.ps1`'s `Invoke-Rollback` listing includes such a file. Verify they fail; implement; verify they pass.
- [x] 4.4 Write failing tests for the launch:
  - `start_update` writes the `running` result with the versions and the updater identity, and calls `game_process.launch` with exactly the D5 command (paths from the configuration, the validated version) and the log path;
  - a launch error leaves no `running` result, and the page says to use `deploy.bat`.

  Verify they fail; implement `POST /system/update`; verify they pass.

## 5. The updater (`panel-updates` "A failed update is put back")

- [x] 5.1 Write failing Pester tests for `setup/update-panel.ps1`, with `setup-server.ps1`, the service cmdlets and the clock mocked:
  - success writes `succeeded`;
  - an installer exit code that is not 0 stops the service, restores the backup's `app/` entries (not `data/`), starts the service and writes `failed` with the reason;
  - a restore that throws still starts the service and writes `failed`;
  - the package folder is removed and the backup kept;
  - the log has every step.

  Scenario: "Installer fails". Verify they fail; implement; verify they pass with PSScriptAnalyzer and the ASCII check.
- [x] 5.2 Extend `tests/e2e/Test-InstallerE2E.ps1` (installer-e2e) after its install:
  - build a release package of the same checkout as 9.9.9 with `build-release.ps1`, run `update-panel.ps1` against it, and check that the panel answers, `app\VERSION` is 9.9.9, the result is `succeeded`, `data` and `config.yaml` are unchanged, and a backup exists;
  - build a package whose `setup-server.ps1` fails in phase 5, run it, and check that the result is `failed`, the panel answers, and `VERSION` is 9.9.9 again.

  Scenario: "Successful update" (the game-running part is covered by the panel restart tests of server-lifecycle). Verify it in CI.

## 6. Seeing it through (`panel-updates` "The operator sees the update through")

- [x] 6.1 Write failing tests:
  - `GET /system/update/status` answers the result file's `status` and `to`, and requires login;
  - the System page shows the last result in EN and ES: succeeded with the version, or failed with the reason and the log path;
  - a stale `running` result shows as interrupted.

  Verify they fail; implement; verify they pass.
- [x] 6.2 Add a browser test of the wait (the panel runs in its own process, so the test plays the updater: it records an update `running` with a live updater, makes the status route answer 503 twice through Playwright's routing, then records `succeeded`): the page keeps polling and returns to System with the result (scenario "Waiting for the restart"). Pressing Update is covered by the API tests of 4.4. Add the Updates card at phone width and its keyboard focus. Verify they pass in Edge.

## 7. Docs and release notes

- [x] 7.1 Write `docs/releasing.md`:
  - move Unreleased to `## [X.Y.Z] - date`;
  - tag and push;
  - what the workflow checks;
  - 2FA and tag protection;
  - the first release is 1.0.0.

  Update `docs/deploy.md` (update from the panel; `deploy.bat` as the fallback and for offline servers; option 9 lists both kinds of backup), `docs/architecture.md`, `docs/configuration.md` (`app.check_updates`), `SECURITY.md` (what the digest proves) and the hub-core skill (the update path, the outgoing requests, the FETCH barrier). Link `releasing.md` from the README. Verify `docs-check`.
- [x] 7.2 Add the user-visible effects to `CHANGELOG.md`. Check whether `AGENTS.md` needs a change. Verify `docs-check` and `openspec validate --all --strict`.
- [x] 7.3 Run the full pytest suite with `--cov` and the Pester suite. Verify all pass and coverage meets the ratchet.

## Workflow follow-up

- Archive after CI passes (installer-e2e included). Tick any task verified by CI in the archive PR.
- After the merge, the owner publishes v1.0.0 following `docs/releasing.md` (or asks for it), and checks on the real server that the System page offers it and that Update brings it in.
