# Design

## Context

- **Firewall today.** Only `drivers/enshrouded.py` touches the firewall. `pre_start` calls
  `_ensure_firewall_rule`, which runs `netsh advfirewall firewall show rule name=GameHub Enshrouded
  UDP <port>`. If the rule is absent, it runs `add rule ... protocol=UDP localport=<port>`, with no
  program filter. The rule is never updated or removed, and its name carries the port, so a changed
  port leaves the old rule behind.
- **What the drivers declare.** Every driver declares its ports through `get_connection(install_path,
  config) -> Connection(ports=(Port(protocol, number, purpose), ...), invite_code, known)`, which
  drives the How to connect block (`core/connection.py`, spec `server-connection`):
  - Enshrouded: UDP query;
  - Conan Exiles Enhanced: UDP game and query;
  - Windrose: an invite code, no ports;
  - generic: unknown.
- **How a game starts.** `core/game_runs.start` runs `driver.pre_start`, then `get_start_command`,
  then `game_process.launch(command)` (detached). The panel runs as LocalSystem (the installer's
  WinSW service), which may change the firewall. In development it is a normal user, who may not.
- **Repair.** `core/server_service.JOB_KINDS` already includes `repair`, `POST
  /servers/{id}/install` accepts `kind=repair`, and the SteamCMD layer validates on repair (spec
  `game-install-jobs` "Full validation only when needed"). The server page only has **Install /
  Update** (`confirmInstall()` posts without a kind).
- **`manage.py`.** It prints Spanish sentences, which `deploy.ps1` relays verbatim. The deploy tool
  parses only `ID=<n>`, `<id>|<name>|<driver>|<path>`, `<name>|<display>|<app id>`,
  `UDP|TCP <n> ...` and the `ERROR:` prefix.

## Goals / Non-Goals

**Goals:**

- One firewall mechanism for every game, fed by what drivers already declare.
- Least privilege: the game's executable, on its ports only.
- Idempotent and self-healing: every start converges the rules to the current configuration.
- Never block a start.
- Clean up on delete, and remove the legacy Enshrouded rules.
- A Repair button reusing the existing job path.
- Generic ports as a reusable field type.
- `manage.py` in English.

**Non-Goals:**

- Outbound rules, per-profile rules, the panel's own port (the installer already handles it).
- UPnP or the router.
- Removing rules when firewall management is turned off.
- Repair for non-Steam games.

## Decisions

### D1. `core/firewall.py`, on `netsh` through one injectable runner

**What the module offers:**

- `rule_name(server_id, protocol)` returns `Game Central Hub - server <id> (<UDP|TCP>)`. The
  installer's panel rule is `Game Central Hub (<service>)`, so the two never collide, and the
  server id is stable across renames.
- `ensure(server_id, program, ports) -> FirewallResult` deletes both protocol rules of the server,
  then adds one rule per protocol present:

  ```
  netsh advfirewall firewall add rule name=<name> dir=in action=allow enable=yes profile=any
        program=<absolute exe> protocol=<UDP|TCP> localport=<n1,n2,...>
  ```

  It returns `ok`, or `failed` with the ports and the exit code or exception. Delete answers 1 when
  nothing matches, which is not a failure.
- `remove(server_id)` deletes both rules and returns whether they are gone, checked with `show rule`.
- `RUNNER`, a module-level `subprocess.run` wrapper (list arguments, `capture_output`, a 15 s
  timeout, `CREATE_NO_WINDOW`), is the only place a process runs.

**How tests stay away from the real firewall.** An autouse fixture replaces `RUNNER` with one that
fails the test. A `firewall` fixture records commands and answers chosen exit codes. This mirrors
`no_outgoing_connections`.

**Why delete-then-add instead of show-and-compare.** It is the simplest way to guarantee "exactly
the current ports and program", and it is cheap: four `netsh` runs of about 50 ms each per start.

**Why not:**

- *PowerShell NetSecurity cmdlets*: about 1 s to start PowerShell for each call. Change 4 also
  showed that a PowerShell started from another environment may not load its modules.
- *The COM `HNetCfg.FwPolicy2` through pywin32*: a new compiled dependency.
- *A rule per port*: more rules for the same effect.
- *Port-only rules (as today)*: the owner chose program plus ports.

### D2. Which ports and which program

**The ports.** They come from `driver.get_connection(install_path, config).ports`, grouped by
protocol, with duplicates dropped and sorted. Nothing else is guessed.

**The program.** It is the first element of the start command, resolved in this order:

1. absolute and existing;
2. relative to the install folder (the launch cwd);
3. `shutil.which`.

