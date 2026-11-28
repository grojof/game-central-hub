---
type: reference
title: "Referencia de config.yaml"
description: "Todas las claves de config.yaml (app, paths, steamcmd), cómo generar secret_key y cambiar la contraseña de admin."
tags: [configuracion, seguridad]
audience: operador
related: [setup-production.md, deploy.md]
---

# Referencia de config.yaml

En producción el archivo es `C:\gamehub\app\config.yaml`. Antes de exponer el panel, cambia `secret_key` y `default_admin_password`.

Dos formas de editarlo:

- **Página Ajustes del panel** (`/settings`): `secret_key`, `session_expire_hours`, `paths.servers_base`, `paths.backups`, `paths.data`, `paths.steamcmd` y `steamcmd_auto_detect`. Al guardar reescribe el YAML (los comentarios se pierden). `secret_key` y `paths.data` necesitan reiniciar el servicio.
- **A mano** con un editor y `Restart-Service gamehub_service`.

Las actualizaciones (`setup-server.ps1` / `deploy.bat`) conservan el archivo.

```yaml
app:
  host: "0.0.0.0"
  # IP en la que escucha el panel. 0.0.0.0 = todas las interfaces.

  port: 9090
  # Puerto del panel web. Lo leen run.py y el servicio; `uvicorn main:app` directo lo ignora.
  # Si está ocupado al instalar, setup-server.ps1 usa el siguiente libre y lo guarda aquí.

  secret_key: "cambia-esto"
  # Clave para firmar las cookies de sesión. DEBE ser una cadena larga y aleatoria.
  # Cambiarla invalida todas las sesiones activas.
  # Genera una con: python -c "import secrets; print(secrets.token_hex(32))"

  session_expire_hours: 24
  # Duración de la sesión de login en horas (firma del token y caducidad de la cookie).

  default_admin_username: "admin"
  default_admin_password: "admin"
  # Credenciales del usuario admin creado en el primer arranque.
  # Una vez creado el usuario en la DB, cambiar estas líneas NO cambia la contraseña.
  # (Aún no hay formulario de cambio de contraseña en la UI; ver más abajo)

paths:
  steamcmd: "C:/gamehub/steamcmd"
  # Ruta a la carpeta de SteamCMD. El ejecutable esperado es steamcmd.exe.

  steamcmd_auto_detect: true
  # Si la ruta falla, prueba rutas comunes definidas en steamcmd.common_paths.

  servers_base: "C:/gamehub/gameservers"
  # Ruta base sugerida al añadir nuevos servidores (solo como valor por defecto en el formulario).

  backups: "C:/gamehub/gameservers/backups"
  # Carpeta donde se guardan los archivos de backup (.zip).

  data: "C:/gamehub/data"
  # Carpeta de la base de datos SQLite (hub.db). Los logs del servicio van a C:/gamehub/logs.
  # En desarrollo WSL/Linux cámbiala a una ruta local, p. ej. "./data".

steamcmd:
  installation_guide: "https://developer.valvesoftware.com/wiki/SteamCMD"
  # Guia oficial de SteamCMD.

  common_paths:
    - "C:/gamehub/steamcmd"
    - "C:/steamcmd"
    - "C:/Program Files/SteamCMD"
    - "C:/Program Files (x86)/SteamCMD"
  # Rutas comunes para la auto-deteccion.
```

## SteamCMD

- `paths.steamcmd`: ruta a la carpeta de SteamCMD (el ejecutable es `steamcmd.exe`).
- `paths.steamcmd_auto_detect`: si es `true`, busca SteamCMD en rutas comunes.
- `steamcmd.common_paths`: lista de rutas candidatas para la auto-deteccion.
- `steamcmd.installation_guide`: URL de referencia para instalar SteamCMD.

## Generar una secret_key segura

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Resultado ejemplo: `a3f8c2e1d4b7a09f3c2e8d1b4f7a0c3e8d2b5f9a1c4e7b0d3f6a9c2e5b8d1f4`

## Cambiar la contraseña de admin

Actualmente: editar `config.yaml` → `default_admin_password` **solo funciona antes del primer arranque** (cuando la DB no existe aún).

Para cambiarla después, en el servidor (`C:\gamehub\app`), con la ruta de `paths.data`:

```powershell
cd C:\gamehub\app
.\.venv\Scripts\python.exe -c "import asyncio, database, auth_utils; asyncio.run(database.init_db(r'C:\gamehub\data\hub.db')); u = asyncio.run(database.get_user_by_username('admin')); asyncio.run(database.update_user_password(u['id'], auth_utils.hash_password('NUEVA_CONTRASENA'))); print('OK')"
```

No hace falta reiniciar el servicio.
