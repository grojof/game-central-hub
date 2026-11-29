## MODIFIED Requirements

### Requirement: Access requires a session
The panel SHALL require a valid session for every page and action except the login page, static
files and logging out. Live connections (state updates and the live console) SHALL check the
session themselves when they open and SHALL end when it expires or is ended. A correct login SHALL
start a session kept in an HTTP-only cookie that lasts the configured number of hours. Logging out
SHALL end the session in that browser.

#### Scenario: Correct credentials
- **WHEN** the administrator logs in with the correct username and password
- **THEN** a session cookie marked HTTP-only is set and the dashboard opens

#### Scenario: Expired session
- **GIVEN** a session older than the configured hours
- **WHEN** a page is requested with it
- **THEN** the login page opens

#### Scenario: Log out
- **WHEN** the administrator logs out
- **THEN** the session cookie is removed and requesting a page opens the login page

#### Scenario: Live connection without a session
- **WHEN** a live connection is requested without a valid session
- **THEN** it is refused with status 401 before anything is sent
