# Tasks

## 1. No update to an older database (`panel-updates` "Only a verified package is installed")

- [x] 1.1 Write failing tests:
  - `database.current_revision()` gives the head on a migrated test database;
  - `updates.package_revision(staging)` reads the newest `revision = "NNNN"` of `migrations/versions/*.py` as text, and the repository's own migrations give `database.SCHEMA_HEAD`;
  - a package without readable revisions is refused as incomplete;
  - with the installed revision 0007, a package whose newest is 0006 is refused with `update.verify.older_schema` before the backup or the launch, and the package and staging folder are deleted (scenario "Older than the installation");
  - equal and newer are accepted.

  Verify they fail; implement D1 and the texts in both catalogs; verify they pass.

## 2. The new version must answer (`panel-updates` "A failed update is put back")

- [x] 2.1 Write failing tests:
  - `start_update` passes `-Port` with the panel's port;
  - Pester for `update-panel.ps1` with `Invoke-WebRequest`, the services, the installer and the waits mocked:
    - success waits for an answer and records succeeded;
    - an installer that succeeds but a panel that never answers leads to the app restore, a second wait and a failed result saying the new version did not answer (scenario "New version does not start");
    - still no answer after the app restore leads to the database restore, with the new database moved to `hub.db.failed-update`, a third wait, and the result saying the database was restored (scenario "Previous version needs its database back");
    - the panel is started in every path.

  Verify they fail; implement D2; verify they pass with PSScriptAnalyzer and the ASCII check.
- [x] 2.2 Extend installer-e2e (written; verified in CI): after its failing-installer case, a package whose installer succeeds but whose `main.py` exits at once (`raise SystemExit(1)` at the top). Check that the result is failed with "did not answer", that `app\VERSION` is the previous one, and that the panel answers. Verify it in CI.

## 3. HTTPS trusts what Windows trusts (`panel-security` "Outgoing HTTPS trusts what Windows trusts")

- [x] 3.1 Write failing tests:
  - `https.context()` is a `truststore.SSLContext` with `CERT_REQUIRED` and hostname checking;
  - `connection.fetch_trace`, `updates._open` and the SteamCMD download open through `https.urlopen` (patched to record);
  - no module outside `core/https.py` calls `urlopen`, `urlretrieve` or `ssl.create_default_context` (a search of the code);
  - a certificate error from the opener is still a failure (Detect says why; the update check stores it).

  Verify they fail; add `truststore==0.10.5` to `requirements.in`, regenerate both locks with `uv pip compile`, run `pip-audit`, add it to `RuntimeSmokeImports`, and implement D3; verify they pass, along with the Pester runtime tests.
- [x] 3.2 Extend installer-e2e (written; verified in CI): after the install, `manage.py` (or a one-line Python run with the installed runtime) checks GitHub's latest release through `updates.fetch_latest()` and gets a release. Verify it in CI.

## 4. Docs and release notes

- [x] 4.1 Update the docs:
  - `docs/deploy.md`: an update to an older database is refused; a version that does not answer is put back, the database too if needed; the manual certificate workaround for panels before 1.1.0;
  - `docs/architecture.md`;
  - `docs/dependencies.md`: truststore;
  - the hub-core skill: HTTPS only through `core/https.py`.

  Add the effects to `CHANGELOG.md` under Unreleased.
- [x] 4.2 Change the testing rule (D4) in `AGENTS.md` and `docs/setup-dev-windows.md`. Verify `docs-check` and `openspec validate --all --strict`.
- [x] 4.3 The full pytest suite with `--cov`, the Pester suite and `pip-audit` pass in CI. Ticked in the archive PR.

## Workflow follow-up

- Open the pull request, get every check green (installer-e2e included), and wait for the owner to confirm the squash merge.
- Then the owner publishes 1.1.0 (or asks for it), and the panel on his friend's server should offer it within a day.
