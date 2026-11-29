# Proposal

## Why

After change 3a the panel tells the truth in the operator's language, but it still looks like a
first draft and leaves the operator to work out the next step: a badge says "Stopped" without
saying what to do, nothing tells a new operator the order install → configure → open ports →
start, players have to be told the address by hand, and the settings page mixes paths that only
apply after a restart (one of them, the data folder, makes every server "disappear" on restart)
with ones that apply at once (`analysis/2026-11-28-redesign.md` §2.2, §4.4). The owner asked for a
redesign "elegant and gamer" in the chosen **esports sober** style, and split the rest of change 3
into this change (design and components) and change 3c (live updates).

## What Changes

- **A design system for the whole panel.** One set of design tokens (near-black layered surfaces
  with subtle glass, one violet accent with a soft glow only on what is active, a cyan secondary,
  status colours) in the Tailwind stylesheet; Windows system fonts (Segoe UI Variable for text and
  titles, Cascadia Mono for data) so no font files are shipped; a small set of inline SVG icons.
  Every page and fragment is rebuilt with shared components (cards, buttons, badges, fields,
  alerts, tabs). Dark only, WCAG AA contrast, visible keyboard focus, reduced motion respected,
  usable from a phone.
- **Status with the next step.** Every server state is shown with a plain phrase and what to do
  next (for example "Stopped — start it when you are ready", "Crashed — see why below").
- **Server cards on the dashboard** with state, CPU and memory of the running game, and its
  address; the server page shows the same live figures in its header.
- **Step guide for a new server**: install → configure → open ports → start, with each step
  marked done or pending from the server's real state, until the server has run once.
- **"How to connect" block** on every server page: the local address and the public address, each
  with the port and a **Copy** button, or the invite code for games that use one; the ports to
  forward on the router; and what to check if players cannot join (port forwarding, CGNAT).
- **Public address**: a Settings value (an IP or a DDNS name) or a **Detect** button that asks
  Cloudflare once (`https://1.1.1.1/cdn-cgi/trace`) and stores the result. The panel never asks on
  its own or periodically.
- **Settings reorganised** in sections: Security (password), Network (public address), SteamCMD,
  Paths (each marked "applies after a restart"; changing the data folder requires confirming that
  the database is not moved), Session, and System (disk space of the game and data drives).
- Game drivers declare how players connect (ports with protocol and purpose, or an invite code).

**Out of scope**: live updates through SSE, the live console with its **Live** button, and log
downloads (change 3c; the current polling stays); game profiles and the generic config editor
(change 5); a light theme; telling whether the router forwards the port or the provider uses CGNAT
(it cannot be checked reliably from the server, so the panel only explains what to check); player
counts (no game here exposes them without RCON).

**Operator impact**: the panel looks new and consistent, every badge says what to do next, a new
server shows its four steps, and players' addresses can be copied with one click. Settings say
which changes need a restart, and the data folder can no longer be changed by accident.

## Capabilities

### New Capabilities

- `server-connection`: how players reach a server — the local and public addresses, the ports or
  invite code each game uses, the public address setting and its one-off detection, and the
  connection hints.

### Modified Capabilities

- `panel-ui`: adds the design requirements (consistent components, accessibility: contrast,
  focus, reduced motion, small screens), the state shown with its next step, the dashboard server
  cards with process figures, the new-server step guide and the reorganised settings page.

## Impact

- **Code:** `static/css/input.css` (tokens, components), `tailwind.config.js`, every template and
  partial (new `templates/components/` macros and `templates/partials/icons.html`), route fragments
  in `routers/*.py` moved to partial templates where they are rebuilt, `routers/servers.py`,
  `routers/dashboard.py`, `routers/settings.py`, a new `core/connection.py` (addresses, detection),
  `core/process_stats.py` (CPU/memory of a verified game process), drivers (`get_connection`).
- **Config:** new optional `app.public_address` (written through `save_config`).
- **Dependencies:** none new (`psutil` already gives disk and process figures; detection uses the
  standard library over HTTPS). Icons are copied SVG paths from Lucide (ISC), listed in
  `THIRD_PARTY_NOTICES.md`.
- **Tests:** contrast of the token pairs, reduced-motion rules, components in both languages
  (pseudo-language test), browser tests for copy buttons, keyboard focus and phone width.
- **Docs:** `docs/architecture.md`, `docs/configuration.md` (`public_address`), `docs/games.md`
  (how players connect per game), `docs/adding-drivers.md`, skills, CHANGELOG.
