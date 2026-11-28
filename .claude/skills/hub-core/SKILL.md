---
name: hub-core
description: >
  Work on Game Central Hub's core: FastAPI routes and middleware, auth and sessions, the process
  manager, SteamCMD integration, backups, the SQLite layer, run.py/uvicorn and manage.py.
  Use when changing routers/, core/, main.py, run.py, auth_utils.py, database.py or manage.py.
  Not for adding or changing a single game (use game-hub-driver) or for PowerShell setup scripts.
license: MIT
metadata:
  author: guillermo-rojo
  version: "2.0"
---

# Game Central Hub core

## Where the truth lives

- Required behaviour: `openspec/specs/<capability>/spec.md` (once a change is archived) and the
  active change under `openspec/changes/`. Never implement behaviour that contradicts them;
  propose a change instead.
- How it works today: `docs/architecture.md`. This skill does not repeat it.
- Plan and decisions: `analysis/` and `openspec/config.yaml` (`context`, `rules`).

## Workflow

1. Find or create the OpenSpec change for the work (`/openspec`).
2. Write the failing test first (pytest: `tests/unit`, `tests/api`, `tests/cli`,
   `tests/integration`), see it fail for the right reason, then implement.
3. Tests use temporary config, database and folders (fixtures in `tests/conftest.py`); never the
   repository `config.yaml`; no network; no fixed sleeps (`wait_until`).
4. Before finishing: full test suite, `pip-audit`, `openspec validate --strict`, docs updated.
5. If the `context7` MCP server is enabled, check current library docs before changing code that
   uses FastAPI, Starlette, Uvicorn, SQLAlchemy, Alembic or htmx (IDs in `AGENTS.md`); otherwise rely on the
   official docs and say so.

## Gotchas that are easy to get wrong

| Topic | Rule | Why |
|-------|------|-----|
| Child processes | Use `subprocess.Popen` + reader/watcher threads and push lines to the loop with `loop.call_soon_threadsafe`; never `asyncio.create_subprocess_exec`. | On Windows it fails with winloop (`socketpair`) and with `--reload` (SelectorEventLoop). The current design works with any loop. |
| Blocking work in routes | Wrap `subprocess.run`, `zipfile`, `urllib`, disk walks in `await loop.run_in_executor(None, fn, ...)` (use `functools.partial` for kwargs). | A blocking call freezes every request and WebSocket. |
| Templates | `templates.TemplateResponse(request, "page.html", context={...})` with `request` first. | The old `(name, {"request": ...})` form raises `TypeError: unhashable type: 'dict'` on current Starlette. |
| Passwords | Use `bcrypt` directly (`auth_utils.hash_password` / `verify_password`). | passlib is abandoned and broken with bcrypt 4+. |
| SteamCMD | Run it with `cwd` = the SteamCMD folder, never the game folder. Exit code 0 does not prove the app installed. | SteamCMD resolves its own files from `cwd`; it self-updates and can exit before `app_update` runs. |
| Install logs | Install/update jobs publish under `process_manager.install_id(instance_id)` (100000 + id). | Keeps the game console and the installer log separate. |
| htmx 1.9 errors | htmx does not swap 4xx/5xx responses. | An error returned with an error status is invisible unless the page handles it. |
| Config file | Read and write it only through `core/config.py`: `resolve_config_path()` (`GAMEHUB_CONFIG` or `<app>/config.yaml`), `load_config()` and `save_config(cfg, path)`. In routes use `request.app.state.config` and `request.app.state.config_path`; change a deep copy and apply it only after `save_config` succeeds; catch `ConfigError` and show its message. | One file, written atomically; `ConfigError` messages are operator-facing; tests point `GAMEHUB_CONFIG` at a temporary file. Never open `BASE_DIR / "config.yaml"` directly. |
| Tests touching real paths | Rely on the autouse barriers in `tests/conftest.py` (repo `config.yaml` read-only, database guard) and run real entry points as subprocesses against the `app_copy` fixture. | A red-phase test once wrote the repo config and created `C:\gamehub\data`; the barriers make that impossible. |
| New top-level files or folders | If the panel does not need it to run (dev tools, docs, specs, caches), add its name to `setup/runtime-exclude.txt`. If the panel does need it, make sure no entry there matches it (names match at any depth). | The installer (`Copy-Application`) and the deploy package (`New-DeployPackage`) both read that one list, from the tree being installed or packaged; `tests/ps/Package.Tests.ps1` checks they agree. |
| Logging | Log exceptions with `%r` or `exc_info=True`. | Some Windows exceptions have an empty `str()`. |
| Auth | `AuthMiddleware` (BaseHTTPMiddleware) guards everything except `/login`, `/logout`, `/static`; WebSockets check the session cookie themselves. | Route `Depends(get_current_user)` is for getting the user object, not for protection. |

## Commands

```powershell
python run.py --reload                     # dev server, host/port from config.yaml (9090)
.\.venv\Scripts\python.exe -m pytest       # test suite
.\.venv\Scripts\python.exe manage.py --help
tools\tailwindcss.exe -c tailwind.config.js -i static/css/input.css -o static/css/tailwind.css   # after changing template classes
```
