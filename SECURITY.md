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

The project is pre-release: only the latest commit on `main` is supported.

## Deployment assumptions

Game Central Hub manages processes on a Windows server and runs as the `LocalSystem` service
account. It is designed to be reachable only from a trusted local network or a VPN, behind a
changed admin password and a random `secret_key`. Exposing the panel or WinRM directly to the
internet is outside the supported setup. Reports about weaknesses that matter in that supported
setup are especially welcome.