An executable that cannot be resolved means no rule and a notice (spec scenario "Executable not
found"). The rule covers the process the panel launches. A wrapper that spawns another exe would not
be covered, which is why drivers launch the real server binary (skill rule 5; the Windrose driver
already avoids its wrapper).

### D3. When: in `game_runs.start`, never blocking

**The order in `start`:**

1. `get_start_command` runs;
2. `firewall.ensure` runs, when management is on and the driver declares ports;
3. the game is launched.

`driver.pre_start` stays for the drivers' own preparations. Enshrouded's no longer touches the
firewall.

**What happens with the result:**

- the outcome goes to the run log;
- `failed` stores a notice;
- `ok`, or management off, clears it.

Exceptions from the firewall module are caught and become `failed`. `start` gains a
`firewall_enabled: bool` parameter, read by the route from `config["app"].get("manage_firewall",
True)`.

**Delete.** `routers/servers.delete_server` calls `firewall.remove` after stopping the game, when
management is on, and logs a failure without refusing the deletion.

### D4. The notice: one stored message, shown with the controls

**Storage.** A migration (`0005`) adds `server_runtime.notice` (text: a stored catalog message,
like `last_reason`). `game_runs.start` sets it to `message("firewall.failed", ports="UDP 7777,
27015")` or clears it.

**Display.** `partials/server_controls.html` renders the notice under the state with a warning icon
and text. It travels with the live status fragment, so it appears and disappears without reload.

**The connect block.** With management off, it says the panel does not open the ports
(`connect.firewall.off`). With management on and a failure, the notice is enough.

**Why not:**

- *A toast after Start*: lost on reload, and not shown when the start came from the dashboard.
- *Reusing `last_reason`*: that is the crash reason, and it is cleared on start.

### D5. The setting

**Storage.** `app.manage_firewall` (boolean, default true when missing) in `config.yaml`, written
with `panel_config.save_config` like `public_address`.

**The form.** **Settings → Network** gains a checkbox form `POST /settings/firewall` that swaps the
network card. Its texts: `settings.network.firewall`, `.firewall_help`, `.firewall_saved`. The help
says what the panel does and that, with it off, the operator opens the ports. Turning it off removes
nothing (a non-goal): the help says existing rules stay until the server is deleted or the operator
removes them.

### D6. `ports` field type, used by the generic driver

**The field type.** `ConfigField(type="ports")` holds text such as `UDP 7777, TCP 27015`.
`drivers/base.parse_ports(text) -> tuple[Port, ...]`:

- accepts `UDP|TCP` (any case), a space, then a number from 1 to 65535;
- separates entries with commas;
- raises `ValueError` on anything else.

**Saving.** `routers/servers` validates the type on save and stores the normalised text, or answers
422 with `server.config.invalid_ports` naming the field (spec scenario "Invalid ports"). The form
renders it as a text input with a placeholder.

**The generic driver.** It gains `ports` (label "Ports", help text). Its `get_connection` returns
the parsed ports with `known=True` when the field is non-empty, and stays unknown otherwise. The
unknown message (`connect.unknown`) now also says to enter the ports in the configuration.

### D7. Repair button

**The button.** `#btn-repair` (icon `wrench`, added to `tools/build_icons.py` and
`partials/icons.html`, or the existing `rotate-cw` if `wrench` is not in the Lucide set) sits next
to Install / Update for drivers with `steam_app_id`. `confirmRepair()` asks `js.repair.confirm`
(full validation, can take long, does not change saves) and posts `kind=repair` through `act()`,
with the same progress container as `confirmInstall()`.

**When it is enabled.** `refreshActionBtns` enables it only when the state is `stopped` or
`crashed` and no job is active, the same markers Install uses. Not installed means the button is
disabled; the server-side refusals still apply.

**Messages.** The `exit.*` and `steamcmd.*` messages that say "Repair the game files" now say "Use
Repair on the server page" (both catalogs).

### D8. Legacy rules removed by the installer

`setup-server.ps1` gains `Remove-LegacyGameFirewallRule`: `Get-NetFirewallRule -DisplayName
'GameHub Enshrouded UDP *' -ErrorAction SilentlyContinue | Remove-NetFirewallRule`. It runs in the
switch phase, next to `Add-PanelFirewallRule`, and reports the number removed. It is best-effort: a
failure is a warning. `Get-NetFirewallRule` joins the Pester barrier.

### D9. `manage.py` in English

Every operator sentence is translated, keeping meaning and the "what happened + what to do" shape.
The machine-readable lines are unchanged, and `tests/cli` pins them. The deploy tool's firewall hint
becomes: "The panel opens these ports in Windows Firewall when the game starts (Settings > Network
turns that off)".

