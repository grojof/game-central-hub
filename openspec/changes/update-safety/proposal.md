# Proposal

## Why

The owner installed `main` with `deploy.bat` on his friend's server to see whether the next version
reaches it through the panel's own update. That exposed two holes in the update from the panel
(change panel-updates).

- **A development build is offered any release, even an older one.** That was meant to turn a git
  deploy into a release install. The server now runs `main`, which is newer than v1.0.0 and has
  migrated its database to revision 0007. The panel will still offer "Update to 1.0.0". v1.0.0 knows
  only revision 0006, and the panel refuses to start on a database from a newer version
  (`database.DatabaseVersionError`).
- **Nothing checks that the new version answers.** `setup-server.ps1` ends with a health check that
  only prints "Not verified" when the panel does not answer; its exit code is still 0. The updater
  then records the update as succeeded, while the panel is down.

Together, pressing Update on that server would leave the panel down until someone uses
`deploy.bat` option 9.

A third hole shows on the same server. Detect, in Settings → Network, fails with
`[SSL: CERTIFICATE_VERIFY_FAILED] ... unable to get local issuer certificate`:
- The panel's Python verifies certificates against the roots already in the Windows store.
- A fresh Windows Server, Server Core especially, has few roots: Windows fetches the others on
  demand when its own components (browsers, PowerShell) build a chain, which Python's OpenSSL never
  asks for.
- The update check and the SteamCMD download use the same kind of request, so on such a server the
  update from the panel could never arrive.

The owner also asked for the fastest way of working. The full pytest suite runs once locally
before each commit with code, and then again in CI, which is the gate. The local run adds about 15
minutes per change and has not caught anything CI would not.

## What Changes

- **No update to an older database.** When the panel checks a downloaded package, it compares the
  newest database revision the package carries (`migrations/versions`) with the revision of the
  installed database. If the package's is older, the update is refused before anything changes:
  "Version X would go back to an older database than this installation has". It is a safe
  refusal: the installation is not touched.
- **The new version must answer.** After the new installer succeeds, the updater waits up to 2
  minutes for the panel to answer on its port. If it does not answer, the update has failed:
  - the updater puts the previous `app` files back and starts the panel again;
  - if the panel still does not answer, the database written by the new version may be what the
    old one refuses, so it also puts back `data\hub.db` from the copy made before the update and
    starts the panel once more;
  - the result says what happened, and the log has every step.
- **HTTPS trusts what Windows trusts.** The panel's three HTTPS requests (Detect, the update check
  and download, and the SteamCMD download) go through one helper, `core/https.py`. It verifies
  certificates with `truststore`, which asks Windows to build and check the chain: the same path a
  Windows browser takes, so missing roots are fetched on demand. Verification is never skipped, and
  no certificate bundle is shipped. `truststore` 0.10.5 (MIT, pure Python, released 2026-10-12) is
  what pip itself uses for this. It is pinned in `requirements.in` and locked with hashes.
- **The testing rule.** While developing, only the tests of the code being changed run locally;
  the full suites run in CI on the pull request. A full local run is kept for changes that touch
  many parts at once. `AGENTS.md` and `docs/setup-dev-windows.md` say so.
- Out of scope:
  - telling a development build which releases are newer than its code (it has no version to
    compare);
  - its notice still names the latest release, and pressing Update on an older one is now
    refused with the reason.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `panel-security`: added "Outgoing HTTPS trusts what Windows trusts".

- `panel-updates`:
  - added "An update never goes back to an older database";
  - "A failed update is put back": a new version that does not answer counts as a failure, and the
    database is restored when the previous version cannot start without it.

## Impact

- **Code:**
  - `core/updates.py`: the revision check in `unpack`, and the port passed to the updater;
  - `database.py`: reading the installed revision;
  - new `core/https.py`, used by `core/connection.py`, `core/updates.py` and
    `core/steamcmd_manager.py`;
  - `requirements.in` and `requirements.txt` (`truststore`), and `setup-server.ps1`'s runtime
    smoke import;
  - `setup/update-panel.ps1`: the health check, the second restore of `data\hub.db`, `-Port`;
  - the locales.
- **Tests:**
  - Python tests for the revision check;
  - Pester tests for the updater's health check and restores;
  - installer-e2e adds a package whose panel does not start (its installer succeeds), which must
    be rolled back.
- **Docs:** `docs/deploy.md` (what an update refuses and puts back), `docs/architecture.md`,
  `docs/dependencies.md` (truststore), `AGENTS.md` and `docs/setup-dev-windows.md` (the testing
  rule), the hub-core skill (HTTPS only through `core/https.py`), and the CHANGELOG.
