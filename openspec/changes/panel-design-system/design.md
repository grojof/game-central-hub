# Design

## Context

- Templates: base, login, account_password, dashboard, server_add, server_detail (with console,
  configuration, backups and mods tabs), settings, system, error, and partials (alert, backup row,
  language selector). Several fragments are still f-strings in `routers/servers.py` (controls,
  job, install progress) and `routers/dashboard.py`. Styling is ad hoc Tailwind classes repeated in
  every template (`bg-slate-800 border border-slate-700 rounded-xl ...`).
- Tailwind v4 built with `tools/tailwindcss.exe` from `static/css/input.css` (`@source` templates
  and `static/js`); the generated `static/css/tailwind.css` is committed. No npm.
- Texts already come from the catalogs (change 3a): every new text is a key in `en.toml`/`es.toml`
  and the pseudo-language test checks every page.
- Process figures: `core/process_manager.get_stats` is legacy (its CPU is always 0: `cpu_percent`
  needs two samples of the same `psutil.Process`); the stored runtime row has the game's pid,
  creation time and exe, and `core/process_watch.matches` verifies the identity.
- Connection data: only Enshrouded implements `get_ports()` (used by `manage.py`); Conan's ports
  are in its config (`Port`, `QueryPort`); Windrose players join with an invite code
  (`ServerDescription.json`, `InviteCode`), no port forwarding.
- The panel is served over plain HTTP on the LAN (decision 8): `navigator.clipboard` exists only in
  secure contexts (HTTPS or `localhost`), so copying from `http://192.168.x.x` needs a fallback.

## Goals / Non-Goals

**Goals:** one design language that the next changes reuse; components whose behaviour is tested
(state phrases, guide, connection block, settings), and design properties that are tested too
(contrast, focus, reduced motion, phone width, no external assets).

**Non-Goals:** a component framework or a JavaScript build step; replacing htmx polling (change 3c);
user-selectable themes.

## Decisions

### D1. Design tokens in Tailwind v4 `@theme`

`static/css/input.css` defines the palette and type as CSS variables in `@theme` (so utilities such
as `bg-surface-2` or `text-accent` exist) — the single source of the design values:

| Token | Value | Use |
|-------|-------|-----|
| `--color-bg` | `#07080c` | page background |
| `--color-surface-1/2/3` | `#0d1017`, `#131722`, `#1a1f2c` | layered cards, raised elements |
| `--color-line` | `#2a3142` | decorative borders (cards, dividers) |
| `--color-control` | `#68728a` | boundaries of fields and buttons (≥ 3:1 on every surface) |
| `--color-text`, `--color-muted`, `--color-faint` | `#e6e8ef`, `#a3abbd`, `#8790a3` | text levels |
| `--color-accent`, `--color-accent-strong` | `#a78bfa`, `#8b5cf6` | violet accent, focus |
| `--color-accent-2` | `#22d3ee` | cyan secondary (data, links) |
| `--color-ok/warn/bad/info` | `#34d399`, `#fbbf24`, `#f87171`, `#38bdf8` | state colours |

Glass is a translucent surface (`background: color-mix(in oklab, var(--color-surface-2) 80%,
transparent)` with `backdrop-filter: blur(10px)`) used only on the sidebar and sticky headers; the
accent glow (`box-shadow: 0 0 0 1px var(--color-accent), 0 0 24px -6px var(--color-accent)`) only on
the active tab, the primary button and running servers. Values are picked so every pair used for
text meets AA on `bg` and `surface-1..3`; a unit test parses `@theme` and checks the declared pairs
(D10). Final values may be tuned at the visual checkpoint (task 2.4) as long as the test passes.

Alternative: CSS-in-Jinja variables or a separate theme file — rejected: Tailwind v4 already turns
`@theme` variables into utilities and keeps one source.

### D2. Components: CSS component classes + Jinja macros

- `@layer components` in `input.css`: `.gh-card`, `.gh-btn` (+ `-primary`, `-danger`, `-ghost`),
  `.gh-badge` (+ state modifiers), `.gh-field`, `.gh-label`, `.gh-help`, `.gh-tab`, `.gh-chip`,
  `.gh-stat`, `.gh-code` (copyable values), each with `:focus-visible` rings
  (`outline: 2px solid var(--color-accent); outline-offset: 2px`).
