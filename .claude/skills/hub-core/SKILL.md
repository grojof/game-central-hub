---
name: hub-core
description: >
  Modifica el núcleo de Game Central Hub: rutas FastAPI, process manager, auth,
  WebSockets, steamcmd, backups, configuración de uvicorn/asyncio.
  Trigger: cuando el usuario toca routers/, core/, main.py, auth_utils.py,
  database.py, config.yaml, run.py o cualquier parte de la infraestructura base.
license: Apache-2.0
metadata:
  author: guillermo-rojo
  version: "1.2"
---

## When to Use

- Añadir o modificar rutas FastAPI (routers/)
- Cambiar comportamiento del process manager o backup manager
- Modificar auth, sesiones, middleware
- Tocar la configuración de uvicorn / event loop / asyncio
- Cambiar el esquema de base de datos (database.py)
- Modificar integración con SteamCMD
- Añadir WebSocket endpoints o cambiar el streaming de logs

## Context7 — Consultar SIEMPRE antes de escribir código

Antes de implementar cualquier cambio en este proyecto, consulta la documentación
actualizada con Context7 (si el MCP `context7` está activo; ver AGENTS.md). Usa `mcp__context7__query-docs` con el library ID correspondiente.

### Library IDs

| Librería | Context7 ID | Cuándo consultar |
|----------|-------------|------------------|
| FastAPI | `/websites/fastapi_tiangolo` | Rutas, dependencias, middleware, lifespan, BackgroundTasks, WebSockets, responses |
| Uvicorn | `/websites/uvicorn_dev` | Event loop, reload, workers, deployment, configuración programática |
| Starlette | `/encode/starlette` | Middleware, Request/Response, WebSockets de bajo nivel, StaticFiles |
| aiosqlite | `/omnilib/aiosqlite` | Queries async, transacciones, migraciones |
| HTMX | `/bigskysoftware/htmx` | Atributos hx-*, triggers, swap, eventos JS, WebSocket extension |

### Flujo obligatorio para cualquier cambio

1. Identifica qué librería afecta el cambio
2. Llama `mcp__context7__query-docs` con el ID y una query específica
3. Implementa basándote en la doc actual, no en memoria de entrenamiento
4. Si el resultado no es suficiente, reintenta con `researchMode: true`

### Ejemplo de consulta

```
mcp__context7__query-docs(
  libraryId: "/websites/uvicorn_dev",
  query: "Windows event loop subprocess ProactorEventLoop reload"
)
```

## Arquitectura del proyecto

```
main.py              — App FastAPI, lifespan, AuthMiddleware, monta routers
run.py               — Launcher: lee host/port de config.yaml, usa winloop si está instalado
config.yaml          — Configuración global (paths, app, steamcmd)
database.py          — aiosqlite: users, server_instances, backups
auth_utils.py        — bcrypt 5.x directo (sin passlib), itsdangerous sessions

routers/
  auth.py            — GET/POST /login, POST /logout
  dashboard.py       — GET /, GET /api/stats/{id}, GET|POST /api/steamcmd/*
  servers.py         — CRUD servers, start/stop/restart/install/config/backup
  backups.py         — backups: delete, download, upload, import (carpeta/ZIP), restore
  logs.py            — WS /ws/logs/{instance_id}

core/
  process_manager.py — subprocess.Popen + hilos lector/watcher/tail, deque logs, pub/sub queues
  steamcmd_manager.py— detect_steamcmd(), install_steamcmd()
  backup_manager.py  — create/import ZIP + plan_restore/apply_restore (run_in_executor)
  driver_loader.py   — auto-discover drivers/

drivers/             — Un archivo = un juego (ver skill game-hub-driver)
setup/               — setup-server.ps1 (instalador en el servidor), deploy.ps1 (deploy local o WinRM)
manage.py            — CLI de administración (secure, steamcmd, create-server, install-game, restore, ports)
                       que usa deploy.ps1; reutiliza database/drivers/backup_manager. Salida ASCII.
templates/           — Jinja2 + HTMX + Tailwind
```

## Patrones críticos

### Event loop en Windows

`run.py` lee `host`/`port` de `config.yaml` y usa `winloop` si está instalado
(`python run.py [--reload]`). El process manager NO depende del event loop:
usa `subprocess.Popen` + hilos (ver más abajo), así que funciona igual con
asyncio, winloop o `--reload`.

