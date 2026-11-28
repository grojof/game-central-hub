# Spec Delta

## Purpose

Define el comportamiento de la herramienta de deploy (`deploy.ps1` y su CLI de servidor
`manage.py`) al preparar y enviar el panel a un servidor, local o remoto por WinRM.

## ADDED Requirements

### Requirement: Paquete solo con archivos necesarios
El paquete que la herramienta envía al servidor SHALL contener únicamente lo necesario para que
el instalador instale y ejecute el panel: el código de la aplicación, sus plantillas y estáticos,
`manage.py`, `run.py`, el archivo de dependencias bloqueado y la carpeta `setup/`. No SHALL
incluir tests, specs, skills de asistentes, análisis, documentación, herramientas de desarrollo ni
cachés o entornos locales.

#### Scenario: Contenido del paquete
- **GIVEN** el proyecto contiene `tests/`, `openspec/`, `.agents/`, `.claude/`, `analysis/`, `docs/`, `tools/` y un entorno virtual local
- **WHEN** la herramienta construye el paquete
- **THEN** el paquete no contiene ninguna entrada bajo esas carpetas
- **AND** contiene `main.py`, `manage.py`, `run.py`, el archivo de dependencias bloqueado y `setup/setup-server.ps1`

#### Scenario: Actualización sin configuración
- **GIVEN** el servidor ya tiene `config.yaml`
- **WHEN** la herramienta construye el paquete para actualizar
- **THEN** el paquete no contiene `config.yaml`

### Requirement: Mismas exclusiones que el instalador
La herramienta de deploy y el instalador SHALL obtener la lista de exclusiones de una misma fuente
versionada, de modo que lo que el paquete omite y lo que el instalador no copia no puedan
divergir. La única diferencia permitida es que el paquete sí incluye `setup/`, que el instalador
necesita para ejecutarse.

#### Scenario: Nueva exclusión
- **GIVEN** se añade una carpeta a la lista común de exclusiones
- **WHEN** la herramienta construye un paquete y el instalador copia la aplicación
- **THEN** esa carpeta falta tanto en el paquete como en la aplicación instalada