- `templates/components/*.html`: macros that render them with their accessible markup —
  `button()`, `badge(state)`, `field()`, `card()`, `copy_value(text, label)`, `stat(label, value)`,
  `steps()`, `icon(name)`.
- The f-string fragments (controls, job status, install progress) move to partial templates using
  the macros, so routes keep their behaviour (and tests) but share the design.

Alternative: a UI kit (daisyUI, Flowbite) — rejected: npm/plugins in the build and a generic look;
Web Components — rejected: JavaScript for what server-rendered HTML does.

### D3. Type and icons without downloads

- Text: `"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif`; titles: `"Segoe UI Variable
  Display", "Segoe UI", system-ui` with tighter tracking and weight 600; data and logs: `"Cascadia
  Mono", "Cascadia Code", Consolas, ui-monospace, monospace`. All ship with Windows 11 (the
  operators' PCs); other systems fall back to their system UI fonts. No font files in the repository.
- Icons: about 20 SVG paths copied from Lucide (ISC licence; play, square, rotate, download,
  upload, copy, check, server, cpu, memory, hard-drive, globe, wifi, shield, settings, alert,
  info, chevron, menu, x) in `templates/partials/icons.html` as an `icon(name)` macro, always
  `aria-hidden="true"` next to a text label. Licence noted in `THIRD_PARTY_NOTICES.md`.

Alternative: web fonts (Inter, Space Grotesk, JetBrains Mono) — rejected: font binaries in the
repository or a CDN request from every browser; the system fonts already look modern on Windows.

### D4. State with the next step

`state.<state>.next` keys (English source, Spanish translation) give the next-step phrase; the
badge macro shows the state name, an icon (never colour alone) and the phrase. Not installed →
install it; installing → wait or cancel; stopped → start it; starting → wait; running → players
can join (see how to connect); stopping → wait; crashed → see why below, then start it again.

### D5. Process figures (`core/process_stats.py`)

`figures(row)` returns CPU percent and memory for a runtime row whose pid, creation time and exe
match the live process (`process_watch.matches`), including its child processes; `None` otherwise.
`psutil.Process` objects are cached by `(pid, create_time)` so consecutive polls give real CPU
values (normalised by the number of logical CPUs); entries of ended processes are dropped. The
existing 5-second status poll carries the figures until change 3c.

### D6. Step guide

Derived per server: **install** done when the state is not `not_installed` (skipped for drivers
without a Steam app); **configure** done once a configuration was saved (`config_json` not empty or
the game's config file exists); **ports** done when the operator confirmed it (new
`server_instances.ports_confirmed_at`, migration `0004`; skipped when the driver declares no ports
to forward); **start** done once the server has started (`server_runtime.started_at` set). The guide
disappears once start is done. `POST /servers/{id}/guide/ports` records the confirmation.

### D7. Connection details (`drivers/base.py`, `core/connection.py`)

- Driver contract: `get_connection(install_path, config) -> Connection(ports: list[Port(protocol,
  number, purpose)], invite_code: str | None, known: bool)`. Enshrouded: query port (UDP); Conan:
  game port and query port (UDP); Windrose: the invite code, no ports; generic: unknown. The
  default implementation returns unknown. `get_ports()` becomes a thin wrapper over it for
  `manage.py`.
- `local_addresses()`: IPv4 addresses from `psutil.net_if_addrs()` of interfaces that are up,
  excluding loopback and link-local (169.254/16); when `app.host` is a specific LAN address only
  that one (a loopback `app.host` is ignored: the games listen on the network whatever the panel
  is bound to).
- `public_address` in `config.yaml` (`app.public_address`), validated as an IPv4/IPv6 address or a
  host name (RFC 1123 labels, at most 253 characters); saved through `save_config`.
- Detection: `POST /settings/public-address/detect` → one `urllib.request` HTTPS GET to
  `https://1.1.1.1/cdn-cgi/trace` (TLS verified, 5 s timeout, at most 4 KB read), parse the
  `ip=` line, validate it as a public IP, save it. Errors become a 502 refusal ("could not detect,
  enter it by hand"). Nothing else in the panel calls it.

### D8. Copy buttons on plain HTTP

`panel.js` `copyText(text)`: `navigator.clipboard.writeText` when `window.isSecureContext`,
otherwise a temporary read-only `<textarea>` selected and copied with `document.execCommand('copy')`
(still supported by Chromium and Firefox for user-initiated copies on insecure origins); the
button shows "Copied" (announced via `aria-live`) or, if both fail, selects the text so the
operator can press Ctrl+C.

### D9. Settings page

Sections in this order: Security (password, from 3a), Network (public address + Detect),
SteamCMD, Paths (servers, backups, data — each with an "applies after a restart" chip), Session
(hours and secret key — restart chip), System (disk usage of the drives holding `servers_base` and
`data`, via `psutil.disk_usage`). Saving a different `paths.data` requires the
`confirm_data_move` checkbox; without it the route refuses with 422 and changes nothing. The
system page keeps its CPU/RAM charts restyled.

### D10. Testing

- **Unit:** token contrast (parse `@theme` from `input.css`, compute WCAG ratios for the declared
  text/background and boundary pairs), reduced-motion rules present for every animation in
  `input.css`, state next-step keys for every state, guide derivation, `local_addresses()` with
  faked interfaces, public address validation, detection parsing (fake HTTP response), driver
  `get_connection` per driver.
- **API:** connection block content, detect endpoint (fake opener: success, timeout, garbage),
  a guard that fails any outgoing socket from tests that do not detect (spec "No call without the
  button"), settings sections and the data folder confirmation, process figures with a real mock
  game process.
- **Shared components:** a test renders every page and fails on any `<button>`, text `<input>`,
  `<select>` or `<textarea>` without a `gh-` class, and on any `src`/`href` that is not relative
  (spec "No external assets").
- **Browser (Edge):** copy buttons (secure origin and the fallback with `navigator.clipboard`
  removed by an init script), keyboard focus visible (computed outline on Tab), reduced motion
  (emulated media: no running animations), phone width (no horizontal scroll at 375 px) on every
  page, and screenshots of the main pages attached to the PR.
- The pseudo-language test covers every new text.

## Security

- **Outgoing request:** only the Detect button, to a fixed URL, HTTPS with certificate
  verification, short timeout and bounded read; the response is parsed as text and validated as a
  public IP before it is saved or shown (no HTML). The service is LocalSystem, so no user input
  ever reaches the URL.
- **Inputs:** public address validated (IP or host name) before saving; it is rendered escaped and
  copied as text. The ports confirmation is a POST that only sets a timestamp.
- **Clipboard:** written only from a click on a copy button.
- **Process figures:** read only from a process whose identity matches the stored one (no pid
  reuse); nothing is killed or changed.
- **No external assets:** fonts and icons are local, so the panel works offline and leaks no
  requests to third parties.

## Risks / Trade-offs

- [Segoe UI Variable missing on older Windows] → it falls back to Segoe UI; the layout uses no
  font-specific metrics.
- [`execCommand('copy')` is deprecated] → used only as the insecure-context fallback; if it fails
  the value is selected for Ctrl+C. A browser test covers the fallback.
- [Glass (`backdrop-filter`) is costly on weak GPUs] → only on two elements, and opaque under
  `prefers-reduced-transparency`.
- [Visual taste] → a checkpoint (task 2.4) shows the owner screenshots of the dashboard and the
  server page before every page is converted.
- [Migration `0004` adds a column] → automatic `.bak` copy as before; rollback restores
  `hub.db.0003.bak`.

## Migration Plan

Deploy as usual. The database upgrades to `0004` (copy `hub.db.0003.bak`). No new dependency, no
PowerShell change, nothing to do on Windows Server Core (the browsers are on the operators' PCs).
`app.public_address` is optional and absent until set. Rollback: previous commit with `deploy.bat`
and restore `hub.db.0003.bak` with the service stopped.

## Open Questions

- Exact colour values may move at the visual checkpoint; the contrast test bounds the choice.
