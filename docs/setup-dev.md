---
type: how-to
title: "Entorno de desarrollo en WSL / Linux / macOS"
description: "Desarrollar y probar el panel sin Windows Server usando el mock server."
tags: [desarrollo, wsl, linux]
audience: desarrollador
related: [setup-dev-windows.md]
---

# Entorno de desarrollo (WSL / Linux / macOS)

Guía para desarrollar y probar el panel sin necesitar Windows Server.

Para desarrollo en Windows 11, ver [docs/setup-dev-windows.md](setup-dev-windows.md).
Para producción en Windows Server, ver [docs/setup-production.md](setup-production.md).

## Requisitos

- Windows 10/11 con WSL2, o cualquier Linux, o macOS
- Python 3.11 o superior

## Instalación en WSL (Ubuntu)

```bash
# 1. Instalar Python si no está
sudo apt update && sudo apt install python3 python3-pip python3-venv -y

# 2. Clonar / abrir la carpeta del proyecto
cd /ruta/al/proyecto

# 3. Ejecutar el script de setup
bash setup/setup-dev.sh

# 4. Activar el entorno
source .venv/bin/activate

# 5. Usar rutas locales: config.yaml apunta paths.* a C:\gamehub, que en Linux no existe.
#    Edita config.yaml y pon, por ejemplo:  data: ./data   servers_base: ./gameservers
#    backups: ./gameservers/backups

# 6. Arrancar con recarga automática (host/puerto de config.yaml)
python run.py --reload
```

Accede en `http://localhost:9090` desde Windows.

## Probar sin juegos reales

Los servidores Windows-only (Windrose, etc.) no arrancan en WSL.  
Usa el mock server para probar la gestión de procesos y logs:

1. Añade un servidor en el panel con driver `generic`
2. Config:
   - **Executable**: `/ruta/al/proyecto/.venv/bin/python`
   - **Arguments**: `/ruta/al/proyecto/tools/mock_server.py --name TestServer`
   (rutas absolutas: el proceso arranca en la carpeta del servidor; los argumentos no admiten comillas)
3. Dale a Start — verás logs en tiempo real en la consola

El mock simula conexiones de jugadores, autosaves y eventos aleatorios.

## Desarrollo con recarga automática

El flag `--reload` de uvicorn detecta cambios en archivos Python y recarga el servidor automáticamente. Los cambios en templates HTML se reflejan al refrescar el navegador (sin recarga del servidor).

## Estructura de datos en desarrollo

La base de datos es `<paths.data>/hub.db` (con el paso 5, `./data/hub.db`). Para empezar limpio:
```bash
rm data/hub.db
```
Se regenera automáticamente al arrancar.

## Limitaciones en WSL vs Windows Server

| Función | WSL/Linux | Windows Server |
|---------|-----------|---------------|
| Panel web | ✅ | ✅ |
| Mock server | ✅ | ✅ |
| Enshrouded / Windrose / Conan (Windows-only) | ❌ | ✅ |
| SteamCMD install | ❌ (descarga la versión Windows) | ✅ |
| Servicio Windows | ❌ | ✅ |
