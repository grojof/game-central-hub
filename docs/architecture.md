---
type: explanation
title: "Arquitectura"
description: "Cómo funciona Game Central Hub por dentro: FastAPI, process manager, drivers, base de datos, autenticación y frontend."
tags: [arquitectura, fastapi, htmx, process-manager]
audience: desarrollador
related: [adding-drivers.md, configuration.md]
---

# Arquitectura

## Visión general

```mermaid
flowchart TB
    B["Navegador<br/>HTMX + WebSocket"] --> MW["AuthMiddleware<br/>cookie de sesión firmada"]
    MW --> R["routers/<br/>dashboard · servers · backups · logs · settings · system"]
    R --> PM["core/process_manager<br/>Popen + hilos, buffer de logs"]
    R --> BM["core/backup_manager<br/>crear · importar · plan_restore"]
    R --> DL["core/driver_loader<br/>autodescubre drivers/"]
    R --> DB[("database.py<br/>SQLite · paths.data/hub.db")]
    DL --> DRV["drivers/<br/>enshrouded · windrose · conan_exiles_enhanced · generic"]
    PM --> GP["Procesos de juego<br/>y de SteamCMD"]

    classDef action fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef safeguard fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef data fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef ext fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class R,PM,BM,DL,DRV action
    class MW safeguard
    class DB data
    class B,GP ext
```

En producción todo corre como el servicio Windows `gamehub_service` (WinSW → `python run.py`).
`manage.py` es un CLI de administración que reutiliza los mismos módulos (BD, drivers,
backups, SteamCMD); lo usa `setup/deploy.ps1` para asegurar el panel, crear e instalar
servidores de juego y restaurar partidas sin pasar por la web.

## Componentes

### ProcessManager (`core/process_manager.py`)

Es el corazón del sistema. Para cada servidor gestionado mantiene:
- El `subprocess.Popen` del juego y un hilo *watcher* que detecta cuándo termina
- Un hilo lector de stdout, o un hilo *tail* del fichero de log si el driver indica `uses_stdout() = False`
- Un buffer circular de 500 líneas de log
- Un set de colas (`asyncio.Queue`) — una por cliente WebSocket conectado

Cada línea nueva se añade al buffer y se publica en las colas con `loop.call_soon_threadsafe`; los WebSockets la envían al navegador en tiempo real. Usar `Popen` + hilos en vez de `asyncio.create_subprocess_exec` hace que funcione con cualquier event loop en Windows (asyncio, winloop o `--reload`).

**Parar** = `terminate()` del árbol de procesos y `kill()` a los 10 s. No hay parada limpia por stdin (`get_stop_input()` existe en la interfaz pero aún no se usa).

Los procesos de instalación (SteamCMD) usan un ID virtual = `100000 + instance_id` para no mezclar logs con el servidor real.

### Sistema de drivers (`drivers/`)

Cada driver implementa `GameDriver` (ver `drivers/base.py`):

```
get_start_command(install_path, config) → list[str]
get_backup_paths(install_path)          → list[str]
get_config_schema()                     → list[ConfigField]
get_install_command(steamcmd, path)     → list[str] | None
read_config_file(install_path)          → dict
write_config_file(install_path, config) → None
```

Hooks opcionales: `uses_stdout`, `get_log_path`, `pre_start`, `pre_update`, `restore_fallback_path`, `pre_restore`, `post_restore`. Lista completa en [adding-drivers.md](adding-drivers.md).

### Backups (`core/backup_manager.py`, `routers/backups.py`)

Crear, subir, importar (carpeta o ZIP del servidor) y restaurar. La restauración planifica primero el destino de cada archivo (solo dentro de `get_backup_paths()`), rechaza duplicados y ZIPs sin contenido reconocible, y después ejecuta los hooks `pre_restore` / `post_restore` del driver. Uso: [backups.md](backups.md).

El `driver_loader` escanea `drivers/` al arrancar e importa cualquier módulo que tenga `DRIVER = UnDriver()`. No hay registro manual.

### Base de datos (`database.py`)

SQLite con tres tablas:
- `users` — credenciales de acceso al panel
- `server_instances` — servidores registrados (nombre, driver, ruta, config JSON)
- `backups` — registro de backups creados

La DB es `<paths.data>/hub.db` (`C:\gamehub\data\hub.db` en producción).

### Autenticación

Cookie `session` firmada con `itsdangerous.URLSafeTimedSerializer` (HMAC-SHA1).  
El `AuthMiddleware` en `main.py` valida la cookie en cada petición. Rutas públicas: `/login`, `/logout`, `/static/*`. Los WebSockets `/ws/*` se saltan el middleware pero validan la misma cookie antes de aceptar la conexión (`routers/logs.py`).

### Templates y frontend

- **Jinja2** para renderizado server-side
- **Tailwind CSS** compilado a `static/css/tailwind.css` con `tools/tailwindcss.exe` (sin CDN; funciona sin internet)
- **HTMX** para interactividad (botones start/stop, polling del estado online/offline y de los controles); los backups usan `fetch` + `htmx.process`
- **WebSocket nativo** para la consola de logs en tiempo real

## Flujo de una acción típica: Start

```
Usuario → click "Start"
  → HTMX POST /servers/{id}/start
  → router lee la instancia de DB
  → obtiene el driver por nombre
  → driver.pre_start(path)                  (limpieza, DLLs, firewall…)
  → driver.get_start_command(path, config) → ["...\enshrouded_server.exe"]
  → process_manager.start(id, cmd, cwd, log_path=driver.get_log_path(path))
  → subprocess.Popen(...) + hilos lector/watcher/tail
  → devuelve fragmento HTML con el nuevo estado
  → HTMX reemplaza el indicador de estado en la página
```
