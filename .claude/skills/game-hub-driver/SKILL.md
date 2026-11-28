---
name: game-hub-driver
description: >
  Crea o modifica un driver de servidor de juego para Game Central Hub.
  Trigger: cuando el usuario pide añadir soporte para un nuevo juego, crear un nuevo driver,
  modificar cómo se instala/arranca/configura/hace backup de un juego existente, o adaptar
  el driver genérico a un juego específico.
license: Apache-2.0
metadata:
  author: guillermo-rojo
  version: "1.1"
---

## Context7 — Consultar si el juego usa Steam o protocolo específico

| Librería | Context7 ID | Cuándo consultar |
|----------|-------------|------------------|
| FastAPI | `/websites/fastapi_tiangolo` | Si el driver necesita endpoints propios |
| SteamDB / Valve docs | búsqueda web | App IDs, parámetros de lanzamiento, rutas de config |

Para cualquier duda sobre la API del driver base, consulta primero el archivo
`drivers/base.py` y el skill `hub-core` antes de tocar infraestructura.

## When to Use

- Añadir soporte para un nuevo juego de Steam o no-Steam
- Modificar cómo arranca, para o hace backup un juego ya soportado
- Adaptar campos de configuración visibles en la UI para un juego
- Implementar lectura/escritura de archivos de config específicos del juego

## Critical Patterns

### Reglas obligatorias

1. **Un archivo = un driver.** Crea `drivers/{nombre}.py`. El nombre debe ser minúsculas sin espacios.
2. **Siempre instanciar `DRIVER` al final del archivo.** El loader busca exactamente `DRIVER = UnaClase()`.
3. **`driver_name` = nombre del archivo** (sin `.py`). Son el mismo identificador.
4. **No registrar manualmente.** El `driver_loader.py` escanea la carpeta automáticamente al arrancar.
5. **Steam games: no sobreescribir `get_install_command`** salvo casos especiales (betas, login con cuenta). El base ya implementa el comando SteamCMD correcto.
6. **`get_backup_paths` devuelve rutas absolutas.** Usa `Path(install_path) / "subcarpeta"`.
7. **`get_start_command` devuelve lista de strings** — nunca una string única con espacios.

### IDs importantes de Steam

Los App IDs son del **servidor dedicado** (Tools en Steam Library), NO del juego cliente.
Windrose cliente: 3041230 → Windrose servidor: **4129620**

### App IDs de los drivers actuales

| Driver | Servidor (SteamCMD) | Cliente | Config |
|--------|--------------------|---------|--------|
| `windrose` | 4129620 | 3041230 | `<install>/R5/ServerDescription.json` |
| `conan_exiles_enhanced` | 443030 | 440900 | `ConanSandbox/Saved/Config/WindowsServer/*.ini` |
| `enshrouded` | 2278520 | 1203620 | `<install>/enshrouded_server.json` |

### Hooks opcionales de `GameDriver` (ver `drivers/base.py`)

| Hook | Para qué |
|------|----------|
| `requires = ["steamcmd"]` | Comprobado antes de instalar/añadir |
| `uses_stdout()` → `False` | El juego escribe log a fichero: se redirige stdout a DEVNULL |
| `get_log_path()` | Fichero que el panel hace *tail* en la consola |
| `pre_start()` / `pre_update()` | Limpieza (locks), DLLs, reglas de firewall |
| `restore_fallback_path()` | Dónde va un archivo del ZIP que no encaja en `get_backup_paths()` |
| `pre_restore(path, destinations)` / `post_restore()` | Apartar la partida actual (solo si el ZIP la trae) / corregir IPs o rutas de otra máquina |
| `UE5DriverMixin` | Limpia `LOCK` de RocksDB tras un kill duro (Unreal Engine 5) |

### Restauración de backups

