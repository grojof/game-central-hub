# Spec Delta

## Purpose

Define cómo `setup-server.ps1` instala o actualiza el panel en el servidor: qué versión de Python
usa, cómo prepara el entorno virtual, cómo instala dependencias verificadas y qué archivos copia.

## ADDED Requirements

### Requirement: Versión de Python soportada
El instalador SHALL ejecutar el panel con CPython 3.14. Si ya hay un Python 3.14.x en el
servidor SHALL usarlo; si no, SHALL instalar la versión de parche configurada por defecto
(3.14.10). Nunca SHALL usar otra versión menor de Python.

#### Scenario: Python 3.14 ya instalado
- **GIVEN** el servidor tiene Python 3.14.x
- **WHEN** se ejecuta el instalador
- **THEN** usa ese Python sin instalar otro

#### Scenario: Solo hay otra versión de Python
- **GIVEN** el servidor solo tiene Python 3.12
- **WHEN** se ejecuta el instalador
- **THEN** instala Python 3.14.10 y lo usa para el panel

#### Scenario: Sin Python 3.14 y con instalación de Python desactivada
- **GIVEN** el servidor no tiene Python 3.14 y se indica no instalar Python
- **WHEN** se ejecuta el instalador
- **THEN** termina con error indicando que falta Python 3.14 y cómo instalarlo
- **AND** no modifica la aplicación instalada

### Requirement: Entorno virtual acorde a la versión de Python
El entorno virtual de la aplicación SHALL estar creado con el Python 3.14 en uso. Si existe uno
creado con otra versión menor, o está incompleto, el instalador SHALL recrearlo; la configuración,
los datos y los servidores de juego no SHALL modificarse por ello.

#### Scenario: Entorno virtual de otra versión
- **GIVEN** el entorno virtual existente fue creado con Python 3.12
- **WHEN** se ejecuta el instalador
- **THEN** el entorno virtual queda recreado con Python 3.14
- **AND** `config.yaml`, la carpeta de datos y la de servidores de juego quedan intactos

#### Scenario: Entorno virtual correcto
- **GIVEN** el entorno virtual existente es de Python 3.14
- **WHEN** se ejecuta el instalador
- **THEN** lo reutiliza sin recrearlo

#### Scenario: Entorno virtual dañado
- **GIVEN** la carpeta del entorno virtual existe pero le falta el ejecutable de Python
- **WHEN** se ejecuta el instalador
- **THEN** lo recrea

### Requirement: Instalación verificada de dependencias
El instalador SHALL instalar exactamente el conjunto de dependencias bloqueado del proyecto,
comprobando el hash de cada paquete y usando solo paquetes precompilados. Si un paquete no
coincide, falta o necesitaría compilarse, SHALL detenerse con un mensaje que nombre el paquete y
qué hacer.

#### Scenario: Conjunto bloqueado íntegro
- **WHEN** se ejecuta el instalador con el archivo de dependencias bloqueado del proyecto
- **THEN** el entorno virtual contiene exactamente las versiones bloqueadas

#### Scenario: Hash que no coincide
- **GIVEN** un paquete descargado no coincide con su hash bloqueado
- **WHEN** se ejecuta el instalador
- **THEN** termina con error nombrando el paquete
- **AND** no da la instalación por completada

#### Scenario: Paquete que necesitaría compilarse
- **GIVEN** para un paquete bloqueado no hay versión precompilada para el servidor
- **WHEN** se ejecuta el instalador
- **THEN** termina con error nombrando el paquete en lugar de intentar compilarlo

#### Scenario: Fallo tras detener el servicio
- **GIVEN** el servicio del panel estaba en marcha y el instalador lo detuvo para actualizar
- **WHEN** la instalación de dependencias falla
- **THEN** el instalador intenta arrancar de nuevo el servicio antes de terminar con error

### Requirement: Solo archivos de ejecución en la aplicación instalada
El instalador SHALL copiar a la carpeta de la aplicación únicamente los archivos necesarios para
ejecutar el panel. No SHALL copiar tests, specs, skills de asistentes, análisis, documentación,
herramientas de desarrollo, scripts de instalación ni cachés o entornos locales.

#### Scenario: Carpetas de desarrollo excluidas
- **GIVEN** el origen contiene `tests/`, `openspec/`, `.agents/`, `.claude/`, `analysis/`, `docs/`, `tools/` y `setup/`
- **WHEN** se ejecuta el instalador
- **THEN** ninguna de esas carpetas aparece en la carpeta de la aplicación
- **AND** sí aparecen el código, las plantillas, los estáticos, `manage.py`, `run.py` y el archivo de dependencias bloqueado

### Requirement: Conservación de la configuración en actualizaciones
Si la carpeta de la aplicación ya tiene `config.yaml`, el instalador SHALL conservarlo y no
sobrescribirlo con el del origen. En una instalación nueva SHALL copiar el del origen.

#### Scenario: Actualización con configuración existente
- **GIVEN** la aplicación instalada tiene un `config.yaml` con una `secret_key` propia
- **WHEN** se ejecuta el instalador desde un origen que trae otro `config.yaml`
- **THEN** la `secret_key` instalada no cambia

#### Scenario: Instalación nueva
- **GIVEN** la carpeta de la aplicación no tiene `config.yaml`
- **WHEN** se ejecuta el instalador
- **THEN** queda copiado el `config.yaml` del origen
