# Spec Delta

## MODIFIED Requirements

### Requirement: Each game declares how players connect
Every game driver SHALL declare how players reach its server: the ports with their protocol and
purpose read from the server's own configuration, an invite code, or that it is unknown. A generic
server SHALL declare the ports its operator entered in its Ports field. The panel SHALL show what
the driver declares and SHALL NOT guess ports.

#### Scenario: Game with a configured port
- **GIVEN** an Enshrouded server whose configuration sets the query port to 17061
- **WHEN** its connection details are requested
- **THEN** they list UDP 17061 as the port players use

#### Scenario: Game that uses an invite code
- **GIVEN** a Windrose server whose configuration holds an invite code
- **WHEN** its connection details are requested
- **THEN** they show the invite code and no port to forward

#### Scenario: Unknown connection
- **GIVEN** a generic server whose Ports field is empty
- **WHEN** its connection details are requested
- **THEN** they say the panel does not know the game's ports and to enter them in the server's configuration or check the game's documentation

#### Scenario: Generic server with ports
- **GIVEN** a generic server whose Ports field is `UDP 7777, TCP 27015`
- **WHEN** its connection details are requested
- **THEN** they list UDP 7777 and TCP 27015

#### Scenario: Invalid ports
- **WHEN** the operator saves a generic server's configuration with the Ports field `UDP 70000, SCTP 5`
- **THEN** nothing is saved and the form says, in the reader's language, that each entry must be UDP or TCP followed by a port from 1 to 65535
