# Tasks

## 1. Entorno y andamiaje

- [ ] 1.1 Instalar Python 3.14.10 en el equipo de desarrollo y recrear `.venv` con él (design D7); verificar que `.venv\Scripts\python.exe --version` devuelve `Python 3.14.10`.
- [ ] 1.2 Crear `.python-version` y `pyproject.toml` con `requires-python = ">=3.14,<3.15"`, pytest (`testpaths`, `--strict-markers`, `--strict-config`, marcadores `integration` y `windows`, `filterwarnings = error`) y coverage (D3, D7); verificar que `pytest --collect-only` termina sin errores ni avisos de configuración.
- [ ] 1.3 Crear `requirements.in` (las directas actuales) y `requirements-dev.in` (pytest, httpx, pytest-cov, pip-audit, uv) y generar `requirements.txt` y `requirements-dev.txt` con `uv pip compile --universal --generate-hashes --python-version 3.14` (D6); verificar en un venv limpio que `pip install --require-hashes --only-binary=:all: -r requirements-dev.txt` y `pip check` pasan.
- [ ] 1.4 Crear `tests/` (unit, api, cli, integration, ps), `tests/conftest.py` con las fixtures `config_file`, `app_client`, `logged_in_client`, `db` y `reset_runtime`, y `tests/helpers.py` con `wait_until` (D2, D3); verificar con un test que la página `/login` responde 200 usando solo archivos temporales y que el `config.yaml` del repo no cambia (hash antes y después).

## 2. Configuración única (`panel-config`)

- [ ] 2.1 Escribir los tests unitarios que fallan de resolución, carga y guardado (escenarios "Sin variable de entorno", "Con variable de entorno", "Archivo inexistente", "YAML inválido", "Contenido que no es un mapa", "Fallo al escribir", "Sin archivos temporales residuales", "Claves ajenas conservadas"); verificar que fallan porque `core/config.py` no existe.
- [ ] 2.2 Implementar `core/config.py` (D1) con escritura atómica; verificar que los tests de 2.1 pasan.
- [ ] 2.3 Escribir los tests API/CLI que fallan: Ajustes y la persistencia de SteamCMD (con `install_steamcmd` simulado) escriben en el archivo inyectado y no en el del repo; `manage.py secure` escribe en el inyectado; el lanzador toma host y puerto del inyectado; el arranque registra la ruta en uso; arranque con configuración ausente o inválida sale con código distinto de cero y mensaje con la ruta; Ajustes muestra un error, y no "guardado", si la escritura falla (escenarios de "Todos los componentes usan la misma configuración", "El registro indica qué archivo se usa", "Arranque con configuración ausente o inválida" y "Fallo al escribir"); verificar que fallan.
- [ ] 2.4 Conectar `main.py`, `run.py`, `manage.py`, `routers/settings.py` y `routers/dashboard.py` a `core/config.py` y añadir el mensaje de error de Ajustes; verificar que los tests de 2.3 pasan.
- [ ] 2.5 Sustituir `datetime.utcnow` en `core/process_manager.py` para cumplir `filterwarnings = error` (D3); verificar que la suite completa pasa sin advertencias.
- [ ] 2.6 Documentar `GAMEHUB_CONFIG`, los mensajes de arranque y la escritura atómica en `docs/configuration.md` y en la skill `hub-core`; verificar que `docs-check` pasa.

## 3. Pruebas de caracterización Python

