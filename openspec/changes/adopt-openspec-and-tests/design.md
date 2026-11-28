# Design

## Context

Motivación en `proposal.md` (Why); requisitos en `specs/panel-config`, `specs/panel-installer` y
`specs/deploy-tool`. Estado actual relevante:

- La ruta de `config.yaml` se calcula por separado en cinco sitios (`main.py`, `run.py`,
  `manage.py`, `routers/settings.py`, `routers/dashboard.py`), siempre como
  `<carpeta del módulo>/config.yaml`, y dos de ellos la reescriben con `open(..., "w")` directo.
  Probar Ajustes o la instalación de SteamCMD hoy sobrescribiría el `config.yaml` del repositorio.
- Estado global de proceso: `database._db_path`, el singleton `process_manager` y
  `app.state.config` (cargado en el `lifespan` de `main.py`).
- `setup-server.ps1` y `deploy.ps1` ejecutan su programa principal al cargarse; las listas de
  exclusión están duplicadas y ya son distintas entre sí. El instalador nunca recrea el `.venv` y
  actualiza `pip/setuptools/wheel` sin fijar.
- Entorno de desarrollo en Python 3.12, servidor en 3.14; sin CI; `requirements.txt` fija solo
  dependencias directas (más tres transitivas del cambio 0).
- Restricciones: PowerShell 5.1 y scripts ASCII; repo privado en GitHub plan gratuito (minutos de
  Windows limitados); Context7 desactivado, se usan las docs oficiales.

## Goals / Non-Goals

**Goals:**
- Cualquier test puede ejecutar el panel completo (lifespan incluido) sobre una configuración,
  base de datos y carpetas temporales, sin red y sin `sleep`.
- Un único comando local reproduce lo que exige la CI.
- El árbol de dependencias de producción es reproducible y verificable byte a byte.
- Las funciones de los scripts PowerShell se prueban con Pester sin ejecutar instalaciones reales.

**Non-Goals:**
- Reescribir los scripts PowerShell como módulos (`.psm1`); se hará cuando un cambio los modifique a fondo.
- Medir o imponer cobertura alta desde el primer día (se aplica un trinquete, ver D9).
- Probar en CI lo que solo existe en un Server Core real (características FOD, WinRM entre equipos,
  SteamCMD y descargas de juegos reales).

## Decisions

### D1. Módulo único de configuración (`core/config.py`)
Funciones `resolve_config_path()` (variable `GAMEHUB_CONFIG` o `<carpeta de la app>/config.yaml`,
resuelta a absoluta), `load_config(path)` (lanza `ConfigError` con ruta, causa y línea si es YAML
inválido o no es un mapa) y `save_config(cfg, path)` atómica: escribe en un temporal del mismo
directorio, `flush` + `fsync`, `os.replace`, y borra el temporal en cualquier fallo. La ruta en uso
se guarda en `app.state.config_path`; los routers dejan de calcularla. `run.py` y `manage.py`
capturan `ConfigError`, imprimen el mensaje y salen con código 2; el `lifespan` lo registra antes
de propagarlo.
- *Alternativa descartada*: `pydantic-settings` (nueva dependencia y cambio de formato sin
  necesidad). *Descartada*: argumento de línea de comandos (el servicio WinSW y los tests lo
  tendrían más difícil que con una variable de entorno; la variable no cambia nada si no se define).

### D2. Fixtures de pytest sobre la app real, sin factoría
El `lifespan` ya lee la configuración al arrancar, así que basta con fijar `GAMEHUB_CONFIG` con
`monkeypatch.setenv` antes de abrir `TestClient(main.app)` como gestor de contexto (así se ejecuta
el lifespan, según la documentación de pruebas de FastAPI). Fixtures: `config_file` (YAML en
`tmp_path` con rutas temporales), `app_client`, `logged_in_client`, `db` y un `reset_runtime`
autouse que deja `process_manager` sin procesos (matando cualquier hijo con un tiempo máximo).
- *Alternativa descartada*: introducir `create_app()`; es mejor práctica a largo plazo pero cambia
  `main.py` más de lo necesario para este cambio. Se reconsiderará si el estado global estorba.

### D3. Capas y marcadores
`tests/unit`, `tests/api`, `tests/cli`, `tests/integration`, `tests/ps`. Marcadores declarados
con `--strict-markers`: `integration` (procesos reales, p. ej. `tools/mock_server.py` con
`sys.executable`) y `windows` (necesita Windows real). Utilidad `wait_until(predicado, timeout)`
en `tests/helpers.py` en lugar de `sleep`. `filterwarnings = error`: las advertencias rompen la
suite; se corrige la única propia conocida (`datetime.utcnow` en `core/process_manager.py`) y las
de terceros se ignoran de forma explícita y comentada, nunca en bloque.

