# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Report them privately through
GitHub: open the repository's **Security** tab and choose **Report a vulnerability**. Include:

- what is affected (file, route, script or dependency) and the version or commit;
- how to reproduce it;
- the impact you expect (for example, access without login, code execution on the server,
  credential exposure).

This is a single-maintainer project maintained on a best-effort basis. You can expect an initial
reply within a week. Fixes are made on `main` and credited in the changelog unless you prefer
otherwise.

## Supported versions

Only the latest published version (the newest release, see [docs/releasing.md](docs/releasing.md))
and the latest commit on `main` are supported.

## Updates from the panel

The panel can update itself from this repository's GitHub releases. What protects that path:
- **The source is fixed.** The panel asks only the fixed releases URL of this repository and
  accepts only the asset `game-central-hub-X.Y.Z.zip` of a published `vX.Y.Z` release, downloaded
  over HTTPS from GitHub.
- **The package is verified.** It must match the SHA256 GitHub records for that asset, must not be
  larger than published, and none of its entries may be written outside the folder it is unpacked
  to.
- **A person decides.** Nothing is installed without someone pressing Update and confirming. A
  failed installation puts the previous version back.

What the digest does not prove is who published the release: anyone who controls the owner's
GitHub account, or a tag on `main`, can publish a version that every panel would install as
`LocalSystem` once someone presses Update. The owner keeps two-factor authentication on that
account and protects the version tags ([docs/releasing.md](docs/releasing.md#keep-the-source-trustworthy)).
Reports about any way to make a panel install something else are especially welcome.

## Deployment assumptions

Game Central Hub manages processes on a Windows server and runs as the `LocalSystem` service
account. It is designed to be reachable from a trusted local network or a VPN, behind a changed
admin password and a random `secret_key`. From the internet, the supported setups are a VPN, a
tunnel, or HTTPS through a proxy on the same machine with the panel listening on `127.0.0.1`, as
described in [docs/remote-access.md](docs/remote-access.md). Behind such a proxy the panel trusts
forwarded addresses only from `127.0.0.1`, marks its cookies `Secure` and sends HSTS. Exposing the
panel's own port or WinRM directly to the internet is outside the supported setup. Reports about
weaknesses that matter in the supported setups are especially welcome.
