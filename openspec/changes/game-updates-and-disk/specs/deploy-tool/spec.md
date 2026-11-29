# Spec Delta

## ADDED Requirements

### Requirement: Updating says running games keep running
When the deploy tool updates a panel while game servers are running, it SHALL say that they keep
running while the panel restarts. It SHALL NOT tell the operator to stop them first.

#### Scenario: Update with a game running
- **GIVEN** a server with a game running
- **WHEN** the operator chooses to update the panel
- **THEN** the tool lists the running games and says they keep running while the panel restarts
