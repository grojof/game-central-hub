# Proposal

## Why

El proyecto no tiene ni un test, y el rediseño que viene (estados, trabajos, nueva interfaz) toca
el núcleo del panel: sin una red de seguridad automática cada cambio puede romper en silencio lo que
ya funciona en el servidor de producción. Además, hoy no es posible probar el panel sin tocar el
`config.yaml` real del repositorio, las dependencias transitivas se instalan sin fijar ni verificar
(así llegaron a producción `starlette` y `python-multipart` con vulnerabilidades) y desarrollo
(Python 3.12), CI (inexistente) y servidor (Python 3.14) no usan el mismo entorno. Este cambio
crea la base de calidad sobre la que se construyen todos los demás
(`analysis/2026-11-28-rediseno.md`, §2.5, §4.5, §5 decisiones 11–13 y §6 cambio 1).

## What Changes

- **Configuración con ubicación única e inyectable.** Una sola función resuelve dónde está
  `config.yaml` (variable de entorno `GAMEHUB_CONFIG` o, si no existe, la carpeta de la
  aplicación) y la usan el panel, el lanzador, la página Ajustes, la persistencia de SteamCMD y
  `manage.py`. Las escrituras pasan a ser atómicas. Si la configuración no existe o no se puede
  leer, el arranque falla con un mensaje claro en lugar de una traza.
- **Arnés de tests Python**: pytest + `TestClient`, capas unidad / API / CLI / integración con
  marcadores, fixtures con configuración, base de datos y carpetas temporales, utilidad de espera
  por condición (sin `sleep`) y pruebas de caracterización de los módulos que el rediseño va a
  tocar (restauración de backups, E/S de configuración de los drivers, autenticación, `manage.py`).
- **PowerShell comprobable**: `deploy.ps1` y `setup-server.ps1` se pueden cargar sin ejecutar su
  programa principal; Pester 5 y PSScriptAnalyzer con reglas para PowerShell 5.1 y una
  comprobación de que los scripts son ASCII.
- **Dependencias bloqueadas y verificadas**: `requirements.in` (directas) → `requirements.txt`
  generado con todo el árbol fijado y con hashes, válido para Windows y Linux; el instalador
  instala con `--require-hashes` y solo paquetes binarios. Dependencias de desarrollo aparte.
  `pip-audit` en CI.
- **Python 3.14 como única versión soportada**: declarada en el proyecto, usada en CI y en el
  entorno de desarrollo; el instalador usa 3.14.10 por defecto y **recrea el entorno virtual si
  fue creado con otra versión**.
- **Paquete e instalación solo con archivos de ejecución**: una lista única de exclusiones (tests,
  specs, skills, análisis, docs, herramientas de desarrollo) compartida por el instalador y la
  herramienta de deploy.
- **CI en GitHub Actions**: tests Python en Linux, tests de Windows + Pester + PSScriptAnalyzer
  en Windows PowerShell 5.1 (filtrado por rutas), `pip-audit` y `openspec validate --strict`.
- **Gobierno del repo**: sección "flujo con specs y nivel de calidad" en `AGENTS.md`,
  `CHANGELOG.md`, `LICENSE` **MIT** y `THIRD_PARTY_NOTICES.md`; las skills propias, que declaraban
  Apache-2.0, pasan a MIT como el resto del proyecto. El repositorio sigue siendo privado; la
  licencia no obliga a publicarlo.

**Fuera de alcance**: cualquier cambio de funcionalidad, interfaz o ciclo de vida de los
servidores de juego; actualizar `fastapi`/`uvicorn` (va con su propio cambio, ya con tests); la
caché de prerequisitos y la verificación de descargas del instalador (cambio
`prerequisites-cache`); dividir los scripts PowerShell en módulos; protección de ramas en GitHub
(depende del plan de la cuenta). El cambio 0 (PR #1) se rebasa después sobre este y añade sus
propios tests de regresión.

**Impacto para el operador**: ninguno visible en el uso diario. En la siguiente actualización el
instalador verifica cada paquete por hash, puede recrear el entorno virtual (tarda un poco más
esa vez) y deja de copiar al servidor archivos que no hacen falta para ejecutar el panel. Si la
configuración falta o está dañada, el servicio lo dice claramente en su log.

## Capabilities

### New Capabilities

- `panel-config`: dónde vive la configuración del panel, cómo la localizan todos los componentes
  y cómo se lee y se escribe de forma segura.
- `panel-installer`: comportamiento de `setup-server.ps1` al instalar o actualizar — versión de
  Python, entorno virtual, instalación verificada de dependencias y qué archivos se copian.
- `deploy-tool`: comportamiento de `deploy.ps1`/`manage.py` — en este cambio, qué contiene el
  paquete que se envía al servidor.

### Modified Capabilities

Ninguna (no existen specs previas en `openspec/specs/`).

## Impact

- **Código**: nuevo `core/config.py`; `main.py`, `run.py`, `manage.py`, `routers/settings.py` y
  `routers/dashboard.py` pasan a usarlo. `setup/setup-server.ps1` (versión de Python, recreación
  del venv, `pip --require-hashes --only-binary`, exclusiones) y `setup/deploy.ps1` (exclusiones)
  ganan una guarda para poder cargarse sin ejecutarse. Nuevo `setup/runtime-exclude.txt`.
- **Dependencias**: `requirements.in`, `requirements.txt` (generado con hashes),
  `requirements-dev.in`/`requirements-dev.txt`; `uv` como herramienta de desarrollo solo para
  generar los bloqueos. Pester 5 y PSScriptAnalyzer como herramientas de desarrollo.
- **Archivos nuevos**: `pyproject.toml` (metadatos y configuración de pytest/coverage),
  `.python-version`, `tests/**`, `.github/workflows/ci.yml`, `PSScriptAnalyzerSettings.psd1`,
  `CHANGELOG.md`, `LICENSE`, `THIRD_PARTY_NOTICES.md`.
- **Documentación**: `AGENTS.md`, `docs/setup-dev-windows.md`, `docs/setup-dev.md`,
  `docs/dependencies.md`, `docs/configuration.md`, `docs/setup-production.md`; skills
  `hub-core` y `game-hub-driver`.
- **Servidores ya instalados**: la primera actualización tras este cambio recrea el `.venv` si no
  es de Python 3.14 y reinstala dependencias verificadas; `config.yaml`, datos y juegos no se tocan.