El restaurador (`core/backup_manager.plan_restore`) solo escribe dentro de
`get_backup_paths()`. Acepta ZIPs con una carpeta raíz extra y, vía
`restore_fallback_path()`, archivos sueltos. Si dos entradas caen en el mismo
destino lo rechaza (evita mezclar partidas). Un ZIP sin archivos reconocibles
devuelve error, nunca un falso "restaurado". Los mensajes del router de backups
devuelven siempre HTTP 200: htmx 1.9 no pinta respuestas 4xx/5xx.

### Escribir config del juego sin perder datos

- Si el archivo existe pero no se puede parsear, **no lo sobrescribas**: lanza `ValueError`
  (el router lo muestra). Solo usa una plantilla por defecto si el archivo no existe.
- Conserva las claves que no gestionas (lee, fusiona, escribe).
- Los campos `password` llegan vacíos si el usuario no los tocó: el router ya rellena el
  valor actual (del disco si `read_config_file` devuelve algo, si no de la BD).

## Code Examples

### Driver mínimo funcional

```python
from drivers.base import GameDriver, ConfigField

class MiJuegoDriver(GameDriver):
    driver_name  = "mijuego"
    display_name = "Mi Juego"
    description  = "Descripción breve del juego"
    steam_app_id = 123456   # None si no es Steam

    def get_start_command(self, install_path: str, config: dict) -> list[str]:
        return [f"{install_path}/MiJuego_Server.exe", "-port", "7777"]

    def get_backup_paths(self, install_path: str) -> list[str]:
        from pathlib import Path
        return [str(Path(install_path) / "Saves")]

    def get_config_schema(self) -> list[ConfigField]:
        return [
            ConfigField(key="ServerName", label="Nombre",       type="text",   required=True),
            ConfigField(key="MaxPlayers", label="Max jugadores", type="number", default=10),
            ConfigField(key="Password",   label="Contraseña",   type="password"),
        ]

DRIVER = MiJuegoDriver()
```

### Leer/escribir config JSON del juego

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

### Parada graciosa por stdin

```python
def get_stop_input(self, config: dict) -> str | None:
    return "stop\n"   # None = kill directo (por defecto)
```

### Steam con beta branch o login no-anónimo

```python
def get_install_command(self, steamcmd_path: str, install_path: str) -> list[str] | None:
    return [
        steamcmd_path,
        "+force_install_dir", install_path,
        "+login", "anonymous",
        "+app_update", str(self.steam_app_id), "-beta", "experimental", "validate",
        "+quit",
    ]
```

## ConfigField types disponibles

| `type`       | Control HTML       | Notas                                      |
|--------------|--------------------|--------------------------------------------|
| `text`       | input text         |                                            |
| `password`   | input password     | valor no se muestra en pantalla            |
| `number`     | input number       | se convierte a int en el router            |
| `checkbox`   | input checkbox     | valor boolean en config dict               |
| `select`     | select             | requiere `options=[("valor","Label"), ...]` |
| `textarea`   | textarea           | para texto multilínea                      |

## Commands

```bash
# Verificar que el driver se cargó correctamente
uvicorn main:app --reload
# Mira los logs de arranque: "Loaded driver: nombredeljuego (Nombre del Juego)"

# Ver todos los drivers cargados (Python REPL)
from core.driver_loader import list_drivers
list_drivers()
```

## Resources

- **Template**: Ver [assets/driver_template.py](assets/driver_template.py)
- **Base class**: Ver [../../../drivers/base.py](../../../drivers/base.py)
- **Referencia JSON + restore**: Ver [../../../drivers/enshrouded.py](../../../drivers/enshrouded.py)
- **Referencia UE5**: Ver [../../../drivers/windrose.py](../../../drivers/windrose.py)
- **Referencia INI + mods**: Ver [../../../drivers/conan_exiles_enhanced.py](../../../drivers/conan_exiles_enhanced.py)
- **Docs**: Ver [../../../docs/adding-drivers.md](../../../docs/adding-drivers.md)