- [ ] 3.1 Tests de `core/backup_manager` (D4): restauración directa, con carpeta raíz extra, archivos sueltos vía driver, rechazo de duplicados, protección zip-slip, ZIP sin contenido reconocible, `.part` eliminado tras fallo, carpeta vacía al importar; verificar que pasan sobre el código actual.
- [ ] 3.2 Tests de E/S de configuración de drivers: Enshrouded (conserva claves desconocidas, solo toca grupos con contraseña, límite de jugadores, rechaza JSON corrupto, `post_restore` cambia IP ajena, `pre_restore` solo aparta si hay partida, guarda de `saveDirectory`), Windrose (envoltorio `ServerDescription_Persistent`) y Conan (ida y vuelta de los tres INI); verificar que pasan.
- [ ] 3.3 Tests API de autenticación: sin sesión redirige a `/login`, login incorrecto 401, correcto 303 con cookie cuya duración es `session_expire_hours`, logout, WebSocket de logs rechaza sin cookie; verificar que pasan.
- [ ] 3.4 Tests de `manage.py`: `create-server` (nuevo, reutilizado, mismo nombre con otro driver), `restore` (registra backup, restaura, devuelve avisos), `ports`, `secure` (contraseña por variable, longitud mínima) y códigos de salida de error; verificar que pasan.
- [ ] 3.5 Test de integración del gestor de procesos con el driver genérico y `tools/mock_server.py`: arranque, salida en el buffer, parada del árbol de procesos y código de salida registrado, esperando con `wait_until`; verificar que pasa con `-m integration`.
- [ ] 3.6 Medir la cobertura y fijar `fail_under` al valor medido redondeado hacia abajo (D9); verificar que bajar artificialmente la cobertura hace fallar `pytest --cov`.

## 4. PowerShell comprobable

- [ ] 4.1 Añadir la guarda de dot-sourcing a `setup/deploy.ps1` y `setup/setup-server.ps1` (D5) con un test Pester que los carga y falla si se ejecuta el programa principal; verificar que el test pasa y que ejecutar `deploy.bat` muestra el menú como antes.
- [ ] 4.2 Crear `PSScriptAnalyzerSettings.psd1` (compatibilidad 5.1, exclusión justificada de `PSAvoidUsingWriteHost`) y un test Pester de "todos los `.ps1`/`.bat` son ASCII"; corregir los hallazgos; verificar que `Invoke-ScriptAnalyzer -Recurse -Settings` no informa de nada y Pester pasa en Windows PowerShell 5.1.
- [ ] 4.3 Tests Pester de caracterización de `deploy.ps1`: `Join-RemotePath`, `Get-UserCandidates`, `Invoke-OnTarget` local y remoto (con `Mock Invoke-Command`), `Invoke-Manage` (separación de líneas y código de salida), `Get-GameServers` y `Confirm-Action`; verificar que pasan.
- [ ] 4.4 Documentar en `docs/setup-dev-windows.md` cómo instalar Pester 5.9.1 y PSScriptAnalyzer 1.25.0 y ejecutar las pruebas; verificar que los comandos documentados funcionan tal cual y `docs-check` pasa.

## 5. Instalador (`panel-installer`)

- [ ] 5.1 Escribir los tests Pester que fallan de elección de Python (escenarios "Python 3.14 ya instalado", "Solo hay otra versión de Python", "Sin Python 3.14 y con instalación de Python desactivada") y del venv ("Entorno virtual de otra versión", "Entorno virtual correcto", "Entorno virtual dañado") con carpetas temporales y `Mock`; verificar que fallan por el motivo esperado.
- [ ] 5.2 Implementar en `setup-server.ps1` la versión por defecto 3.14.10, la lectura de `pyvenv.cfg` y la recreación del venv sin tocar configuración, datos ni juegos (D7); verificar que los tests de 5.1 pasan.
- [ ] 5.3 Escribir los tests que fallan de instalación verificada (pip se invoca con `--require-hashes --only-binary=:all: -r requirements.txt` y sin actualizar `pip/setuptools/wheel`; escenario "Fallo tras detener el servicio" intenta arrancar el servicio); verificar que fallan.
- [ ] 5.4 Implementar la instalación verificada de dependencias (D6); verificar que los tests de 5.3 pasan.
- [ ] 5.5 Escribir los tests que fallan de copia solo de ejecución y conservación de configuración (escenarios "Carpetas de desarrollo excluidas", "Actualización con configuración existente", "Instalación nueva") sobre un árbol temporal; verificar que fallan.
- [ ] 5.6 Crear `setup/runtime-exclude.txt` y hacer que `Copy-ProjectItem` lo lea (D8); verificar que los tests de 5.5 pasan.
- [ ] 5.7 Test marcado `windows` que crea un venv real con Python 3.14 e instala `requirements.txt` con `--require-hashes --only-binary=:all:`, y que con una copia del bloqueo con un hash alterado falla nombrando el paquete (escenarios "Conjunto bloqueado íntegro" y "Hash que no coincide"); verificar que pasa en Windows.
- [ ] 5.8 Actualizar `docs/setup-production.md` (Python 3.14.10, recreación del venv, instalación verificada) y `docs/dependencies.md` (editar `.in`, regenerar con `uv`, `pip-audit`); verificar que `docs-check` pasa.

