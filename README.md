# Game Central Hub

Panel web ligero para gestionar servidores de juego dedicados en **Windows Server**
(incluido Server Core, sin escritorio). Desde el navegador instalas y actualizas juegos con
SteamCMD, los arrancas y paras, ves su consola en tiempo real, editas su configuración y
haces o restauras backups.

Pensado para quien tiene un servidor Windows (propio o de un amigo) y quiere montar partidas
para su grupo sin abrir escritorio remoto cada vez.

```mermaid
flowchart LR
    PC["deploy.bat<br/>local o desde tu PC"] -- "instalar · actualizar<br/>juegos · partidas" --> SVC
    B["Navegador"] -- "HTTP :9090<br/>+ WebSocket logs" --> SVC
    subgraph SRV["Windows Server · C:\gamehub"]
        SVC["gamehub_service<br/>FastAPI + HTMX"] --> DRV["Drivers<br/>un archivo por juego"]
        SVC --> DB[("data\hub.db<br/>SQLite")]
        DRV --> STEAM["SteamCMD"]
        DRV --> GAMES["gameservers\<br/>Enshrouded · Windrose · Conan"]
        GAMES --> BK[("gameservers\backups<br/>ZIP")]
    end
    J["Jugadores"] -- "puertos UDP del juego" --> GAMES

    classDef action fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef data fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef ext fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class SVC,DRV,STEAM,GAMES action
    class DB,BK data
    class PC,B,J ext
```

## Arranque rápido

**Instalar, actualizar y montar juegos** en el propio servidor (también Server Core) o en uno remoto desde tu PC:

```powershell
# Doble clic en deploy.bat, o:
powershell -ExecutionPolicy Bypass -File .\setup\deploy.ps1
```

Pregunta si trabajar en este equipo o por red (IP, usuario y contraseña), detecta si hay que
instalar o actualizar conservando configuración, usuarios, juegos y partidas, y desde el mismo
menú asegura el panel, instala un juego con SteamCMD, restaura una partida antigua y la arranca.
Guía paso a paso: [docs/deploy.md](docs/deploy.md).

**Instalar directamente en la consola del servidor** (como Administrador):

```powershell
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1
```

Al terminar, el panel queda como servicio `gamehub_service` en `http://IP_DEL_SERVIDOR:9090`.
Login inicial `admin / admin`: cambia la contraseña y `secret_key` antes de exponerlo
(`deploy.bat` → **2. Asegurar el panel**).

**Desarrollo local** (Windows 11):

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py --reload
```

## Juegos soportados

| Driver | Juego | App ID servidor |
|--------|-------|-----------------|
| `enshrouded` | Enshrouded | 2278520 |
| `windrose` | Windrose | 4129620 |
| `conan_exiles_enhanced` | Conan Exiles Enhanced | 443030 |
| `generic` | Cualquier ejecutable | — |

Puertos, archivos de configuración y problemas conocidos: [docs/games.md](docs/games.md).
Añadir un juego = un archivo en `drivers/`: [docs/adding-drivers.md](docs/adding-drivers.md).

## Documentación

**Poner en marcha**

| Página | Para |
|--------|------|
| [docs/deploy.md](docs/deploy.md) | Instalar, actualizar y montar juegos con `deploy.bat` (local o por red) |
| [docs/setup-production.md](docs/setup-production.md) | Instalar a mano en el servidor, opciones del instalador, servicio y rutas |
| [docs/configuration.md](docs/configuration.md) | Referencia de `config.yaml` y seguridad |

**Operar**

| Página | Para |
|--------|------|
| [docs/backups.md](docs/backups.md) | Crear, importar y restaurar backups (también copias antiguas de otro hosting) |
| [docs/games.md](docs/games.md) | Detalles por juego y solución de problemas |

**Desarrollar**

| Página | Para |
|--------|------|
| [docs/setup-dev-windows.md](docs/setup-dev-windows.md) | Entorno de desarrollo en Windows 11 |
| [docs/setup-dev.md](docs/setup-dev.md) | Entorno de desarrollo en WSL / Linux / macOS |
| [docs/architecture.md](docs/architecture.md) | Cómo funciona por dentro |
| [docs/adding-drivers.md](docs/adding-drivers.md) | Crear un driver para un juego nuevo |
| [docs/dependencies.md](docs/dependencies.md) | Versiones fijadas y notas de compatibilidad |

Asistentes de IA: [AGENTS.md](AGENTS.md) y las skills de `.claude/skills/`.

## Stack

Python 3.11+ · FastAPI · Jinja2 · HTMX · SQLite (aiosqlite) · Tailwind CSS · WinSW
