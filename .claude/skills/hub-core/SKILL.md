---
name: hub-core
description: >
  Work on Game Central Hub's core: FastAPI routes and middleware, auth and sessions, game
  processes and live streams, SteamCMD integration, backups, the SQLite layer, run.py/uvicorn and
  manage.py.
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
4. Before finishing: full test suite (browser tests included: `tests/browser`, the real panel
   driven by the installed Edge), `pip-audit`, `openspec validate --strict`, docs updated.
5. If the `context7` MCP server is enabled, check current library docs before changing code that
   uses FastAPI, Starlette, Uvicorn, SQLAlchemy, Alembic or htmx (IDs in `AGENTS.md`); otherwise rely on the
   official docs and say so.

## Gotchas that are easy to get wrong

| Topic | Rule | Why |
|-------|------|-----|
| Child processes | Use `subprocess.Popen` (or the detached launcher for games) and run blocking waits in `asyncio.to_thread`; never `asyncio.create_subprocess_exec`. Game output is followed from files (`core/tail.py`), not pipes. | On Windows it fails with winloop (`socketpair`) and with `--reload` (SelectorEventLoop). The current design works with any loop. |
| Blocking work in routes | Wrap `subprocess.run`, `zipfile`, `urllib`, disk walks in `await loop.run_in_executor(None, fn, ...)` (use `functools.partial` for kwargs). | A blocking call freezes every request and live stream. |
| Templates | `templates.TemplateResponse(request, "page.html", context={...})` with `request` first. | The old `(name, {"request": ...})` form raises `TypeError: unhashable type: 'dict'` on current Starlette. |
| Passwords | Use `bcrypt` directly (`auth_utils.hash_password` / `verify_password`). | passlib is abandoned and broken with bcrypt 4+. |
| SteamCMD | Run it with `cwd` = the SteamCMD folder, never the game folder. Exit code 0 does not prove the app installed. | SteamCMD resolves its own files from `cwd`; it self-updates and can exit before `app_update` runs. |
| Jobs and the lock | Installs/updates/repairs are `core/jobs.py` records; create one only through `core/server_service.prepare_install` (the partial unique index is the lock shared with `manage.py`). Any action that touches a server's files (start, backup, restore, delete, mods) calls `server_service.ensure_no_active_job` first. | Two SteamCMD sessions or a start during an install corrupt the install; an in-memory flag does not cover `manage.py` or a restart. |
| Server state | Read and change it only through `core/runtime.py` (`get_runtime`, `transition`); never write `server_runtime` directly. Show it from the stored row. | Transitions are atomic `UPDATE ... WHERE state IN (...)`; the stored state survives restarts and is what reconciliation fixes. |
| Game processes | Start and stop games only through `core/game_runs.py`; it launches them detached (`core/launcher.py`, WMI fallback) and watches them by handle. Never `Popen` a game from a route. Re-attach or stop only a process whose pid, creation time and exe match (`core/process_watch.py`). | A child of the panel dies with every service restart; a reused pid must never be adopted or killed. |
| SteamCMD output | Match only English result lines recorded in `tests/fixtures/steamcmd`; stdout is buffered until exit, so live signals come from `logs/content_log.txt`, folder growth and the manifest. Add a fixture before relying on a new string. | Other lines are localised; the exit code alone is not proof (the original Enshrouded bug). |
| Texts | Every text the web panel shows is a key in `locales/en.toml` (English, ASCII) with its translation in `locales/es.toml` (and any other language file); templates use `t('key')`, routes `i18n.t(lang, "key", ...)` with `request_language(request)`, page scripts `t('js.key')` (keys under `js.`). Stored results are `messages.message(key, **params)` rendered when shown (`messages.render(msg, lang)`). Dates, sizes and numbers use the `fmt_*` filters / `i18n.fmt_*`. | `tests/unit/test_i18n_*` and the pseudo-language page test fail on a missing translation, a changed placeholder, an unknown key or any text outside the catalogs. See `docs/translating.md`. |
| Refusing an action | Raise `core.server_service.Refused(message, status)` (404/409/422/429/500); a driver or backup `MessageError` becomes 422 by itself. Never build error HTML in a route and never answer a refusal with 200. | `routers/errors.py` answers background requests with an alert retargeted to `#alerts` and full pages with `error.html`, in the reader's language. |
| htmx 4 | Event names use colons (`htmx:after:swap`), the swapped element is `evt.detail.ctx.target`, `hx-disable` disables during a request, attributes are not inherited, 4xx/5xx are swapped. A self-replacing polling element (`outerHTML`) fires no event that reaches `body`: derive state from the DOM. Page scripts call the panel through `act()` (`static/js/panel.js`), never `fetch` directly. | htmx is pinned by SHA-256 in `static/js/vendor.json`; check its source (`dist/htmx.js` of the same tag) before relying on a behaviour. |
| Page design | Build pages from the components: the `gh-*` classes in `static/css/input.css` and the macros in `templates/components/ui.html` (import them `with context`). Colours, fonts and radius come from the `@theme` tokens (`bg-surface-1`, `text-muted`, `text-ok`...), never Tailwind palette colours (`slate-`, `indigo-`...) or hand-styled controls. Icons come from `templates/partials/icons.html` (add one in `tools/build_icons.py`). Fragments a route returns are partial templates, not f-strings. After changing classes, rebuild `tailwind.css`. | `tests/api/test_shared_components.py` fails on a control without a `gh-` class; `tests/unit/test_design_tokens.py` checks contrast and reduced motion. |
| No external assets, no outgoing requests | Pages load nothing from outside the panel (fonts, icons and scripts are local). The panel's own requests to the internet are two: Detect in Settings > Network (`core/connection.fetch_trace`), and the update check and download (`core/updates.OPEN`: the fixed GitHub releases URL once a day unless `app.check_updates` is false, Check now, and the package when someone presses Update). SteamCMD is downloaded only when the operator asks, and runs for the jobs and for the daily game update check (`core/game_updates`: at most one server per scheduler tick, never while any job runs). Never add another one at start, on a schedule or from a page load. | The panel must work offline. The autouse `no_outgoing_connections` fixture fails any test whose code connects beyond loopback, and `no_github` fails any test that reaches `updates.OPEN`: fake the opener (`monkeypatch.setattr(connection, "fetch_trace", ...)`, the `fake_github` fixture). |
| Disk space | Read free space only through `core/disk.py` (`disk.USAGE`, `nearest_existing`), and refuse a SteamCMD job through `server_service.ensure_room_for_steamcmd` (part of `prepare_install`). Sizes in messages are parameters named `*_bytes`, which `i18n` shows in the reader's language. | The autouse `ample_disk_space` fixture makes every drive report plenty: no test depends on the machine's disk; set `disk.USAGE` for a test that needs less. |
| HTTPS | Open HTTPS only with `core/https.urlopen`, which verifies certificates through Windows (`truststore`); never `urllib.request.urlopen`, `urlretrieve` or `ssl.create_default_context` elsewhere, and never turn verification off. | A fresh Windows Server lacks roots that Windows fetches on demand; Python's default context only reads the installed ones. `tests/unit/test_https.py` searches the code for other openers. |
| Updating the panel | Only `core/updates.start_update` starts an update: it refuses while a job or another update runs, verifies the package by GitHub's digest and its entries, backs up `app` and `data` in `deploy.ps1`'s layout, and starts the package's `setup/update-panel.ps1` through `updates.LAUNCH` (`game_process.launch`), never as a child of the service. The release package is built only by `setup/build-release.ps1` (the deploy package rules in `setup/package.ps1`). | The updater stops the service: a child of the panel would die with it. The autouse `no_real_update` fixture refuses the real launch and points `updates.APP_DIR` at a test folder. |
| Live streams | Pages get state, figures and job progress from `routers/live.py` (Server-Sent Events): render the same partials as the normal routes and send only changes. A stream checks its slot in `core/live.registry` (503 above the limits), the session at open (401) and at every keep-alive, and ends when the client goes; do the checks before returning the `StreamingResponse`. Never make the markup poll again: use `liveUpdates()` in `panel.js`, which polls only as a fallback. | An `EventSource` cannot follow redirects or read status codes; uvicorn waits for open streams on stop, which is why `run.py` sets `timeout_graceful_shutdown`. Tests make streams finite with `app.state.live` and never run while another pytest session runs. |
| Stopping a game | Stop through `game_runs.stop(server_id, grace_s)` with the driver's `stop_grace_s`: it answers at once, asks the game to close (the driver's `request_close` first, kept on the run with the run's environment; Ctrl+Break otherwise) and kills the tree only after the grace period, counted from the start of the stop (`force=True` only to delete a server). A driver's start environment reaches the game through the launch spec and `server_runtime.run_env`; never log its values. Send console signals only through `core/console_signal.send_break`, never from the panel's own process. | Attaching the panel to a game's console would expose the service to that console's events. The autouse `console_signal_only_to_test_games` fixture fails a test that targets anything but its own Python test games. |
| Unattended running | The automatic restart is `game_runs.on_crash` (set by the lifespan) calling `server_service.auto_restart`; starting a server goes through `server_service.start`, as the Start route does. The nightly maintenance is `core/scheduler.run` (started by the lifespan) calling `core/maintenance.run_due`; record the slot before running it. Both are off while `GAMEHUB_UNATTENDED=0`. | The test suite sets `GAMEHUB_UNATTENDED=0` for every test and for the browser panel, since its games crash and stop on purpose; a test that needs either turns it on. |
| Firewall | Change Windows Firewall only through `core/firewall.py` (`ensure` before a start, `remove` on delete): one rule per server and protocol, named `Game Central Hub - server <id> (<UDP|TCP>)`, limited to the game's executable on the ports its driver declares, honouring `app.manage_firewall`. A failure never stops a start: it becomes the runtime `notice`. `netsh` runs only through `firewall.RUNNER`. | The service is LocalSystem on real servers. The autouse `no_firewall_changes` fixture fails any test that reaches the real runner (use `firewall_calls`); test configs and browser panels set `manage_firewall: false`. `netsh` answers 1 for "no rule" and for "requires elevation" alike, so `remove` checks with `show rule`. |
| Reading logs | Never `read_text()` a log: use `core/tail.py` (`last_lines` from the end, `Follower` for appended bytes) and `core/console.py` for which file a source is and whether it is inside its allowed folder. Send files with the snapshot response in `routers/servers.py`, not `FileResponse`. | Game logs grow to hundreds of MB; the service runs as LocalSystem, so every path is confined; a log still being written is longer than the Content-Length `FileResponse` sent. |
| Config file | Read and write it only through `core/config.py`: `resolve_config_path()` (`GAMEHUB_CONFIG` or `<app>/config.yaml`), `load_config()` and `save_config(cfg, path)`. In routes use `request.app.state.config` and `request.app.state.config_path`; change a deep copy and apply it only after `save_config` succeeds; catch `ConfigError` and show its message. | One file, written atomically; `ConfigError` messages are operator-facing; tests point `GAMEHUB_CONFIG` at a temporary file. Never open `BASE_DIR / "config.yaml"` directly. |
| Tests touching real paths | Rely on the autouse barriers in `tests/conftest.py` (repo `config.yaml` read-only, database guard) and run real entry points as subprocesses against the `app_copy` fixture. | A red-phase test once wrote the repo config and created `C:\gamehub\data`; the barriers make that impossible. |
| New top-level files or folders | If the panel does not need it to run (dev tools, docs, specs, caches), add its name to `setup/runtime-exclude.txt`. If the panel does need it, make sure no entry there matches it (names match at any depth). | The installer (`Copy-Application`) and the deploy package (`New-DeployPackage`) both read that one list, from the tree being installed or packaged; `tests/ps/Package.Tests.ps1` checks they agree. |
| Logging | Log exceptions with `%r` or `exc_info=True`. | Some Windows exceptions have an empty `str()`. |
| Production Python | The server runs the panel with the embeddable Python in `C:\gamehub\python` (isolated: `PYTHON*` variables and the user site are ignored, the script folder is not on `sys.path`; the `._pth` lists the app folder). Third-party files come only from `prerequisites.json`, verified by SHA256 (`setup/prerequisites.ps1`). | Do not rely on environment variables like `PYTHONUNBUFFERED` (the service passes `-u`); never add a download outside the manifest, nor copy system DLLs. |
| Auth | `AuthMiddleware` (BaseHTTPMiddleware) guards everything except `/login`, `/logout`, `/language`, `/static`; live streams answer 401 without a session and re-check it with `auth_utils.session_user` at each keep-alive. Tokens carry the session version: change passwords only with `database.change_user_password` (ends other sessions, clears the mandatory-change flag) and validate new ones with `auth_utils.check_new_password`. | Route `Depends(get_current_user)` is for getting the user object, not for protection. API tests log in with `tests.helpers.ADMIN_PASSWORD` (the fixtures set it, like `manage.py secure`). |

## Commands

```powershell
.\.venv\Scripts\python.exe run.py --reload   # dev server, host/port from config.yaml (9090)
.\.venv\Scripts\python.exe -m pytest       # test suite
.\.venv\Scripts\python.exe manage.py --help      # on a server: C:\gamehub\python\python.exe manage.py --help
tools\tailwindcss.exe -c tailwind.config.js -i static/css/input.css -o static/css/tailwind.css   # after changing template classes
# tools\tailwindcss.exe is not in git: the standalone Tailwind CLI 4.2.4 for Windows x64 from the
# tailwindlabs/tailwindcss GitHub releases. tools\build_icons.py needs the gh CLI.
```
