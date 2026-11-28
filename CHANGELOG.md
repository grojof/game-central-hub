# Changelog

All notable changes to Game Central Hub are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
will adhere to [Semantic Versioning](https://semver.org/spec/v2.0.0.html) from its first release.

## [Unreleased]

### Security

- Upgraded `starlette` to 1.10.0, `python-multipart` to 0.0.34, `anyio` to 4.16.0 and `idna` to
  3.20, fixing known vulnerabilities: on Windows a crafted static-file URL could make the panel
  connect to a network share and leak the service account's credentials
  (GHSA-wqp7-x3pw-xc5r), a forged `Host` header could bypass the login check, and malformed form
  bodies could exhaust the CPU, including on the public login page. Regression tests now guard
  these properties whatever the library versions. (Absorbed from change 0,
  [#1](https://github.com/grojof/game-central-hub/pull/1); shipped in
  [#4](https://github.com/grojof/game-central-hub/pull/4).)
- Every dependency is installed from a hashed lock file, binary packages only; `pip-audit` checks
  both lock files. ([#4](https://github.com/grojof/game-central-hub/pull/4))

### Added

- `GAMEHUB_CONFIG` environment variable to choose the configuration file; the panel logs which file
  it uses. ([#4](https://github.com/grojof/game-central-hub/pull/4))
- Automated tests: pytest suite (unit, API, CLI and integration with real processes) with a
  coverage minimum, and Pester tests with PSScriptAnalyzer for the setup scripts.
  ([#4](https://github.com/grojof/game-central-hub/pull/4))
- MIT license, security policy, third-party notices and English documentation for the public
  repository. ([#2](https://github.com/grojof/game-central-hub/pull/2))

### Changed

- Python 3.14 is the only supported version. ([#4](https://github.com/grojof/game-central-hub/pull/4))
- Saving settings is atomic: if the configuration file cannot be written, the previous settings are
  kept and the settings page says so. A missing or damaged configuration stops the panel with a
  clear message instead of a traceback. ([#4](https://github.com/grojof/game-central-hub/pull/4))
- Context7 documentation lookups are an optional per-client tool; the repository no longer ships an
  MCP configuration. ([#3](https://github.com/grojof/game-central-hub/pull/3))

### Fixed

- The settings page no longer changes the running configuration when saving fails.
  ([#4](https://github.com/grojof/game-central-hub/pull/4))
- The panel no longer leaks one file handle per game server start.
  ([#4](https://github.com/grojof/game-central-hub/pull/4))

### Removed

- The unused `apscheduler` dependency. ([#4](https://github.com/grojof/game-central-hub/pull/4))
- The WSL/Linux/macOS development guide and `setup/setup-dev.sh`: the panel is Windows only and
  is developed on Windows 11. ([#4](https://github.com/grojof/game-central-hub/pull/4))
