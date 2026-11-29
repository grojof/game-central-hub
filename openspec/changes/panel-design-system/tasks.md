## 1. Design values and their tests

- [x] 1.1 Write failing unit tests that parse `@theme` in `static/css/input.css` and check WCAG AA for every declared pair (text levels, accent, state colours on `bg` and `surface-1..3` at 4.5:1; `--color-control` on every surface at 3:1) and that every `animation`/`transition` rule is disabled under `prefers-reduced-motion: reduce` (scenarios "Contrast of the design values", "Reduced motion"); verify they fail.
- [x] 1.2 Add the tokens of D1 to `@theme`, the system font stacks of D3, the glass and glow utilities (opaque under `prefers-reduced-transparency`) and the reduced-motion block; rebuild `tailwind.css`; verify the tests of 1.1 pass.
- [x] 1.3 Write failing tests for the shared-components rule (every `<button>`, text `<input>`, `<select>` and `<textarea>` on every page has a `gh-` class; no absolute `src`/`href`) (scenarios "Shared components everywhere", "No external assets"), listing the pages not converted yet as expected failures that must be removed as each page is converted; verify they run.
- [x] 1.4 Add the component classes of D2 (`gh-card`, `gh-btn*`, `gh-badge*`, `gh-field`, `gh-label`, `gh-help`, `gh-tab`, `gh-chip`, `gh-stat`, `gh-code`) with `:focus-visible` rings, the Jinja macros in `templates/components/` and the `icon()` macro with the Lucide paths of D3 (licence in `THIRD_PARTY_NOTICES.md`); verify a macro test renders each component in both languages.

## 2. Layout, dashboard and the visual checkpoint

- [x] 2.1 Rebuild `base.html` (glass sidebar, header with the language selector, `#alerts` region kept, menu button on small screens) and `login.html`/`account_password.html` with the components; verify the existing API and browser tests still pass and the pages leave the expected-failure list.
- [x] 2.2 Write failing tests for the state badge with its next step (every state has `state.<s>.next` in both catalogs, the badge shows name, icon and phrase; crashed points to the reason) and implement the badge macro and keys (scenarios "Every state has its phrase", "Crashed server"); verify they pass.
- [x] 2.3 Write failing tests for `core/process_stats.py` (figures from a verified mock game process incl. children, cached CPU samples, none for a stopped server or a pid with another identity) and implement it (D5); rebuild the dashboard as server cards (game, badge with next step, address, CPU and memory while running) fed by the existing poll (scenarios "Running server", "Stopped server"); verify the tests pass.
- [x] 2.4 Visual checkpoint: take Edge screenshots of the dashboard (empty, one running, one crashed) and of the login at desktop and phone width, show them to the owner and apply the feedback (token values may change within the contrast test); verify the owner's approval is recorded in the PR.

## 3. Server page

- [x] 3.1 Write failing tests for `get_connection` of every driver (scenarios "Game with a configured port", "Game that uses an invite code", "Unknown connection") and implement it in `drivers/base.py` and the four drivers, with `get_ports()` built on it for `manage.py`; verify `pytest tests/unit` and `tests/cli` pass.
- [x] 3.2 Write failing tests for `core/connection.py` `local_addresses()` with faked interfaces (scenario "Loopback and link-local addresses", specific `app.host`) and implement it; verify they pass.
- [x] 3.3 Write failing API tests for the "How to connect" block (local and public addresses joined with the port, invite code, ports to forward, hints, how to set the public address when missing) (scenarios "No public address yet", "Hints shown with ports") and implement the block on the server page; verify they pass.
- [x] 3.4 Add `copyText()` to `panel.js` (D8) and copy buttons on the block; write browser tests for a secure origin and for the fallback with `navigator.clipboard` removed, checking the clipboard holds exactly `address:port` (scenarios "Copy the local address", "Copy the public address"); verify they pass.
- [x] 3.5 Write failing tests for the step guide derivation and migration `0004` (`server_instances.ports_confirmed_at`, `.bak` copy) (scenarios "New Steam server", "Installed server", "Ports confirmed by the operator", "Server that has run") and implement the guide with `POST /servers/{id}/guide/ports`; verify they pass.
- [x] 3.6 Rebuild the server page header (name, game, badge, CPU/memory), action bar, install progress, crash report and the four tabs with the components, moving the controls/job/progress f-string fragments to partial templates; verify the API, pseudo-language and browser tests pass and the page leaves the expected-failure list.

## 4. Settings, add server and system

- [x] 4.1 Write failing tests for the public address setting (IP, IPv6, DDNS name saved; invalid value 422 naming the field; empty clears it) (scenarios "DDNS name", "Invalid value") and implement it in `routers/settings.py` and `core/config.py` handling; verify they pass.
- [x] 4.2 Write failing tests for detection with a fake opener (success, timeout, non-IP answer, private IP) and a guard fixture that fails any outgoing connection in every other test (scenarios "Detect", "No internet", "No call without the button"); implement `POST /settings/public-address/detect` (D7); verify they pass.
- [x] 4.3 Write failing tests for the settings sections, restart chips, disk usage figures and the data folder confirmation (scenarios "Restart hint", "Disk space", "Data folder changed without confirmation", "Data folder changed with confirmation") and rebuild `settings.html` (D9); verify they pass.
- [x] 4.4 Rebuild `server_add.html`, `system.html` and `error.html` with the components; verify their tests pass and the expected-failure list of 1.3 is empty (removed).

## 5. Accessibility and small screens

- [x] 5.1 Write browser tests: keyboard focus visible on every control of the server page in Tab order (scenario "Keyboard focus"), no running animation with emulated reduced motion (scenario "Reduced motion"), and no horizontal scroll at 375 × 812 on every page with the menu reachable (scenario "Phone width"); fix what they find; verify they pass.

## 6. Documentation and release notes

- [x] 6.1 Update `docs/architecture.md` (design tokens, components and macros, process figures, connection details), `docs/configuration.md` (`app.public_address`, Detect), `docs/games.md` (how players connect to each game) and `docs/adding-drivers.md` (`get_connection`, using the components); run `docs-check`; verify it passes.
- [x] 6.2 Update the `hub-core` skill (use the components and tokens, never hand-styled controls; no external assets; the outgoing-request guard) and the `game-hub-driver` skill (`get_connection`); add the user-visible effects to `CHANGELOG.md`; verify `docs-check` and `openspec validate --all --strict`.

## 7. Final checks

- [x] 7.1 Run the full pytest suite (browser tests included, raise `fail_under` if coverage grew), `pip-audit`, `openspec validate --all --strict` and `docs-check`; verify all pass locally and that every CI workflow (CI and installer-e2e) passes on the PR.
- [x] 7.2 Run the real panel locally in Edge in Spanish and English at desktop and phone width; attach screenshots of every page to the PR and record the checks; verify no leftover processes. (Done: 40 screenshots reviewed locally, checks recorded in the PR; the owner waived attaching the images.)

## Workflow follow-up

- Owner tests the update on the production server (look, cards, how to connect, guide, settings).
- Archive the change (`openspec archive panel-design-system`) in a follow-up PR once the server test passes.
- Change 3c (`panel-live`): SSE status and job, conditional live console with the Live button and auto-pause, log downloads.