### Rutas bloqueantes → run_in_executor

```python
# Cualquier llamada bloqueante (subprocess.run, urllib, zipfile) en ruta async:
loop = asyncio.get_running_loop()
result = await loop.run_in_executor(None, blocking_function, arg1, arg2)

# Con kwargs usar functools.partial:
from functools import partial
result = await loop.run_in_executor(None, partial(fn, config, install_dir=x))
```

### TemplateResponse — firma actual (Starlette ≥ 0.36)

```python
# CORRECTO — request como primer arg posicional
return templates.TemplateResponse(request, "template.html", context={...})

# INCORRECTO — causa TypeError: unhashable type 'dict'
return templates.TemplateResponse("template.html", {"request": request, ...})
```

### Process Manager — subprocess.Popen + hilo (NO asyncio.create_subprocess_exec)

```python
# CORRECTO — funciona en cualquier Windows independientemente del event loop
proc = subprocess.Popen(
    command,
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    cwd=cwd, bufsize=1, encoding="utf-8", errors="replace",
)
loop = asyncio.get_running_loop()
thread = threading.Thread(target=_read_stdout, args=(state, loop), daemon=True)
thread.start()

# Leer líneas en el hilo y empujar al event loop de forma segura:
for line in proc.stdout:
    loop.call_soon_threadsafe(queue.put_nowait, line.rstrip())

# INCORRECTO — asyncio.create_subprocess_exec falla en Windows con winloop
# (OSError: Bad file descriptor en __socketpair) y con --reload usa SelectorEventLoop
```

**Por qué**: winloop no soporta `socketpair` para pipes de subprocess en Windows.
`subprocess.Popen` + hilo es la alternativa nativa que funciona en cualquier configuración.

### install_id para procesos de instalación

```python
# Los procesos de install/update usan un ID virtual separado del server ID
install_id = process_manager.install_id(instance_id)  # = 100_000 + instance_id
# Así start/stop del servidor y del instalador son independientes
```

### bcrypt sin passlib

```python
import bcrypt as _bcrypt

def hash_password(password: str) -> str:
    return _bcrypt.hashpw(password.encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")

def verify_password(password: str, hashed: str) -> bool:
    return _bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
```

**Por qué**: passlib está abandonado desde 2020 y roto con bcrypt ≥ 4.x.

### SteamCMD — cwd correcto para instalaciones

```python
# El proceso de install debe correr con cwd = directorio de steamcmd, NO del juego
steamcmd_cwd = str(Path(steamcmd_path).parent)
ok = await process_manager.start(install_id, cmd, steamcmd_cwd)
```

### AuthMiddleware — usar BaseHTTPMiddleware, no Depends

El middleware de auth está en `main.py` como `BaseHTTPMiddleware` porque necesita
redirigir a /login. Los `Depends(get_current_user)` en rutas son redundantes pero
siguen siendo útiles para obtener el objeto user en el contexto de la ruta.

## Gotchas conocidos

| Síntoma | Causa | Fix |
|---------|-------|-----|
| `NotImplementedError` en subprocess | SelectorEventLoop en Windows | Usar `python run.py` con winloop |
| `TypeError: unhashable type 'dict'` | TemplateResponse firma antigua | `TemplateResponse(request, "tmpl.html", context={})` |
| `Failed to start instance XXXXX: ` | exc vacío en logger | Usar `%r` o `exc_info=True` |
| SteamCMD no encuentra sus archivos | cwd incorrecto al ejecutar | `cwd = Path(steamcmd).parent` |
| Config de steamcmd perdida al reiniciar | `install_steamcmd` mutates dict en memoria | Pendiente: persistir a config.yaml |

## Comandos de desarrollo

```powershell
# Arrancar en dev (host/puerto de config.yaml, 9090 por defecto)
python run.py --reload

# uvicorn directo ignora app.host/app.port de config.yaml
uvicorn main:app --reload --host 0.0.0.0 --port 9090

# Instalar dependencias
pip install -r requirements.txt

# Recompilar Tailwind tras cambiar clases en templates/
tools/tailwindcss.exe -c tailwind.config.js -i static/css/input.css -o static/css/tailwind.css

# Deploy remoto a un Windows Server (WinRM) — ver docs/deploy.md
powershell -ExecutionPolicy Bypass -File .\setup\deploy.ps1
```
