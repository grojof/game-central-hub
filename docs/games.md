---
type: reference
title: "Juegos soportados"
description: "Referencia por driver — App IDs de SteamCMD, puertos, archivos de configuración, rutas de backup y problemas conocidos en Windows Server."
tags: [drivers, enshrouded, windrose, conan-exiles, steamcmd, puertos]
audience: operador
related: [adding-drivers.md, backups.md, setup-production.md]
---

# Juegos soportados

| Driver | Juego | App ID servidor | Puertos | Config editable en el panel |
|--------|-------|-----------------|---------|-----------------------------|
| `enshrouded` | Enshrouded | 2278520 | `queryPort` UDP (15637 por defecto) | `enshrouded_server.json` |
| `windrose` | Windrose | 4129620 | P2P (sin puerto fijo) | `R5/ServerDescription.json` |
| `conan_exiles_enhanced` | Conan Exiles Enhanced | 443030 | 7777 UDP juego, 27015 UDP query | `ConanSandbox/Saved/Config/WindowsServer/*.ini` |
| `generic` | Cualquier ejecutable | — | Los del juego | Ruta del `.exe` y argumentos |

Todos los drivers Steam se instalan y actualizan con **Install / Update** (SteamCMD anónimo).
Ninguno tiene RCON ni parada limpia: **Stop** termina el proceso (los juegos guardan con su
autosave). Haz un backup antes de parar si acabas de hacer cambios importantes.

El firewall de Windows del panel solo abre el puerto web. Los puertos de juego hay que abrirlos
(salvo Enshrouded, que lo hace el driver) y redirigirlos en el router.

## Enshrouded

- **Ejecutable:** `enshrouded_server.exe`, con `cwd` en la carpeta de instalación. Solo Windows.
- **Config:** `enshrouded_server.json`, que genera el servidor en el primer arranque. El panel
  edita nombre, jugadores (1-16), `queryPort`, IP de bind, preset de dificultad, chat y las
  contraseñas de los grupos *Admin*, *Friend* y *Guest*. Conserva el resto (`gameSettings`,
  `tags`, `bannedAccounts`, otros grupos).
  - Contraseña vacía = conservar la actual. Un grupo que no existe solo se crea si le pones contraseña.
  - Desde Content Update #2 ya no existen `password` ni `gamePort` globales: el acceso va por
    `userGroups` y el único puerto es `queryPort`.
  - `gameSettings` solo se aplica con el preset `Custom`; se edita a mano en el JSON.
  - El servidor reescribe el JSON al apagarse: **edita la config con el servidor parado**.
- **Firewall:** al arrancar, el driver crea la regla `GameHub Enshrouded UDP <puerto>` si no existe.
- **Logs:** `logs/enshrouded_server.log` (consola del panel por *tail*).
- **Backup:** `savegame/` + `enshrouded_server.json`. Restaurar copias antiguas: [backups.md](backups.md).

## Windrose

- **Ejecutable:** `R5/Binaries/Win64/WindroseServer-Win64-Shipping.exe -log`. El wrapper
  `WindroseServer.exe` lanza otro proceso y termina, lo que rompe el seguimiento de estado, así
  que solo se usa como último recurso.
- **Antes de arrancar:** escribe `steam_appid.txt`, copia las DLL de Steamworks desde SteamCMD y
  limpia los `LOCK` de RocksDB que deja un kill duro.
- **Config:** `R5/ServerDescription.json`. El selector de mundo lee
  `R5/Saved/SaveProfiles/Default/RocksDB/<version>/Worlds/`.
- **Logs:** `R5/Saved/Logs/R5.log`.
- **Backup:** `ServerDescription.json`, `Saved/SaveProfiles`, `Saved/Config/WindowsServer`.

### Windrose se cierra al arrancar con `rc=3221225781`

Ese código es `0xC0000135`: falta una DLL o un runtime. En orden:

1. **Visual C++ Redistributable x64.** `setup-server.ps1` lo instala; para hacerlo a mano:

   ```powershell
   $vc = "$env:TEMP\VC_redist.x64.exe"
   Invoke-WebRequest -Uri "https://aka.ms/vc14/VC_redist.x64.exe" -OutFile $vc -UseBasicParsing
   Start-Process -FilePath $vc -ArgumentList "/install /quiet /norestart" -Wait
   Restart-Service gamehub_service
   ```

2. **Server Core App Compatibility** (`OPENGL32.dll`) y **Media Foundation**
   (`ResampleDmo.dll`). `setup-server.ps1` los instala; puede pedir reiniciar Windows.
3. **DirectX End-User Runtime** (`dsound.dll`, `d3dx9_43.dll`, `xinput1_3.dll`).
   `setup-server.ps1` lo instala desde `setup\redist\` y copia `dsound.dll`, que no viene en
   Windows Server.
4. Si sigue fallando, identifica la DLL: ejecuta el servidor a mano desde su carpeta, o usa
   Process Monitor (filtro `Result is NAME NOT FOUND`, `Path ends with .dll`) o
   [Dependencies](https://github.com/lucasg/Dependencies) contra el ejecutable.

## Conan Exiles Enhanced

- **Ejecutable:** `ConanSandbox/Binaries/Win64/ConanSandboxServer-Win64-Shipping.exe -log -Port -QueryPort -MaxPlayers`.
- **Config:** `Engine.ini` (puertos, nombre, contraseña), `ServerSettings.ini` (admin, PvP,
  región…), `Game.ini` (multiplicadores).
- **Mods:** pestaña *Mods* del panel. Descarga desde Workshop (app 440900) y copia `.pak` +
  `.ucas`/`.utoc` a `ConanSandbox/Mods/` y los referencia en `modlist.txt` como `*<archivo>.pak`.
- **Backup:** `Saved/game.db`, `Saved/Config/WindowsServer`, `Saved/Mods`.

## Añadir otro juego

Ver [adding-drivers.md](adding-drivers.md).
