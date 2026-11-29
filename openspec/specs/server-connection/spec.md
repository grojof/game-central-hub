# server-connection Specification

## Purpose

Define how the panel tells the operator, and through them the players, how to reach each game
server: its local and public addresses with the ports or invite code the game uses, the public
address setting and its one-off detection, and what to check when players cannot join.

## Requirements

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

### Requirement: How to connect block
Every server page SHALL show how to connect: the local address (each IPv4 address of the machine
reachable on the local network) and the public address, each joined with the game's port, and the
invite code when the game uses one, each with a button that copies it. It SHALL list the ports to
forward on the router.

#### Scenario: Copy the local address
- **GIVEN** an Enshrouded server on a machine with local address 192.168.1.20 and port UDP 17061
- **WHEN** the operator presses the copy button next to the local address
- **THEN** exactly `192.168.1.20:17061` is in the clipboard (no scheme such as `http://`, no protocol name, no spaces) and the button confirms it

#### Scenario: Copy the public address
- **GIVEN** the public address `mygames.duckdns.org` (or `203.0.113.7`) and port UDP 17061
- **WHEN** the operator presses its copy button
- **THEN** exactly `mygames.duckdns.org:17061` (or `203.0.113.7:17061`) is in the clipboard; an IPv6 address is copied as `[2001:db8::7]:17061`

#### Scenario: No public address yet
- **GIVEN** no public address set
- **WHEN** a server page is opened
- **THEN** the block shows how to set or detect the public address instead of an empty value

#### Scenario: Loopback and link-local addresses
- **GIVEN** a machine with 127.0.0.1 and 169.254.x.x addresses besides its LAN address
- **WHEN** the local addresses are shown
- **THEN** only the LAN address is listed

### Requirement: Public address setting
The operator SHALL be able to set the public address as an IP address or a host name (for example
a DDNS name) in the settings. An invalid value SHALL be refused with status 422 and nothing saved.
An empty value SHALL clear it.

#### Scenario: DDNS name
- **WHEN** the operator saves `mygames.duckdns.org` as public address
- **THEN** the connection block shows `mygames.duckdns.org:<port>`

#### Scenario: Invalid value
- **WHEN** the operator saves `http://x y` as public address
- **THEN** the response has status 422 naming the field and the previous value is kept

### Requirement: Public address detected only on request
The panel SHALL find out its public IP address only when the operator presses Detect, by one HTTPS
request to `https://1.1.1.1/cdn-cgi/trace` with a short timeout, and SHALL save the address found
as the public address. It SHALL NOT contact that or any other service on its own, at start or
periodically. A failed detection SHALL say why and change nothing.

#### Scenario: Detect
- **WHEN** the operator presses Detect and the service answers with `ip=203.0.113.7`
- **THEN** `203.0.113.7` is saved as the public address and shown

#### Scenario: No internet
- **WHEN** the operator presses Detect and the request fails or times out
- **THEN** the page says the public address could not be detected and to enter it by hand, and the saved value is unchanged

#### Scenario: No call without the button
- **WHEN** the panel starts and pages are opened without pressing Detect
- **THEN** the panel makes no request to the detection service, verified by a test that fails on any outgoing request

### Requirement: Connection hints
The connection block SHALL explain, in the reader's language, that the listed ports must be
forwarded on the router to this machine's local address for players outside the local network,
and that if players still cannot join the internet provider may be using CGNAT, which the panel
cannot detect.

#### Scenario: Hints shown with ports
- **GIVEN** a server with ports to forward
- **WHEN** its page is opened
- **THEN** the block shows the forwarding hint with the local address and ports, and the CGNAT hint
