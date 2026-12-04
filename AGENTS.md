# Agent instructions — Game Central Hub

## Skills

Project skills live in `.claude/skills/`, where Claude Code discovers them automatically.

| Skill | Use it for | File |
|-------|-----------|------|
| `hub-core` | Panel core: FastAPI routes and middleware, auth, game processes (clean stop, automatic restart), live streams, the game firewall rules, the nightly maintenance, game update checks, disk space, updating the panel, SteamCMD, backups, database, `run.py`, `manage.py` | [SKILL.md](.claude/skills/hub-core/SKILL.md) |
| `game-hub-driver` | Creating or changing a game server driver | [SKILL.md](.claude/skills/game-hub-driver/SKILL.md) |

## Language

Everything in the repository is written in English: code, comments, commit messages, docs,
OpenSpec artifacts. The only bilingual part is the user interface (English by default, Spanish
as a translation).

## Library documentation (Context7)

Before writing or changing code that uses these libraries, check their current documentation.
If you have a Context7 MCP server configured in your own client, query it with the IDs below;
otherwise use the official documentation and say which source you used. The repository does not
ship an MCP configuration.

| Library | Context7 ID | Used for |
|---------|-------------|----------|
| FastAPI | `/websites/fastapi_tiangolo` | Routes, middleware, dependencies, lifespan |
| Uvicorn | `/websites/uvicorn_dev` | Event loop, deployment, Windows configuration |
| Starlette | `/encode/starlette` | Streaming responses (SSE), Request/Response, middleware |
| SQLAlchemy | `/sqlalchemy/sqlalchemy` | Core schema and queries, SQLite dialect (`autocommit=False`, foreign keys) |
| Alembic | `/sqlalchemy/alembic` | Schema migrations run from code at start |
| htmx | `/bigskysoftware/htmx` | Reactive UI without a JS framework |

1. Call `mcp__context7__query-docs` with the ID and a specific question.
2. Implement from the answer, not from memory.
3. If the answer is not enough, retry with `researchMode: true`.

## Spec-driven workflow and quality bar

Every change goes through OpenSpec ([openspec/](openspec/)): **propose → specs → design → tasks →
apply → archive**. The project context and the per-artifact rules live in
[openspec/config.yaml](openspec/config.yaml); the baseline analysis and the plan of changes are in
[analysis/2026-11-28-redesign.md](analysis/2026-11-28-redesign.md). Normative behaviour lives in
`openspec/specs/`; design rationale stays in each change's `design.md`.

- **Tests first.** For every behaviour, write the failing test, see it fail for the right reason,
  then implement. Characterization tests pin down existing behaviour before it is changed.
- **Isolated, deterministic tests.** Temporary config, database and folders per test; never the
  repository `config.yaml` or `C:\gamehub` (the suite enforces this); no network; no fixed sleeps
  (`tests/helpers.py` `wait_until`); external tools faked with recorded real output.
- **Test in tiers, without repeating work.** While developing, run only the tests of the code you
  change, plus the Pester tests of any PowerShell you touch, and `pip-audit` when the locks change.
  The full suites run in CI on the pull request: the whole pytest suite with `--cov` (warnings are
  errors, coverage ratchet in `pyproject.toml`), the Pester suite with PSScriptAnalyzer and the ASCII
  check, and installer-e2e. Run a full suite locally only for a change that touches many parts at
  once. A commit that touches only docs or specs needs `docs-check` and `openspec validate` only.
  CI runs on every pull request and is the final gate (the test jobs are
  skipped when a pull request changes only specs or docs, and on a later push that changes only
  those after the previous commit passed, so ticking tasks does not re-run them; nothing runs
  again after the merge, since `main` only takes pull requests that passed). How to run each one:
  [docs/setup-dev-windows.md](docs/setup-dev-windows.md#docs-specs-and-dependency-checks).
- **A change is archived** only when `openspec validate --all --strict`, the full suites, CI and
  `docs-check` pass, and its user-visible effects are in [CHANGELOG.md](CHANGELOG.md).
- **Dependencies** are edited in `requirements*.in` and locked with hashes; never edit the
  generated `requirements*.txt` by hand ([docs/dependencies.md](docs/dependencies.md)).

## Repository rules

- Never commit or release third-party binaries (Visual C++/DirectX installers, SteamCMD, system
  DLLs, tool executables). The installer downloads them from their official sources, pinned by
  version and SHA256 in `prerequisites.json` (`tests/unit/test_no_binaries.py` checks the
  repository).
- Commit messages carry no AI co-author trailer; disclose AI assistance in the pull request.
- Work happens on short-lived branches with a pull request per change.
