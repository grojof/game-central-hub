# Spec Delta

## Purpose

Define the security properties of the panel's HTTP surface that must hold regardless of library
versions: what static file requests can reach and what access control depends on.

## ADDED Requirements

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

### Requirement: Multipart uploads are bounded
File upload endpoints SHALL accept well-formed multipart requests and SHALL reject malformed
multipart bodies with a client error, without exhausting memory or CPU.

#### Scenario: Valid backup upload
- **GIVEN** a logged-in administrator
- **WHEN** they upload a valid ZIP backup through the backups upload endpoint
- **THEN** the backup is stored and listed

#### Scenario: Malformed multipart body
- **WHEN** a client sends a request to an upload endpoint with a malformed multipart body (for example a boundary that never closes)
- **THEN** the panel answers with a 4xx status within a bounded time and keeps serving other requests
