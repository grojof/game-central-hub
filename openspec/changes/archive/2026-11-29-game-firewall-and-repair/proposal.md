# Proposal

## Why

Players can join only when Windows Firewall lets the game's ports in, and on Windows Server Core
nothing else opens them. Today **only Enshrouded's driver does it**: it runs its own `netsh` in
`pre_start`, for any program, under a name of its own (`GameHub Enshrouded UDP <port>`), and never
removes the rule. Conan Exiles Enhanced and the generic server get nothing. Even so, the deploy
tool tells every operator "the game driver opens the Windows firewall when the game starts"
(found by the documentation audit after change 4). Every driver already declares its ports for the
**How to connect** block (`get_connection`, spec `server-connection`), so the panel can do this
once, the same way for every game, from information it already has. In the owner's words: "deberia
ser para todos o almenos que quede generalizado, robusto y reutilizable para cada cosa".

The same audit found three smaller gaps:

- **No Repair in the panel.** Several panel messages say "Repair the game files", but a full
  validation (a `repair` job, already supported by the jobs and SteamCMD layers) can only be
  started with `manage.py install-game --repair`.
- **The generic server declares no ports**, so it has neither firewall rules nor ports in How to
  connect.
- **`manage.py` still prints Spanish**, which `deploy.bat` relays to the operator, although the
  installer and the deploy tool are English since change 4. The game-hub-driver skill's driver
  template also lacks `server_executable` and `prerequisites`, so a driver copied from it fails the
  contract test.

## What Changes

- **The panel opens Windows Firewall for every game server** from the ports its driver declares,
  before each start.
  - It creates one rule per server and protocol, letting in only the game's executable on those
    ports (owner's choice: program and ports).
  - Rules are recreated on every start, so a changed port is picked up. They are removed when the
    server is deleted, and are named so the panel recognises its own.
  - Windrose declares no ports (players join with the invite code), so it gets no rule.
- **It can be turned off** in **Settings → Network** for operators who manage the firewall
  themselves. It is on by default.
- **A firewall failure never stops a game.** The game starts anyway. The server page then says the
  firewall could not be opened and lists the ports to open by hand, until a later start succeeds.
- **Enshrouded's own firewall code is removed.** The installer removes the old
  `GameHub Enshrouded UDP *` rules, which opened the port to any program.
- **Generic servers get a Ports field** (for example `UDP 7777, TCP 27015`). It is validated, and
  is used both for the firewall and for How to connect. It is a reusable field type that any driver
  can use.
- **A Repair button on the server page.** It starts a full validation (`repair` job) with
  confirmation, on an installed and stopped game, with the same progress, log and refusals as
  Install / Update. The panel messages that say "repair" point to it.
- **`manage.py` messages in English.** The machine-readable lines the deploy tool reads (`ID=`,
  `id|name|...`, `ERROR:`) keep their format. The deploy tool's firewall hint says what the panel
  now does.
- **The driver template** in the game-hub-driver skill gets `server_executable` and
  `prerequisites`. The skill tells drivers never to open the firewall themselves: they declare
  ports.
- Out of scope:
  - outbound rules;
  - firewall profiles other than all (the rule applies to every profile, as the installer's panel
    rule does);
  - ports for the panel itself (the installer already opens them);
  - UPnP or router configuration;
  - a Repair for games without a Steam app;
  - translating `manage.py` into Spanish.

## Capabilities

### New Capabilities

- `game-firewall`: the Windows Firewall rules the panel keeps for each game server. Covers which
  ports, which program, when rules are created, replaced and removed, the setting that turns it
  off, and what happens when a rule cannot be created.

### Modified Capabilities

- `server-connection`: "Each game declares how players connect". A generic server declares the
  ports its operator enters, and is unknown only without them.
- `game-install-jobs`: added "Repair from the server page".
- `panel-installer`: added "Old per-game firewall rules removed".

## Impact

- **Code:**
  - new `core/firewall.py` (rule names, `netsh` calls through one injectable runner, and the ports
    of a server);
  - `core/game_runs.start` (ensure the rules before the launch, and store a notice when that
    fails);
  - `routers/servers.py` (delete, the Repair route answer, the `ports` field type);
  - `drivers/base.py` (`ports` ConfigField type and its parser), `drivers/generic.py`,
    `drivers/enshrouded.py` (firewall code removed);
  - `routers/settings.py` and `templates/partials/network_settings.html` (the setting);
  - `templates/server_detail.html` (Repair button) and `templates/partials/server_controls.html`
    (the firewall notice);
  - a migration adding the notice column to `server_runtime`;
  - `manage.py` messages;
  - `setup/setup-server.ps1` (remove legacy rules) and `setup/deploy.ps1` (the firewall hint);
  - the locales;
  - `.claude/skills/game-hub-driver/assets/driver_template.py`.
- **Config:** new `app.manage_firewall` (boolean, default true). Unmanaged keys are kept as today.
- **Systems:** on the next start of each game, the panel creates its rules. On Server Core this
  means Conan Exiles Enhanced and generic servers become reachable without manual firewall work.
  The next installer run removes the old Enshrouded rules.
- **Docs:**
  - `docs/games.md` (players connect, Repair);
  - `docs/configuration.md` (the setting);
  - `docs/deploy.md` and `docs/adding-drivers.md` (drivers declare ports);
  - `docs/architecture.md`;
  - both skills;
  - CHANGELOG.
