## 1. Dependencies and the browser test harness

- [x] 1.1 Add `babel==2.18.0` to `requirements.in` and `playwright==1.65.2` to `requirements-dev.in` (14-day rule, D3/D7); regenerate both locks with hashes for Windows x64, verify a clean `--require-hashes --only-binary=:all:` install, `pip check` and `pip-audit`, and update `THIRD_PARTY_NOTICES.md`, `docs/dependencies.md` and the README stack line.
- [x] 1.2 Write `tests/browser/conftest.py`: starts the real app with `run.py` in a subprocess on a free port with a temporary config, data folder and the mock driver, waits for `/login` with `wait_until`, opens headless Edge (`channel="msedge"`), logs in, and tears everything down; register the `browser` marker and a smoke test that opens the dashboard; make the conftest barriers apply (temporary paths only); verify `pytest -m browser` passes locally and the test fails with a clear message when Edge cannot be launched (D14).
- [x] 1.3 Run the browser tests in the CI `python` job on `windows-latest`, extend `tests/unit/test_ci_workflows.py` to require it, and document how to run them in `docs/setup-dev-windows.md`; verify the job runs them on the PR.

## 2. Language catalogs (`panel-i18n`)

- [x] 2.1 Write failing unit tests for catalog loading (D1): `_meta.name` required, a key that is both text and group rejected, plural tables only with CLDR categories and an `other` entry, `en` required, languages discovered from `locales/`; and for completeness (scenarios "Missing translation", "Parameter mismatch", empty translation) with temporary catalog folders; verify they fail for the expected reason.
- [x] 2.2 Implement `core/i18n.py` loading and checks, move the English catalog from `core/messages.py` to `locales/en.toml` (renaming `job.cancel` to `job.cancel.action`), keep `message()`/`dumps()`/`loads()` and the ASCII-English rule, and make `messages.render(msg, lang="en")` delegate; verify the new tests and the existing `test_messages.py`, `manage.py` and job tests pass unchanged in English.
- [x] 2.3 Write failing tests for `t()` and `render()` in Spanish, the unknown-key fallback (scenario "Key removed by a later version") and plural selection for 1 and 3 in both languages (scenario "Plural forms"); implement them; verify the tests pass.
- [x] 2.4 Write failing tests and implement the formatters (D3): date/time in the server's local zone from UTC SQLite timestamps and from ISO timestamps with offset, decimals, percentages and sizes (scenario "Date and size in Spanish"); verify the tests pass.
- [x] 2.5 Extend the "every used key exists" test to templates (`t('...')`), Python (`message("...")`, `t(lang, "...")`) and enumerated dynamic families (states, job phases, exit reasons) (scenario "Unknown key in use"); verify it fails on a planted unknown key and passes otherwise.
- [x] 2.6 Write `locales/es.toml` with every current key translated (accents, `ñ`, UTF-8), plus the translator's guide `docs/translating.md` (copying a catalog, placeholders, plurals, running the completeness test) linked from the README; verify the completeness tests pass and `docs-check` passes.

## 3. Language resolution and the selector

- [x] 3.1 Write failing tests for the safe return address of D9 (`/servers/1` kept; `//evil`, `/\evil`, `http://x`, control characters and empty become `/`) and implement it; verify they pass (scenario "Return address stays inside the panel", used again in 6.x).
- [x] 3.2 Write migration `0003` (D13) with failing tests: upgrade from a `0002` database keeps users and passwords, adds `language`, `must_change_password`, `session_version` with defaults, `.bak` copy made; implement it and the database functions to read and set them; verify `test_database_migrations.py` passes.
- [x] 3.3 Write failing API tests for language resolution (scenarios "First visit with a Spanish browser", "Unsupported browser language", "Saved choice wins over the browser") and for `POST /language` (scenarios "Changing the language", "Invalid language requested", cookie set before login); implement the per-request resolution, `<html lang>`, the endpoint and the selector in the sidebar and on the login page (D5); verify they pass.

## 4. Translating every page