### D10. Driver template and skill

**The template.** `assets/driver_template.py` gets:

- `server_executable`;
- `requires = ["steamcmd"]`;
- `prerequisites = ("vc_runtime",)`;
- a `get_connection` example.

A unit test loads the template as a module and runs the driver contract checks on it, so it cannot
drift again.

**The skill.** It gains the rule "never open the firewall: declare ports in `get_connection`".

### D11. Testing

**pytest.**

- `tests/unit/test_firewall.py`, with the fake runner:
  - the exact `netsh` arguments;
  - grouping by protocol;
  - delete-then-add;
  - delete answering 1 is fine;
  - add failing gives `failed` with the ports;
  - an exception gives `failed`;
  - `remove`;
  - program resolution (absolute, relative to the install folder, PATH, missing).
- `tests/integration/test_game_runs*`:
  - start ensures rules before the launch;
  - a failure still starts the game, stores the notice and writes it in the run log;
  - a later success clears it;
  - management off makes no `netsh` call;
  - Windrose makes no call;
  - Enshrouded's `pre_start` makes no call.
- **API:**
  - delete removes the rules, and its failure still deletes;
  - the setting saves and swaps the card, and the default is on;
  - the notice is rendered in EN and ES;
  - connect says "not opened by the panel" when off;
  - Ports field validation (422) and normalisation;
  - generic connection with ports;
  - the Repair route with `kind=repair` creates a repair job, is refused while running (409), and
    is not offered for generic.
- **Browser:** the Repair button is enabled only when stopped; confirm then a job; cancel then
  nothing.
- **`test_driver_template.py`.**
- **`tests/cli`:** the English messages and the unchanged machine lines.
- The migration test pattern of `0004`.

**Pester.** `Remove-LegacyGameFirewallRule` removes only matching rules (mocked); the deploy hint
text.

**`installer-e2e`.** The e2e generic mock server gets Ports `UDP 27999`. After it starts, the rule
`Game Central Hub - server <id> (UDP)` exists with program `<root>\python\python.exe` and local
port 27999. After deleting the server, it is gone. This is the real `netsh` check, including the
quoting of a program path.

## Risks / Trade-offs

- **`netsh` argument quoting.** `subprocess` quotes a whole `program=C:\Path With Space\x.exe`
  token.
  - **Task 1.1** ran on a non-elevated dev session, because the session was not elevated. With a
    program path that contains spaces, the add command reached the permission check ("requires
    elevation"), while a bogus argument got a syntax error, so the quoted token parses. Creating a
    rule for real is checked in `installer-e2e` (task 8.1).
  - **Exit codes.** `netsh` answers 1 both for "no rule matches" and for "requires elevation". So
    `ensure` judges by the result of `add`, and `remove` confirms with `show rule` (1 = absent)
    that the rule is gone, rather than trusting the delete's exit code.
- **Program filter vs wrapper launchers.** A driver that launches a wrapper gets a rule for the
  wrapper. This is mitigated by skill rule 5 and the existing drivers. A future driver with an
  unavoidable wrapper can declare its real executable.
- **Rules accumulate if management is turned off and servers are later deleted.** They are named by
  server id and harmless. Turning management back on and deleting would not remove them for already
  deleted servers. This is accepted, and documented in the setting's help.
- **Dev machines without admin rights** get the notice on every start. That is correct behaviour,
  and the notice says what to do.

## Migration Plan

- **Panel update:**
  - migration `0005` adds `server_runtime.notice` (nullable), with a `.bak` copy as usual;
  - `app.manage_firewall` defaults on;
  - the next start of each game creates its rules.
- **Installer:** the next run removes the `GameHub Enshrouded UDP *` rules.
- **Rollback to the previous version:**
  - the extra column is ignored (it is nullable);
  - the panel's per-server rules stay, and are harmless;
  - the old Enshrouded driver would add its rule again on start.

## Security

- **Least privilege.** Inbound allow only for the game's executable on the declared ports, which is
  stricter than today's Enshrouded rule (any program).
- **Inputs.**
  - Ports come from drivers (validated with `valid_port`) or from the generic field (validated by
    `parse_ports`, 1-65535, UDP or TCP only).
  - The program path is resolved to an existing file.
  - `netsh` gets list arguments, never a shell string.
  - Rule names use only the integer server id and the protocol.
- **LocalSystem.** The panel already runs as LocalSystem. Changing the firewall needs it, and is
  limited to rules whose names it owns: delete only by exact name.
- **No new network access.**

## Open Questions

- **Is `wrench` in the pinned Lucide set?** Yes (checked in task 5.2): Repair uses it.