## 6. Herramienta de deploy (`deploy-tool`)

- [ ] 6.1 Escribir los tests Pester que fallan del contenido del paquete (escenarios "Contenido del paquete" y "Actualización sin configuración") y de exclusiones comunes con el instalador ("Nueva exclusión"), construyendo paquete e instalación sobre el mismo árbol temporal; verificar que fallan.
- [ ] 6.2 Hacer que `New-DeployPackage` lea `setup/runtime-exclude.txt` (D8); verificar que los tests de 6.1 pasan y que la skill `hub-core` describe la lista común.

## 7. Integración continua

- [ ] 7.1 Crear `.github/workflows/ci.yml` con los trabajos `python`, `windows` y `specs` (D9): acciones fijadas por SHA, `permissions: contents: read`, `concurrency` con cancelación y filtros de rutas para Windows; verificar que en el PR de este cambio los tres trabajos pasan.
- [ ] 7.2 Añadir la comprobación de bloqueos al día y `pip-audit` sobre ambos bloqueos; verificar en una rama desechable que un `requirements.in` modificado sin regenerar y un test que falla a propósito ponen la CI en rojo, y borrar esa rama.
- [ ] 7.3 Añadir el trabajo `installer-e2e` (Windows, filtrado a `setup/**` y bloqueos) que ejecuta `setup-server.ps1` en una ruta temporal con un nombre de servicio de prueba y sin características de Server Core, comprueba `/login` 200 y el venv en 3.14, lo ejecuta una segunda vez y comprueba que `config.yaml` se conserva; verificar que pasa en el PR.

## 8. Gobierno del repositorio

- [ ] 8.1 Añadir a `AGENTS.md` la sección "Flujo con specs" y el nivel de calidad (D10); verificar que `docs-check` pasa y que los enlaces a `openspec/` y `analysis/` funcionan.
- [ ] 8.2 Crear `CHANGELOG.md` (Keep a Changelog) con `Unreleased` para los cambios 0 y 1; verificar que enlaza con los PR.
- [ ] 8.3 Crear `LICENSE` MIT (`Copyright (c) 2026 Guillermo Rojo`) y `THIRD_PARTY_NOTICES.md` con las licencias de lo incluido y lo descargado (D10), y cambiar a MIT la licencia de las skills `hub-core` y `game-hub-driver`; verificar que no queda ninguna mención a Apache-2.0 para código propio, que las skills de OpenSpec conservan su aviso y que ningún archivo no redistribuible (instaladores de Microsoft, SteamCMD, DLL del sistema) está versionado (`git ls-files`).
- [ ] 8.4 Completar `.gitignore` (`.coverage`, `htmlcov/`, `coverage.xml`, `cache/`, `*.db-wal`, `*.db-shm`, `.env`) y `.gitattributes` (`*.psm1`/`*.psd1` CRLF, minificados como `linguist-vendored -diff`, `tailwind.css` como generado); verificar con `git status` limpio tras ejecutar la suite y `git check-attr` sobre un archivo de cada tipo.

## 9. Verificación de integración

- [ ] 9.1 Ejecutar en local la suite completa (`pytest` con `integration` y `windows`), Pester, PSScriptAnalyzer, `pip-audit`, `openspec validate --all --strict` y `docs-check`; verificar que todo pasa y que el `config.yaml` del repo no ha cambiado.

## Workflow follow-up

- Fusionar en `main` con la CI en verde.
- Rebasar el PR #1 (`change/hotfix-security-deps`) sobre `main`, mover sus fijaciones a `requirements.in`, regenerar el bloqueo y añadir sus tests de regresión; fusionarlo.
- Desplegar en el servidor con `deploy.bat` → opción 1 y comprobar que el panel arranca con Python 3.14 y la configuración intacta.
- Archivar el cambio con `openspec archive adopt-openspec-and-tests`.
