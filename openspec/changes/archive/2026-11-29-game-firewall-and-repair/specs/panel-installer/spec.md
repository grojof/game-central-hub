# Spec Delta

## ADDED Requirements

### Requirement: Old per-game firewall rules removed
The installer SHALL remove the firewall rules that earlier versions of the Enshrouded driver
created (named `GameHub Enshrouded UDP <port>`, open to any program), because the panel now keeps
its own per-server rules. It SHALL NOT remove any other rule.

#### Scenario: Update over a server with an old rule
- **GIVEN** a server with the rules `GameHub Enshrouded UDP 15637` and `GameHub Enshrouded UDP 17061`
- **WHEN** the installer runs
- **THEN** both rules are gone and the panel's own rule and every other rule are unchanged

#### Scenario: No old rule
- **GIVEN** a server without such rules
- **WHEN** the installer runs
- **THEN** it reports nothing about them and goes on
