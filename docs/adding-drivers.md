---
type: how-to
title: "Añadir soporte para un nuevo juego"
description: "Cómo escribir un driver en drivers/: interfaz GameDriver, ConfigField, config del juego, hooks de arranque y restauración."
tags: [drivers, desarrollo, steamcmd]
audience: desarrollador
related: [games.md, architecture.md, backups.md]
---

# Añadir soporte para un nuevo juego

Un driver es un archivo Python en `drivers/` que implementa la interfaz `GameDriver`.  
El sistema lo carga automáticamente al arrancar — no hay registro manual.

## Plantilla mínima

Crea `drivers/nombredeljuego.py`:

```python
from drivers.base import GameDriver, ConfigField

class MiJuegoDriver(GameDriver):
    driver_name  = "nombredeljuego"    # identificador interno (sin espacios)
    display_name = "Nombre del Juego"  # mostrado en la UI
    description  = "Breve descripción"
    steam_app_id = 123456              # App ID del servidor dedicado en SteamDB
                                       # None si no es Steam

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        # Devuelve el comando para arrancar el servidor
        return [f"{install_path}/MiJuegoServer.exe", "-port", "7777"]

    def get_backup_paths(self, install_path: str) -> list[str]:
        # Devuelve las rutas a incluir en el backup (relativas o absolutas)
        return [f"{install_path}/Saves"]

    def get_config_schema(self) -> list[ConfigField]:
        # Campos que aparecen en la pestaña "Configuración" de la UI
        return [
            ConfigField(key="ServerName", label="Nombre", type="text", required=True),
            ConfigField(key="MaxPlayers", label="Max jugadores", type="number", default=10),
            ConfigField(key="Password",   label="Contraseña",   type="password"),
        ]

DRIVER = MiJuegoDriver()
```

Reinicia el panel — el driver aparece en el desplegable al añadir un servidor.

## Tipos de ConfigField

| `type` | Control HTML |
|--------|-------------|
| `text` | `<input type="text">` |
| `password` | `<input type="password">` |
| `number` | `<input type="number">` |
| `checkbox` | `<input type="checkbox">` |
| `select` | `<select>` — requiere `options=[("valor","Label"), ...]` |
| `textarea` | `<textarea>` |

## Leer y escribir el archivo de configuración del juego

Si el juego usa un archivo de config propio (JSON, INI, etc.), sobreescribe estos métodos:

```python
import json
from pathlib import Path

def read_config_file(self, install_path: str) -> dict:
    path = Path(install_path) / "config" / "server.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}

def write_config_file(self, install_path: str, config: dict):
    path = Path(install_path) / "config" / "server.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
```

Los valores del formulario de la UI se pasan directamente al `config` dict.

Si el juego reescribe su config al apagarse (Enshrouded lo hace), indícalo en `help_text`:
los cambios hechos con el servidor arrancado se pierden.

## Parar el servidor

**Stop** termina el árbol de procesos (`TerminateProcess`) y lo mata a los 10 s si sigue vivo.
`get_stop_input()` existe en `GameDriver` para una futura parada limpia por stdin, pero
`process_manager.stop()` todavía no lo usa: no dependas de él para guardar partida.

## Hooks opcionales

| Hook | Por defecto | Úsalo para |
|------|-------------|------------|
| `requires = ["steamcmd"]` | `[]` | Exigir SteamCMD antes de instalar |
| `get_update_command(steamcmd, path)` | = install | Lógica de actualización distinta |
| `uses_stdout()` | `True` | Devuelve `False` si el juego solo escribe a fichero (stdout → DEVNULL) |
| `get_log_path(path)` | `None` | Fichero que la consola del panel sigue con *tail* |
| `pre_start(path)` / `pre_update(path)` | nada | Limpiar locks, copiar DLLs, abrir firewall |
| `restore_fallback_path(path, member)` | `None` | Recolocar archivos de un ZIP que no encajan en `get_backup_paths()` |
| `pre_restore(path, destinations)` / `post_restore(path)` | `None` | Apartar la partida actual (solo si `destinations` la tocan) / corregir IPs o rutas de otra máquina; devuelven un mensaje para la UI |

Mixins y extras:

- `UE5DriverMixin` — borra los `LOCK` de RocksDB que deja un kill duro (Unreal Engine 5).
  Implementa `_rocksdb_root()` y `_process_name_fragment()`.
- **Mods** — si el driver define `list_mods`, `get_workshop_download_command`,
  `install_downloaded_mod` y `remove_mod`, el panel muestra la pestaña *Mods* (ver Conan).

Cómo usa la restauración estos hooks: [backups.md](backups.md).

## Juegos Steam — instalación automática

Si el driver tiene `steam_app_id`, la instalación via SteamCMD funciona automáticamente con el botón "Install / Update" del panel. No hace falta sobreescribir `get_install_command` salvo casos especiales (login con cuenta, beta branches, etc.):

```python
def get_install_command(self, steamcmd_path: str, install_path: str) -> list[str] | None:
    # Ejemplo con beta branch
    return [
        steamcmd_path,
        "+force_install_dir", install_path,
        "+login", "anonymous",
        "+app_update", str(self.steam_app_id), "-beta", "public", "validate",
        "+quit",
    ]
```

## Drivers existentes como referencia

- `drivers/enshrouded.py` — config JSON que conserva claves desconocidas, firewall en `pre_start`, hooks de restauración
- `drivers/windrose.py` — Unreal Engine 5 (`UE5DriverMixin`), log a fichero, selector de mundos
- `drivers/conan_exiles_enhanced.py` — tres `.ini`, mods de Steam Workshop
- `drivers/generic.py` — cualquier ejecutable, configuración mínima

Detalles de cada juego para operadores: [games.md](games.md). Plantilla y reglas para asistentes
de IA: `.claude/skills/game-hub-driver/`.