### D4. Pruebas de caracterización
Antes del rediseño se fija con tests el comportamiento actual de `core/backup_manager`
(`plan_restore`, `apply_restore`, zip atómico, `safe_name`), E/S de configuración de los drivers
(Enshrouded, Windrose, Conan), login/redirección/sesión y `manage.py`
(`create-server`, `restore`, `secure`, `ports`). Usan datos sintéticos que reproducen los casos
reales vistos en producción (la copia de Enshrouded de enero, IP de hosting, `*.new`), nunca datos
del usuario. No corresponden a escenarios de spec; documentan lo existente para que los cambios
siguientes no lo rompan sin darse cuenta.

### D5. PowerShell comprobable con una guarda
Justo antes del programa principal de cada script:
`if ($MyInvocation.InvocationName -eq '.') { return }`. Al cargarlo con dot-sourcing desde Pester
solo se definen funciones y variables; ejecutado normalmente, nada cambia. Pester 5.9.1 y
PSScriptAnalyzer 1.25.0 fijados por versión; reglas en `PSScriptAnalyzerSettings.psd1` con
compatibilidad de sintaxis 5.1 y exclusión justificada de `PSAvoidUsingWriteHost` (son
herramientas interactivas). Un test Pester comprueba que todos los `.ps1`/`.bat` son ASCII.
- *Alternativa descartada*: pasar ya a `.psm1`; más limpio, pero toca cientos de líneas sin cambio
  de comportamiento en un cambio que no debe cambiarlo.

### D6. Bloqueo universal con hashes, instalado con pip
`requirements.in` (directas, `==`) → `requirements.txt` generado por
`uv pip compile --universal --generate-hashes --python-version 3.14` (marcadores de plataforma,
hashes de todas las wheels: sirve en Windows y en Linux/CI). Se conserva el nombre
`requirements.txt` para no romper instalador, docs ni `setup-dev.sh`. Desarrollo:
`requirements-dev.in` (pytest, httpx, pytest-cov, pip-audit, uv) con `-c requirements.txt` →
`requirements-dev.txt`. El servidor instala con `pip install --require-hashes --only-binary=:all:
-r requirements.txt` usando el `pip` que trae Python 3.14.10 (se elimina la actualización sin fijar
de `pip/setuptools/wheel`; ninguna dependencia necesita compilarse). `uv` solo se usa para generar
los bloqueos; la CI comprueba que están al día recompilando y comparando.
- *Alternativa descartada*: `pip-tools` (resuelve solo para la plataforma donde se ejecuta: un
  bloqueo generado en Windows rompe la CI en Linux por `uvloop`/`colorama`). *Descartada*: CI de
  Python solo en Windows (coste en minutos del plan gratuito).

### D7. Python 3.14 en todas partes
`.python-version` = `3.14`; `pyproject.toml` con `requires-python = ">=3.14,<3.15"` y la
configuración de pytest/coverage; instalador con `PythonInstallerVersion = 3.14.10`. Para el venv,
el instalador lee `pyvenv.cfg` (`version = 3.14.x`) y lo recrea si la versión menor no coincide o
falta `Scripts\python.exe` (los datos están fuera del venv). En desarrollo se recrea `.venv` con
3.14.10.

### D8. Lista común de exclusiones
`setup/runtime-exclude.txt`: un nombre por línea (carpeta o archivo, comparado en cualquier
nivel), comentarios con `#`. La leen `Copy-ProjectItem` (instalador) y `New-DeployPackage`
(deploy). El instalador añade por código solo `setup` y `DEPLOYED_VERSION.txt`; el deploy, solo
`config.yaml` en actualizaciones. Un test Pester construye ambas salidas sobre el mismo árbol
temporal y compara.

### D9. CI en GitHub Actions
`.github/workflows/ci.yml`, `permissions: contents: read`, acciones fijadas por SHA de commit,
`concurrency` con cancelación de ejecuciones anteriores de la misma rama:
1. `python` (ubuntu-latest, Python 3.14): instala `requirements-dev.txt` con `--require-hashes`,
   `pytest -m "not windows"` con cobertura, `pip-audit` sobre ambos bloqueos, comprobación de que
   los bloqueos están al día.
2. `windows` (windows-latest, `shell: powershell` = 5.1), filtrado por rutas (`setup/**`,
   `tests/ps/**`, `*.ps1`, `*.bat`, `drivers/**`, `core/**`, bloqueos): PSScriptAnalyzer, Pester y
   `pytest -m windows`.
