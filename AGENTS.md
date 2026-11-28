# Agent instructions — Game Central Hub

## Skills

Project skills live in `.claude/skills/`, where Claude Code discovers them automatically.

| Skill | Use it for | File |
|-------|-----------|------|
| `hub-core` | Panel core: FastAPI routes and middleware, auth, process manager, SteamCMD, backups, database, `run.py`, `manage.py` | [SKILL.md](.claude/skills/hub-core/SKILL.md) |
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
| Starlette | `/encode/starlette` | WebSockets, Request/Response, middleware |
| aiosqlite | `/omnilib/aiosqlite` | Async SQLite |
| htmx | `/bigskysoftware/htmx` | Reactive UI without a JS framework |

1. Call `mcp__context7__query-docs` with the ID and a specific question.
2. Implement from the answer, not from memory.
3. If the answer is not enough, retry with `researchMode: true`.

## Repository rules

- Never commit or release third-party binaries (Visual C++/DirectX installers, SteamCMD, system
  DLLs, tool executables). The installer downloads them from their official sources.
- Commit messages carry no AI co-author trailer; disclose AI assistance in the pull request.
- Work happens on short-lived branches with a pull request per change.
