# panel-security Specification

## Purpose

Define the security properties of the panel's HTTP surface that must hold regardless of library
versions: what static file requests can reach and what access control depends on.

## Requirements

### Requirement: Static files stay inside the static folder
Requests under `/static/` SHALL only ever return files located inside the panel's static folder.
Paths that escape it, including `..` traversal, absolute paths and Windows UNC paths in any
encoding, SHALL be rejected without the server opening any file or network share outside the
static folder.

#### Scenario: Normal static file
- **WHEN** a client requests `/static/js/htmx.min.js`
- **THEN** the file is returned with status 200

#### Scenario: Traversal attempt
- **WHEN** a client requests a `/static/` path that uses `..` segments (plain or percent-encoded) to leave the folder
- **THEN** the response is 404 or 400 and no file outside the static folder is read

#### Scenario: UNC path attempt
- **WHEN** a client requests a `/static/` path that encodes a Windows UNC path such as `\\host\share\file`
- **THEN** the response is 404 or 400 and the server does not attempt to open the network path

### Requirement: Access control ignores client-controlled host information
Whether a request is treated as public or requires a logged-in session SHALL be decided from the
actual request path only. Client-controlled headers such as `Host`, `X-Forwarded-Host` or
`X-Forwarded-Prefix` SHALL NOT change that decision.

#### Scenario: Forged Host header
- **GIVEN** a client without a session
- **WHEN** it requests a protected page with a `Host` header crafted to make the path look public (for example containing `/login` or `/static`)
- **THEN** the panel redirects it to the login page and does not serve the protected page

#### Scenario: Forwarded headers
- **GIVEN** a client without a session
- **WHEN** it requests a protected page with `X-Forwarded-Host` or `X-Forwarded-Prefix` headers
- **THEN** the panel redirects it to the login page

### Requirement: Form and upload parsing is bounded
Endpoints that parse form bodies (url-encoded forms such as the public login, and multipart file
uploads) SHALL accept well-formed requests and SHALL reject malformed or pathological bodies as
malformed (400) or answer them, in bounded time, without exhausting CPU or memory, and keep
serving other requests.

#### Scenario: Valid backup upload
- **GIVEN** a logged-in administrator
- **WHEN** they upload a valid ZIP backup through the backups upload endpoint
- **THEN** the backup is stored and listed

#### Scenario: Oversized multipart part header
- **WHEN** a client sends a multipart body whose part has an oversized header value
- **THEN** the panel rejects it as malformed with status 400 without processing the upload, and keeps serving other requests

#### Scenario: Pathological url-encoded form
- **GIVEN** a client without a session
- **WHEN** it posts to the login form a large url-encoded body made of `;`-separated fields (for example `a;` repeated hundreds of thousands of times)
- **THEN** the panel answers within a bounded time (seconds, not tens of seconds) and keeps serving other requests

### Requirement: Outgoing HTTPS trusts what Windows trusts
The panel's own HTTPS requests SHALL verify certificates the way Windows does, through the Windows
certificate store and its on-demand root updates, so that a site Windows trusts is trusted even when
its root certificate is not installed yet. These requests are the public address detection, the
update check and download, and the SteamCMD download. They SHALL NOT skip verification, and they
SHALL NOT use a certificate bundle of their own.

#### Scenario: Root certificate not installed yet
- **GIVEN** a freshly installed Windows Server whose certificate store does not yet hold the root of a site's certificate, and Windows can fetch it
- **WHEN** the panel detects the public address or checks for an update
- **THEN** the request succeeds as it does in a Windows browser

#### Scenario: Certificate not trusted
- **WHEN** a site's certificate is not trusted by Windows (expired, wrong name, unknown issuer)
- **THEN** the request fails with the certificate error, and nothing is downloaded or used
