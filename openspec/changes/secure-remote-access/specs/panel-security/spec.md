# Spec Delta

## ADDED Requirements

### Requirement: Cookies stay on HTTPS when the panel is reached over HTTPS
When a request reached the panel over HTTPS through a proxy on the same machine, the session and
language cookies the panel sets SHALL be marked `Secure`, so the browser never sends them over plain
HTTP. On plain HTTP (the local network) they SHALL work as before.

#### Scenario: Behind the local HTTPS proxy
- **GIVEN** a login request that arrives from 127.0.0.1 with `X-Forwarded-Proto: https`
- **WHEN** the login succeeds
- **THEN** the session cookie has `Secure`, `HttpOnly` and `SameSite=Lax`

#### Scenario: Local network
- **GIVEN** a login request over plain HTTP from another computer of the network
- **WHEN** the login succeeds
- **THEN** the session cookie has no `Secure`, so the panel keeps working over HTTP

### Requirement: Only a proxy on the same machine is trusted for the client's address and scheme
The panel SHALL take the client's address and scheme from `X-Forwarded-For` and `X-Forwarded-Proto`
only when the request comes from 127.0.0.1, whatever the environment variables of the machine say.
Requests from any other address SHALL be judged by the address they come from.

#### Scenario: Login attempts behind the proxy
- **GIVEN** failed logins that arrive from 127.0.0.1 with `X-Forwarded-For: 203.0.113.7`
- **WHEN** they reach the limit
- **THEN** the address 203.0.113.7 is locked, not 127.0.0.1

#### Scenario: A forged header from the network
- **GIVEN** a request from another computer of the network with `X-Forwarded-For: 127.0.0.1` and `X-Forwarded-Proto: https`
- **WHEN** the panel handles it
- **THEN** it uses the computer's own address and plain HTTP

#### Scenario: The environment cannot widen the trust
- **GIVEN** the machine has `FORWARDED_ALLOW_IPS=*`
- **WHEN** the panel is started with `run.py`
- **THEN** it still trusts forwarded headers only from 127.0.0.1

### Requirement: Security headers on every answer
Every answer of the panel SHALL carry `X-Content-Type-Options: nosniff`, `Referrer-Policy:
same-origin`, `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors 'none'`. Answers
to requests that came over HTTPS SHALL also carry `Strict-Transport-Security: max-age=31536000`.

#### Scenario: A page over plain HTTP
- **WHEN** any page, file or partial is requested over plain HTTP
- **THEN** the answer has the four headers and no `Strict-Transport-Security`

#### Scenario: A page over HTTPS
- **WHEN** a page is requested through the local proxy over HTTPS
- **THEN** the answer also has `Strict-Transport-Security: max-age=31536000`

#### Scenario: Live updates keep working
- **WHEN** a live update stream (SSE) is opened
- **THEN** it streams as before and carries the headers

#### Scenario: Error pages too
- **WHEN** an unexpected error produces the panel's error page
- **THEN** that answer also carries the four headers

#### Scenario: Logging out behind the proxy
- **GIVEN** a session opened through the local HTTPS proxy
- **WHEN** the operator logs out
- **THEN** the cookie that deletes the session is also marked `Secure`