3. `specs` (ubuntu): `openspec validate --all --strict` con la CLI 2.2.0 fijada.
Cobertura con trinquete: `fail_under` se fija al valor medido al terminar este cambio (redondeado
hacia abajo) y solo puede subir.

### D10. Gobierno del repositorio y licencia
`AGENTS.md` añade "Flujo con specs" (proponer → specs → diseño → tareas → aplicar con TDD →
archivar) y el nivel de calidad exigido; `CHANGELOG.md` en formato Keep a Changelog con sección
`Unreleased`. `analysis/`, `openspec/`, `tests/` y `.agents/` no se despliegan (D8).

**Licencia MIT** (`Copyright (c) 2026 Guillermo Rojo`), elegida por el propietario para que el
proyecto sea de uso libre. Es compatible con todas las dependencias, que son permisivas: MIT
(FastAPI, aiosqlite, PyYAML, anyio), BSD-3 (Starlette, Uvicorn, Jinja2, itsdangerous, psutil,
idna), Apache-2.0 (bcrypt, python-multipart) y 0BSD (htmx). Las skills propias (`hub-core`,
`game-hub-driver`) pasan de Apache-2.0 a MIT; las de OpenSpec conservan su aviso MIT de
Fission-AI. `THIRD_PARTY_NOTICES.md` recoge las licencias de lo que el repo incluye (htmx,
cabecera de Tailwind en el CSS generado, skills de OpenSpec) y las de lo que se descarga en el
servidor (dependencias Python, WinSW).

Lo que **no** es redistribuible no entra nunca en el repo ni en un paquete publicado: el
instalador de Visual C++ (solo redistribuible por titulares de Visual Studio), el runtime de
DirectX, SteamCMD y DLL del sistema como `dsound.dll`; el instalador los descarga de su fuente
oficial. Los nombres de juegos se usan solo para identificar compatibilidad (sin logos ni
apariencia de producto oficial).
- *Alternativa descartada*: licencia propietaria "todos los derechos reservados" mientras el repo
  sea privado (no es lo que quiere el propietario; MIT no obliga a publicar).

## Risks / Trade-offs

- [El bloqueo universal incluye una wheel que falta para win_amd64/cp314 y el servidor no puede
  instalar] → la CI de Windows instala el bloqueo con `--only-binary=:all:` en cada cambio de
  dependencias; el análisis previo confirmó wheels cp314 para todas las directas.
- [Recrear el venv en la primera actualización tarda más y necesita internet] → mensaje claro en
  el instalador; el rollback de `deploy.bat` sigue disponible; la caché offline llega en
  `prerequisites-cache`.
- [Estado global (`process_manager`, `database`) contamina entre tests] → fixture autouse de
  limpieza y ejecución en orden aleatorio no se activa todavía; si aparecen dependencias de orden
  se introduce `create_app()` (D2).
- [`filterwarnings = error` rompe la suite por advertencias de terceros al actualizar] → cada
  excepción se añade nominalmente con comentario y enlace al problema de origen.
- [Minutos de Windows en el plan gratuito] → trabajo de Windows filtrado por rutas, cancelación de
  ejecuciones obsoletas y Python portable en Linux.
- [La guarda de dot-sourcing se olvida en un script nuevo] → test Pester que carga cada script
  con un `Mock` que falla si se ejecuta el programa principal.

## Migration Plan

1. Fusionar este cambio en `main` con la CI en verde.
2. Rebasar `change/hotfix-security-deps` (PR #1) sobre `main`: sus fijaciones pasan a
   `requirements.in`, se regenera el bloqueo y se añaden sus tests de regresión (rutas UNC en
   `/static`, cabecera Host frente a `AuthMiddleware`, subida multipart).
3. Desplegar en el servidor con `deploy.bat` → opción 1. Si el `.venv` del servidor no es 3.14 se
   recrea; `config.yaml`, datos y juegos no se tocan.
4. Rollback: `deploy.bat` → opción 9 restaura el código anterior; el venv recreado con 3.14 es
   compatible con el código anterior (ya se ejecutaba en 3.14).

## Open Questions

- Protección de la rama `main` (comprobaciones obligatorias): los rulesets en repos privados
  pueden requerir GitHub Pro; mientras tanto la disciplina es PR + CI en verde antes de fusionar.
- `docs-check` de eunomai no está disponible en la CI (depende del plugin local); se ejecuta en
  local como parte de la lista de verificación del PR hasta encontrar una forma de ejecutarlo en CI.
