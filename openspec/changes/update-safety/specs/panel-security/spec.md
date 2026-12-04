# Spec Delta

## ADDED Requirements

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
