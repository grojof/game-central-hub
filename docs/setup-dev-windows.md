---
type: how-to
title: "Entorno de desarrollo en Windows 11"
description: "Preparar el entorno de desarrollo en Windows 11, probar con el mock server y simular una instalación de producción."
tags: [desarrollo, windows]
audience: desarrollador
related: [setup-dev.md, setup-production.md]
---

# Entorno de desarrollo (Windows 11)

Guia para desarrollar en Windows 11 sin mezclar el entorno de produccion. Mantiene tu workspace limpio y permite simular una instalacion real en otra carpeta. Para produccion real, consulta docs/setup-production.md.

## Requisitos

- Windows 11
- PowerShell 5.1+ o PowerShell 7
- Python 3.11 o superior

## Preparar el entorno

```powershell
# 1. Abrir la carpeta del proyecto
cd C:\ruta\al\proyecto

# 2. Crear entorno virtual
python -m venv .venv

# 3. Activar
.\.venv\Scripts\Activate.ps1

# 4. Instalar dependencias
pip install -r requirements.txt
```

## Arrancar en modo desarrollo

```powershell
python run.py --reload
```

Accede en http://localhost:9090 (host y puerto salen de `config.yaml`; `start.bat` hace lo mismo
sin recarga). `run.py` usa `winloop` si está instalado.

Por defecto `paths.*` apunta a `C:\gamehub\...`: si en el mismo PC tienes una instalación de
producción, cambia `paths.data` (y `servers_base`/`backups`) a otra carpeta para no compartir la
base de datos.

## Probar sin juegos reales (mock server)

Los servidores Windows-only (Windrose, etc.) pueden no estar disponibles en tu entorno local. Usa el mock para probar procesos y logs:

1. Añade un servidor en el panel con driver `generic`
2. Config (el proceso arranca en la carpeta de instalación del servidor, así que usa rutas absolutas;
   los argumentos se separan por espacios y no admiten comillas):
   - Executable: `C:\ruta\al\proyecto\.venv\Scripts\python.exe`
   - Arguments: `C:\ruta\al\proyecto\tools\mock_server.py --name TestServer`
3. Dale a Start y revisa los logs en tiempo real

## Simular instalacion de produccion (opcional)

Este modo copia el proyecto a otra carpeta y usa rutas de produccion, sin tocar tu workspace.

```powershell
# Ejecutar como Administrador. Servicio con otro nombre para no tocar uno de producción.
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1 `
  -InstallRoot "C:\gamecentral-dev" `
  -AppDir "C:\gamecentral-dev\app" `
  -ServiceName "gamehub_dev" `
  -StartPort 8081 `
  -SkipServiceStart
```

Notas:
- El script instala prerequisitos, copia la app a `C:\gamecentral-dev\app`, crea su `.venv`,
  apunta `paths.*` a `C:\gamecentral-dev` y registra el servicio `gamehub_dev` sin arrancarlo.
- Edita `C:\gamecentral-dev\app\config.yaml` si quieres y arráncalo:

```powershell
Start-Service gamehub_dev
```

Para quitarlo: `C:\gamecentral-dev\tools\gamehub_dev.exe uninstall`.

## Actualizar la instalacion simulada

Cuando quieras probar el flujo de actualizacion:

```powershell
# Detener el proceso si esta corriendo
# (si esta en consola, Ctrl+C)

# Vuelve a ejecutar el instalador con los mismos parametros (sin -SkipServiceStart):
# conserva config.yaml, data y gameservers, actualiza dependencias y reinicia el servicio.
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1 -InstallRoot "C:\gamecentral-dev" -AppDir "C:\gamecentral-dev\app" -ServiceName "gamehub_dev"
```

Para probar el flujo de deploy remoto contra una VM, ver [deploy.md](deploy.md).

Para produccion real en Windows Server, ver [docs/setup-production.md](setup-production.md).
