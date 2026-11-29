# game-firewall Specification

## Purpose

Define the Windows Firewall rules the panel keeps for each game server so players can reach it:
which ports and program they let in, when they are created, replaced and removed, how the operator
turns this off, and what happens when a rule cannot be created.

## Requirements

### Requirement: The panel opens the ports each game declares
Before it starts a game server, the panel SHALL make sure Windows Firewall lets in, from any
address, the ports the server's driver declares for players, with their protocol, and only for the
game's executable. Drivers SHALL NOT change the firewall themselves. A server that declares no
ports SHALL get no rule.

#### Scenario: Game with two UDP ports
- **GIVEN** a Conan Exiles Enhanced server whose configuration sets the game port 7777 and the query port 27015
- **WHEN** it starts
- **THEN** an inbound allow rule for UDP 7777 and 27015 exists, limited to the server executable the panel launches

#### Scenario: Ports of two protocols
- **GIVEN** a generic server that declares UDP 7777 and TCP 27015
- **WHEN** it starts
- **THEN** there is one inbound rule for UDP 7777 and one for TCP 27015, both limited to its executable

#### Scenario: Game that declares no ports
- **GIVEN** a Windrose server, whose players join with the invite code
- **WHEN** it starts
- **THEN** the panel creates no firewall rule for it

### Requirement: Rules follow the server's current configuration
The rules of a server SHALL be replaced, not added to, on every start: after a start, the server's
rules SHALL let in exactly its currently declared ports for its current executable. Each rule SHALL
be named so it identifies the panel and the server, and SHALL NOT affect rules the panel did not
create.

#### Scenario: Port changed between two starts
- **GIVEN** an Enshrouded server that was started with query port 15637
- **WHEN** the operator changes the query port to 17061 and starts it again
- **THEN** its rule lets in UDP 17061 and no longer 15637

#### Scenario: Rule removed by hand
- **GIVEN** the operator deleted a server's rule in Windows Firewall
- **WHEN** the server starts again
- **THEN** the rule exists again

#### Scenario: Another program's rule
- **GIVEN** a rule not created by the panel that opens the same port
- **WHEN** a server starts or is deleted
- **THEN** that rule is left unchanged

### Requirement: Rules are removed with the server
When a server is deleted, the panel SHALL remove that server's firewall rules. If removing them
fails, the server SHALL still be deleted and the failure SHALL be written to the panel log.

#### Scenario: Delete a server
- **GIVEN** a server with firewall rules created by the panel
- **WHEN** the operator deletes the server
- **THEN** its rules no longer exist and the rules of other servers are unchanged

#### Scenario: Removal fails
- **GIVEN** removing a server's rules fails
- **WHEN** the operator deletes the server
- **THEN** the server is deleted and the panel log records which rules could not be removed

### Requirement: The operator can turn firewall management off
A setting in Settings › Network SHALL turn the panel's firewall management on or off. It SHALL be
on unless the operator turns it off. While it is off, the panel SHALL neither create nor remove
rules and SHALL show no firewall notice; the server page SHALL say that the ports are not opened by
the panel. The setting SHALL be explained in the reader's language.

#### Scenario: Default
- **GIVEN** a configuration that does not mention firewall management
- **WHEN** a server with declared ports starts
- **THEN** its rules are created

#### Scenario: Turned off
- **GIVEN** the operator turned firewall management off
- **WHEN** a server with declared ports starts or is deleted
- **THEN** no rule is created or removed, and the server page says the panel does not open its ports

### Requirement: A firewall failure does not stop the game
If the panel cannot create a server's rules, it SHALL still start the game, record the failure in
the run log, and show on the server page, until a later start succeeds, that the firewall could
not be opened and which ports and protocols to open by hand, in the reader's language and not by
colour alone.

#### Scenario: Rule cannot be created
- **GIVEN** the panel has no right to change the firewall (for example it does not run as the service)
- **WHEN** a Conan Exiles Enhanced server starts
- **THEN** the game runs, the run log records the failure, and the server page says to open UDP 7777 and 27015 by hand

#### Scenario: Later start succeeds
- **GIVEN** a server page showing that the firewall could not be opened
- **WHEN** the server starts again and its rules are created
- **THEN** the notice is gone

#### Scenario: Executable not found
- **GIVEN** a generic server whose executable cannot be resolved to a file
- **WHEN** it starts
- **THEN** no rule is created and, if the game still starts, the page lists the ports to open by hand