- [x] 4.1 Write the pseudo-language "no text outside the catalog" test (D14) for every page and fragment (dashboard, server page with each tab, add server, settings, system, login, error page, password change) and the inline-script literal check; mark the pages not yet converted as expected failures listed in the test; verify it runs and fails on today's templates for the right reason.
- [x] 4.2 Share one `Jinja2Templates` instance with the `t` global and `fmt_*` filters, add `static/js/panel.js` with `t()` reading the page's `#i18n` JSON block, and convert `base.html`, `login.html` and `dashboard.html` (scenarios "A page in Spanish has no English panel text", "A page in English has no Spanish panel text"); verify their pseudo-language entries pass.
- [x] 4.3 Convert `server_add.html`, `settings.html` and `system.html`, including their script texts; verify their pseudo-language entries pass.
- [x] 4.4 Convert `server_detail.html` (controls, install box, crash report, tabs, console, config, backups, mods) and its script texts; verify its pseudo-language entries pass and the crash report shows the game's last lines unchanged (scenario "Game output is shown as produced").
- [x] 4.5 Convert the HTML fragments built in `routers/servers.py`, `routers/backups.py` and `routers/dashboard.py` to `t(lang, ...)`, and render stored job results and crash reasons in the reader's language (scenario "One result, two languages"); verify the fragment entries of the pseudo-language test and an API test with one stored result read in both languages pass.
- [x] 4.6 Turn the operator texts of `core/steamcmd_manager.py` and `core/backup_manager.py` into messages (keys + params; exceptions carry a `Message`), translated in both catalogs; update their tests; verify the SteamCMD install and backup API tests pass in both languages.
- [x] 4.7 Write the failing driver-texts test (scenario "Driver texts without translation"), translate every driver's description and field texts under derived keys in `es.toml`, turn the Spanish texts left in driver code into English (D4), and render them through `t()` on the add-server page and the config tab (scenario "Configuration tab in Spanish"); verify the tests pass.
- [x] 4.8 Remove the expected-failure list from the pseudo-language test and update the API tests that matched Spanish texts (`test_refusals.py`, `test_config_wiring.py`, `test_server_page.py`, `test_cli/test_manage.py` where it reads panel text) to rendered catalog texts; verify the whole pytest suite passes.

## 5. htmx 4 and the refusal path (`panel-ui`)

