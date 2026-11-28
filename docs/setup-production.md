---
type: how-to
title: "Instalación en el servidor (manual)"
description: "Instalar Game Central Hub directamente en la consola de Windows Server con setup-server.ps1: opciones, servicio, rutas y actualización."
tags: [produccion, windows-server, instalador, servicio]
audience: operador
related: [deploy.md, configuration.md, games.md]
---

# Instalación en el servidor (manual)

Para instalar desde tu PC sin entrar al servidor, usa [deploy.md](deploy.md): ejecuta este mismo
instalador por WinRM. Esta página es para hacerlo en la consola del servidor (Server Core o con
escritorio) y como referencia del instalador.

## Requisitos

- Windows Server 2019/2022/2025 con PowerShell 5.1+.
- Consola **como Administrador**.
- Internet en la primera instalación: `python.org` (Python), `aka.ms` / `download.microsoft.com`
  (VC++ y DirectX, si no están en `setup\redist\`), `github.com` (WinSW, si no está en
  `setup\redist\`), Windows Update (características de Server Core) y PyPI (dependencias).
  `winget` es opcional.

## Instalar

En la carpeta del proyecto copiada al servidor:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1
```

o doble clic / ejecución de `install.bat`.

El instalador:

1. Crea `C:\gamehub\{app,data,logs,steamcmd,gameservers,gameservers\backups}`.
2. Para `gamehub_service` si existe.
3. Instala lo que falte: Python (rama `3.14` por defecto), Visual C++ Redistributable x64,
   *Server Core App Compatibility* (solo en Server Core), *Server-Media-Foundation* y DirectX
   End-User Runtime (más `dsound.dll`). Los usan los servidores Unreal Engine; ver [games.md](games.md).
   Usa primero los instaladores de `setup\redist\` si están.
4. Copia la aplicación a `C:\gamehub\app`, sin `setup\`, `docs\`, `tools\`, `.claude\` ni archivos
   de desarrollo. **Un `config.yaml` existente nunca se sobrescribe.**
5. Crea `.venv`, actualiza `pip`/`setuptools`/`wheel` e instala `requirements.txt`.
6. Ajusta `config.yaml`: puerto (el configurado o el siguiente libre) y `paths.*` bajo
   `C:\gamehub`. En una actualización solo rellena las rutas que falten y respeta las que cambiaste.
7. Abre el puerto del panel en el firewall (grupo *Game Central Hub*).
8. Instala el servicio con WinSW (arranque automático, reinicio si falla) y lo arranca.
9. Comprueba `http://127.0.0.1:<puerto>/login` y muestra un resumen.

Si algo falla después de parar un servicio existente, el instalador intenta arrancarlo de nuevo
antes de salir con error.

Si pide reiniciar Windows (características de Server Core), reinicia antes de arrancar juegos
Unreal Engine.

Después: login `admin / admin`. El usuario ya existe, así que `default_admin_password` ya no
cuenta: cambia la contraseña con el comando de [configuration.md](configuration.md), pon una
`secret_key` nueva en **Ajustes** y reinicia el servicio.

## Actualizar

Copia la versión nueva del proyecto y vuelve a ejecutar `setup-server.ps1`. Conserva
`config.yaml`, `data\`, `gameservers\`, `steamcmd\` y `.venv`. Desde tu PC es más cómodo
con `deploy.bat`, que además guarda una copia de la versión anterior para hacer rollback
([deploy.md](deploy.md)).

## Opciones del instalador

| Parámetro | Uso |
|-----------|-----|
| `-InstallRoot "D:\gamehub"` | Ruta base (por defecto `C:\gamehub`) |
| `-AppDir "D:\gamehub\app"` | Carpeta de la aplicación |
| `-ServiceName gamehub_dev` | Nombre del servicio (útil para una segunda instancia) |
| `-StartPort 9090` | Puerto inicial en lugar del de `config.yaml` |
| `-PythonVersion "3.13"` | Rama de Python a buscar/instalar |
| `-PythonInstallerVersion "3.14.4"` | Versión del instalador de python.org (sin `winget`) |
| `-PythonInstallerUrl "https://MIRROR/python.exe"` | Instalador propio o mirror interno |
| `-ServerCoreAppCompatSource "D:\..."` / ISO | Origen offline de la FOD App Compatibility |
| `-MediaFoundationSource "D:\..."` | Origen offline de Media Foundation |
| `-SkipPythonInstall`, `-SkipVcRuntimeInstall`, `-SkipServerCoreAppCompatInstall`, `-SkipMediaFoundationInstall` | No instalar ese prerequisito |
| `-SkipServiceStart` | Dejar todo listo sin arrancar el servicio |

## Rutas

| Ruta | Uso |
|------|-----|
| `C:\gamehub\app` | Aplicación y `config.yaml` |
| `C:\gamehub\data` | `hub.db`: usuarios, servidores registrados, backups |
| `C:\gamehub\gameservers` | Servidores de juego instalados |
| `C:\gamehub\gameservers\backups` | Backups ZIP; `import\` para copias pendientes de importar |
| `C:\gamehub\steamcmd` | SteamCMD (se instala desde el panel) |
| `C:\gamehub\logs` | Logs del servicio: `gamehub_service.out.log`, `gamehub_service.err.log` |
| `C:\gamehub\tools` | WinSW (`gamehub_service.exe` + `gamehub_service.xml`) |
| `C:\gamehub\deploy` | Solo con deploy remoto: staging y copias `backups\app-<fecha>.zip` |

## Servicio

```powershell
Get-Service gamehub_service
Restart-Service gamehub_service
Stop-Service gamehub_service
Start-Service gamehub_service
Get-Content C:\gamehub\logs\gamehub_service.err.log -Tail 50
```

Al parar el servicio se paran también los servidores de juego que gestiona.

## SteamCMD

El instalador crea `C:\gamehub\steamcmd` pero no descarga SteamCMD. Instálalo desde el
dashboard del panel (botón de SteamCMD) o a mano desde la
[guía oficial de Valve](https://developer.valvesoftware.com/wiki/SteamCMD).

## Problemas con un juego

Códigos de salida, DLLs que faltan en Server Core y puertos: [games.md](games.md).
