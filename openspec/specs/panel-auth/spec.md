# panel-auth Specification

## Purpose

Define how the single administrator logs in and out of the panel, how long a session lasts and
when it ends, the mandatory password change while the default password is in use, changing the
password from the panel, and the limit on failed login attempts.

## Requirements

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

### Requirement: Login failures do not reveal usernames
A wrong username and a wrong password SHALL get the same answer (status 401 and a message saying
the username or password is wrong) in comparable time, so the answer does not reveal which
usernames exist.

#### Scenario: Wrong password and unknown user answer alike
- **WHEN** a login is attempted once with the right username and a wrong password, and once with a username that does not exist
- **THEN** both answers have status 401 and the same message, and both check a password hash (neither returns early)

### Requirement: The default password must be replaced before use
While the administrator's password is the configured default password, or the account is marked
as needing a new password, a successful login SHALL lead only to the password change page; every
other page and action SHALL lead there, background requests taking the whole page there. Once a
valid new password is set the panel SHALL be usable normally; setting the password with
`manage.py secure` SHALL count as replacing it.

#### Scenario: First login with the default password
- **GIVEN** a new installation whose administrator still has the default password
- **WHEN** the administrator logs in with it
- **THEN** the password change page opens, and opening the dashboard or any server page leads back to it

#### Scenario: Actions blocked until the password is changed
- **GIVEN** a session that still has to replace the default password
- **WHEN** it sends an action such as starting a server
- **THEN** the action is not performed and the browser is taken to the password change page

#### Scenario: Password replaced
- **WHEN** a valid new password is set
- **THEN** the dashboard opens, the default password no longer logs in and the new one does

#### Scenario: Password already set with manage.py
- **GIVEN** an administrator whose password was set with `manage.py secure`
- **WHEN** they log in
- **THEN** the dashboard opens without asking for a password change

### Requirement: New passwords follow the same rules everywhere
A new password, whether set in the mandatory change or from the settings page, SHALL have at
least 8 characters, SHALL differ from the default password and from the current one, and SHALL be
typed twice identically. A refused change SHALL leave the old password working.

#### Scenario: Weak or repeated new password
- **WHEN** the new password is shorter than 8 characters, equals the default password, equals the current one, or the two entries differ
- **THEN** the change is refused with status 422 and a message saying which rule failed, and the old password still works

### Requirement: Changing the password from the panel
The settings page SHALL let the logged-in administrator change their password by giving the
current password and the new one twice. A successful change SHALL end every other session of that
account and keep the current one.

#### Scenario: Change with the right current password
- **GIVEN** the administrator logged in from two browsers
- **WHEN** they change the password from one of them giving the right current password
- **THEN** the change succeeds, that browser stays logged in and the other browser's next request opens the login page

#### Scenario: Wrong current password
- **WHEN** the current password given is wrong
- **THEN** the change is refused with status 422, the password is unchanged and the failure counts as a failed login attempt

### Requirement: Failed logins lock the username for that address
After 5 failed login attempts for the same username from the same address within 15 minutes, the
panel SHALL refuse further attempts for that username from that address for 15 minutes, even with
the right password, answering with status 429 and a message saying when to try again. Other
addresses SHALL NOT be affected. A successful login SHALL clear that username's failures for that
address. The counts MAY reset when the panel restarts.

#### Scenario: Sixth wrong attempt
- **GIVEN** 5 failed attempts for `admin` from one address in the last 15 minutes
- **WHEN** a sixth attempt arrives from that address, even with the right password
- **THEN** it is refused with status 429 and a message with the time to retry

#### Scenario: Other address unaffected
- **GIVEN** `admin` locked for one address
- **WHEN** the right password is used from another address
- **THEN** the login succeeds

#### Scenario: Lock ends
- **GIVEN** a lock that started 15 minutes ago
- **WHEN** the right password is used from the locked address
- **THEN** the login succeeds

#### Scenario: Success clears the count
- **GIVEN** 4 failed attempts for `admin` from one address
- **WHEN** the right password is used, and later 4 more attempts fail
- **THEN** the address is not locked

### Requirement: Failed logins lock a noisy address
More than 20 failed login attempts from one address within 15 minutes, whatever the usernames,
SHALL lock that address for 15 minutes with the same answer as a username lock. Every lock SHALL
be written to the panel log with the address and the username.

#### Scenario: Many usernames from one address
- **WHEN** one address fails 21 logins with different usernames within 15 minutes
- **THEN** its next attempt, with any username, is refused with status 429 and the panel log records the lock