- [x] 5.1 Write the failing vendored-file test (scenario "Vendored file changed") against `static/js/vendor.json`; vendor `dist/htmx.min.js` of `v4.0.1` (SHA-256 `a0abb04f...`, D7), update `THIRD_PARTY_NOTICES.md`; verify the test passes and `test_auth.py`/`test_security.py` still serve `/static/js/htmx.min.js`.
- [x] 5.2 Run `upgrade-check.py` of the same tag over `templates/` and `routers/`, migrate every finding (`hx-disabled-elt` → `hx-disable`, colon event names, `evt.detail.ctx.text`, inheritance, the settings SteamCMD button), and keep the existing flows working; verify with browser tests for polling on the dashboard and server page, the install progress poll stopping when the job ends, and a successful config save and backup create.
- [x] 5.3 Write failing API tests for the refusal shapes of D6: background requests get the alert fragment with `HX-Retarget: #alerts` and `HX-Reswap: afterbegin` and the matching status; full page requests get the error page; a missing server is 404 (scenarios "Server that does not exist", "Refusal status codes"); verify they fail for the expected reason.
- [x] 5.4 Implement the `Refused` exception handler, `templates/partials/alert.html`, `templates/error.html` and the `#alerts` region in `base.html`; move every route refusal to it (restore while running, cancel not owned, delete with a job, backup/mod/SteamCMD failures, `_msg` and the mods JSON errors removed) (scenarios "Restore refused while the game runs", "Cancel refused"); verify the API tests of 5.3 pass.
- [x] 5.5 Write failing tests and implement config validation with 422 naming the field (number, required, select option), saving nothing on error (scenario "Invalid configuration value"); verify they pass.
- [x] 5.6 Write a failing test and implement the unexpected-error handler (500, generic message in the reader's language, no traceback in the body, exception in the panel log) after checking Starlette's current `Exception` handler behaviour in its docs (scenario "Unexpected exception"); verify it passes.
- [x] 5.7 Implement `act()` in `panel.js` (sends `HX-Request`, follows `HX-Redirect`, alerts on error and on network failure, clears earlier alerts, re-enables controls from the server state) and move the 11 direct `fetch` calls to it; server delete navigates only on success; verify with browser tests for scenarios "Delete refused", "Start refused", "Install request fails", "Network failure".
- [x] 5.8 Write the browser test for scenario "Refusal survives the status refresh" (alert still shown after the next poll response) and make it pass; verify it.

## 6. Login, sessions and passwords (`panel-auth`)

- [x] 6.1 Write failing API tests for session expiry on background requests (401 with `HX-Redirect: /login?next=...`) and full pages (302 with `next`), and for returning to `next` after login (scenarios "Expired session", "Back to the same page", "Return address stays inside the panel"); implement D8 in `AuthMiddleware` and the login form; verify they pass.
- [x] 6.2 Write the browser tests for scenarios "Expired session during the status refresh" and "Expired session during an action" (cookie cleared; whole page goes to login; the game is not started); verify they pass.
- [x] 6.3 Write failing tests for session versions (scenario "Change with the right current password": the other browser is logged out, this one stays; old-format tokens rejected) and implement D10 in `auth_utils.py`, the login and `manage.py secure`, keeping scenarios "Correct credentials" (HTTP-only cookie, dashboard) and "Log out" covered by `test_auth.py`; verify they pass.
- [x] 6.4 Write failing tests for the password rules validator (scenario "Weak or repeated new password") shared by the panel and `manage.py secure`; implement it; verify the tests and `tests/cli` pass.
- [x] 6.5 Write failing API tests for the mandatory change (scenarios "First login with the default password", "Actions blocked until the password is changed", "Password replaced", "Password already set with manage.py") and implement D11 (flag at admin creation and at login with the default password, middleware gate, `/account/password` page translated in both languages); verify they pass, plus a browser test of the first login.
- [x] 6.6 Write failing API tests and add the password change to the settings page (current password + new twice; wrong current password is 422 and counts as a failed login) (scenarios "Change with the right current password", "Wrong current password"); verify they pass.
- [x] 6.7 Write failing unit tests for `LoginLimiter` with a fake clock (scenarios "Sixth wrong attempt", "Other address unaffected", "Lock ends", "Success clears the count", "Many usernames from one address", key cap) and implement it (D12); verify they pass.
- [x] 6.8 Wire the limiter and the dummy-hash check into the login (429 with the retry time in the reader's language, locks logged with address and username) with API tests for scenarios "Wrong password and unknown user answer alike" and the lock answer; verify they pass and the login tests in `test_auth.py` and `test_security.py` still pass.

## 7. Documentation and release notes

- [ ] 7.1 Update `docs/architecture.md` (catalogs and `t()`, language resolution, the refusal path and `#alerts`, session versions, limiter), `docs/setup-production.md` (first login asks for a new password, everyone logs in again after this update, rollback with `hub.db.0002.bak`), `docs/deploy.md` if affected, and the one ASCII line of `setup/deploy.ps1` about the first login; run the Pester suite and `docs-check`; verify both pass.
- [ ] 7.2 Update the `hub-core` skill (texts go to `locales/en.toml` + `es.toml`, refuse with `Refused`, background request shapes) and the `game-hub-driver` skill (driver texts in English, Spanish under derived keys, the driver-texts test), and `AGENTS.md` if a rule changes (htmx Context7 ID kept); verify `docs-check`.
- [ ] 7.3 Add the user-visible effects to `CHANGELOG.md` (English/Spanish UI and selector, errors shown where you act, forced password change, login lockout, one re-login after the update); verify `docs-check` and `openspec validate --all --strict`.

## 8. Final checks

- [ ] 8.1 Re-check htmx releases: if a newer 4.x (for example `v4.0.2`, eligible from 2026-12-02) has been public for 14 days, vendor it, update `vendor.json` and the notices, and rerun the browser tests; record the result in the PR; verify the vendored-file test passes.
- [ ] 8.2 Run the full pytest suite (warnings as errors, coverage ratchet; raise `fail_under` if coverage grew), the browser tests, the Pester suite, `pip-audit`, `openspec validate --all --strict` and `docs-check`; verify all pass locally and in CI, and that no process or temporary panel is left running.
- [ ] 8.3 Run the real panel locally in Spanish and English against a mock server: refused restore, expired session, first login with `admin`, lockout after 5 failures; record the checks in the PR description.

## Workflow follow-up

- Owner tests the update on the production server (language, first login, errors shown).
- Archive the change (`openspec archive panel-foundation`) in a follow-up PR once the server test passes.
- Change 3b (`panel-ui-live`): SSE states, job progress and console, components, step guides, Hub page.
