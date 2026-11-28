# Contributing to Game Central Hub

Thanks for your interest. Game Central Hub is a small project run by one maintainer; issues and
pull requests are welcome.

## Before you start

- **Bugs and ideas**: open an issue first describing what happens (or what you want), the game
  involved and your Windows version. For security problems, follow [SECURITY.md](SECURITY.md)
  instead of opening a public issue.
- **Larger changes** (new behaviour, new game support, UI) are planned as an OpenSpec change
  before code is written. The workflow and the quality bar are described in
  [AGENTS.md](AGENTS.md#spec-driven-workflow-and-quality-bar); they apply to people and AI agents
  alike.

## Development

Set up the environment and run the tests as described in
[docs/setup-dev-windows.md](docs/setup-dev-windows.md). Adding a game is covered in
[docs/adding-drivers.md](docs/adding-drivers.md).

A pull request is ready for review when:

- it comes from a short-lived branch and does one thing;
- tests cover the new or changed behaviour and were written first;
- the pytest and Pester suites pass locally and in CI;
- user-visible changes are listed under `Unreleased` in [CHANGELOG.md](CHANGELOG.md) and affected
  docs are updated.

## Rules

- Everything in the repository is written in English (code, comments, commit messages, docs,
  specs). Only the user interface is bilingual: English by default, Spanish as a translation.
- PowerShell scripts must run on Windows PowerShell 5.1 and stay ASCII-only.
- Never commit third-party binaries (installers, SteamCMD, system DLLs, tool executables): the
  installer downloads them from their official sources.
- Commit messages carry no AI co-author trailer; if you used AI assistance, say so in the pull
  request description.
- Pull requests are squash-merged; the branch is deleted after merging.

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).
