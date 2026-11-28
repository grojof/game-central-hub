---
type: how-to
title: "Instalar, actualizar y montar juegos con deploy.bat"
description: "Guía paso a paso de la herramienta de deploy: instalar o actualizar Game Central Hub en un Windows Server (también Server Core) en local o por red, asegurar el panel, instalar un juego y restaurar una partida."
tags: [deploy, windows-server, server-core, winrm, powershell, produccion]
audience: operador
related: [setup-production.md, backups.md, games.md, configuration.md]
---

# Instalar, actualizar y montar juegos con `deploy.bat`

`deploy.bat` lleva todo el proceso en un solo menú: instalar o actualizar el panel, ponerle
contraseña, instalar un juego con SteamCMD, restaurar una partida antigua y arrancarlo.
Funciona en Windows Server con o sin escritorio, incluido **Server Core**.

Al abrirla pregunta dónde trabajar:

| Modo | Dónde ejecutas `deploy.bat` | Cuándo usarlo |
|------|-----------------------------|---------------|
| **1. En ESTE equipo** | En el propio servidor (consola de Server Core) | Primera instalación estando delante del servidor |
| **2. Servidor remoto por red** | En cualquier PC con Windows 10/11 | Instalar o actualizar sin tocar el servidor (pide IP, usuario y contraseña) |

```mermaid
flowchart LR
    A["deploy.bat"] --> M{"¿Dónde?"}
    M -- "Este equipo" --> L["Local"]
    M -- "Por red" --> R["WinRM<br/>IP + usuario + password"]
    L --> C{"¿Ya instalado?"}
    R --> C
    C -- "No" --> I["Instalar panel<br/>+ prerequisitos"]
    C -- "Sí" --> B["Copia de seguridad"] --> U["Actualizar<br/>conserva todo"]
    I --> S["Asegurar panel<br/>contraseña + secret_key"]
    S --> G["Instalar juego<br/>SteamCMD + servidor"]
    G --> P["Restaurar partida<br/>(opcional)"]
    P --> J["Arrancar juego"]

    classDef action fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef safeguard fill:#dcfce7,stroke:#16a34a,color:#14532d
    class A,L,R,I,U,G,P,J action
    class M,C decision
    class B,S safeguard
```

La herramienta pide permisos de administrador sola y desbloquea los archivos extraídos de un
ZIP, así que no hace falta `Unblock-File` ni cambiar la política de ejecución.

## Opción A — Instalar estando en el servidor (Server Core)

1. Copia `GameCentralHub_<fecha>.zip` al servidor (USB o carpeta compartida) y extráelo. En
   Server Core, desde PowerShell (en `sconfig`, opción 15):

   ```powershell
   Expand-Archive D:\GameCentralHub_2026-11-28.zip -DestinationPath C:\
   cd C:\GameCentralHub
   .\deploy.bat
   ```

2. Elige **1. En ESTE equipo** y luego **1. Instalar / Actualizar**. Tarda unos 10-20 minutos
   (Python, Visual C++, DirectX, características de Server Core, dependencias).
3. Al terminar la instalación, la herramienta encadena preguntas (Enter = sí):
   - **Asegurar el panel**: nueva contraseña de `admin` y `secret_key` aleatoria.
   - **Permitir actualizar este servidor desde otro PC**: activa WinRM solo para tu red local
     (o también para una IP concreta). Así las próximas veces usas la opción B desde otro PC.
   - **Instalar un juego**: ver [Instalar un juego](#instalar-un-juego).
4. Si el instalador pide reiniciar Windows (características de Server Core), ejecuta
   `Restart-Computer`, vuelve a abrir `deploy.bat` y repite la opción 1.

## Opción B — Instalar o actualizar desde otro PC por red

1. **Una sola vez en el servidor**: activa la administración remota. Vale cualquiera de estas:
   - Opción A, paso 3, contestando *sí* a "Permitir actualizar este servidor desde otro PC".
   - `sconfig` → **4) Remote management** → **Enable**.
   - `Enable-PSRemoting -Force` en PowerShell.

   Apunta la IP del servidor (`ipconfig`).
2. En el PC con Windows 10/11, extrae el ZIP y haz **doble clic en `deploy.bat`**. Acepta la
   petición de administrador. Equivalente en consola:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup\deploy.ps1
   ```

3. Elige **2. Servidor remoto por red**, escribe la IP, el usuario (`Administrator`) y su
   contraseña. La primera vez pregunta si añadir la IP a *TrustedHosts*: responde **s**.
4. **1. Instalar / Actualizar**: si no hay nada instalado, instala (y encadena las mismas
   preguntas que la opción A); si ya lo hay, actualiza.

Desde fuera de la red del servidor necesitas el puerto 5985 redirigido en su router y limitado a
tu IP (al activar WinRM con la opción **R** puedes indicar esa IP), o una VPN. No abras 5985 a
todo Internet.

## Instalar un juego

Opción **3** del menú (o la pregunta al final de la primera instalación):

1. Instala SteamCMD si falta.
2. Elige el juego (Enshrouded por defecto), el nombre que tendrá en el panel y la carpeta
   (Enter = `C:\gamehub\gameservers\<nombre>`).
3. Descarga el servidor con SteamCMD; la salida aparece en pantalla. La primera vez son varios GB.
4. Pregunta si quieres **restaurar una copia de partida**: indica la carpeta o ZIP **en el equipo
   donde ejecutas deploy.bat** y, si hace falta, archivos extra para la raíz. Ejemplo Enshrouded:
   - Carpeta: `C:\Users\yo\Desktop\Enshrouded\MyWorld\savegame_backup`
   - Extra: `C:\Users\yo\Desktop\Enshrouded\MyWorld\enshrouded_server.json`
   - O directamente un ZIP ya preparado, como `MyWorld_restore_23012026.zip`.
5. Muestra los puertos que hay que redirigir en el router (p. ej. `UDP 17000 -> 192.168.1.50`).
   El firewall de Windows lo abre el driver al arrancar.
6. Pregunta si **arrancar el servidor de juego** (pide la contraseña del panel).

Una restauración aparta antes la partida actual (`savegame.pre-restore-<fecha>`), corrige la IP
de bind si venía de otro hosting y deja la copia en la pestaña *Backups* del panel. Detalles en
[backups.md](backups.md).

## Actualizar (todas las demás veces)

1. Copia la versión nueva del proyecto (ZIP nuevo, `git pull`…).
2. `deploy.bat` → modo local o por red → **1. Instalar / Actualizar**. Verás `ACTUALIZAR`.
3. Si hay juegos corriendo avisa: al reiniciar el panel se paran.
4. Si algo falla, ofrece volver en el acto a la copia recién hecha.

| Se conserva | Se reemplaza |
|-------------|--------------|
| `C:\gamehub\app\config.yaml` (puerto, `secret_key`, rutas) | Código Python, plantillas, estáticos |
| `C:\gamehub\data` (usuarios, servidores registrados, backups) | Dependencias de `requirements.txt` |
| `C:\gamehub\gameservers` (juegos, partidas, backups) | Servicio `gamehub_service` (misma configuración) |
| `C:\gamehub\steamcmd`, `C:\gamehub\app\.venv` | |

Antes de actualizar guarda `C:\gamehub\deploy\backups\app-<fecha>.zip` (código + `data`); se
conservan las 5 últimas.

## Menú completo

| Opción | Qué hace |
|--------|----------|
| 1. Instalar / Actualizar el panel | Detecta el estado y hace lo que corresponde |
| 2. Asegurar el panel | Contraseña nueva de `admin` + `secret_key` aleatoria, y reinicia el panel |
| 3. Instalar un juego | SteamCMD + servidor de juego + copia de partida opcional + arranque |
| 4. Restaurar una copia de partida | En un servidor de juego existente (debe estar parado) |
| 5. Arrancar un servidor de juego | Lo arranca a través del panel |
| 6. Estado | Versión, servicio, URLs, disco libre, servidores de juego |
| 7. Reiniciar panel | `Restart-Service gamehub_service` |
| 8. Ver logs del panel | Últimas líneas de `C:\gamehub\logs\*.log` |
| 9. Rollback | Restaura una copia `app-<fecha>.zip` anterior |
| R. Habilitar administración remota | Solo en modo local: WinRM para tu red (y opcionalmente una IP) |

Parámetros opcionales (saltan preguntas): `-Local`, `-ComputerName 192.168.1.50`,
`-UserName Administrator`, `-UseSSL`, `-InstallRoot D:\gamehub`.

Las operaciones de servidor las hace `C:\gamehub\app\manage.py`, que reutiliza el código del
panel. También se puede usar a mano en el servidor:

```powershell
cd C:\gamehub\app
.\.venv\Scripts\python.exe manage.py servers
```

## Opcional — WinRM por HTTPS

Evita *TrustedHosts* y cifra con TLS. En el servidor:

```powershell
$cert = New-SelfSignedCertificate -DnsName $env:COMPUTERNAME -CertStoreLocation Cert:\LocalMachine\My
New-Item -Path WSMan:\localhost\Listener -Transport HTTPS -Address * -CertificateThumbPrint $cert.Thumbprint -Force
New-NetFirewallRule -DisplayName "WinRM HTTPS" -Direction Inbound -Protocol TCP -LocalPort 5986 -RemoteAddress "TU_IP_PUBLICA" -Action Allow
```

En tu PC: `powershell -ExecutionPolicy Bypass -File .\setup\deploy.ps1 -UseSSL`.

## Problemas frecuentes

| Síntoma | Causa | Solución |
|---------|-------|----------|
| `The WinRM client cannot process the request ... TrustedHosts` | IP no confiable en tu PC | Responde **s** a "Anadir a TrustedHosts", o usa `-UseSSL` |
| `Access is denied` | Usuario o contraseña incorrectos. En Windows en español la cuenta integrada es **`Administrador`**; o la cuenta es admin pero no la integrada | La herramienta prueba `.\usuario` e `IP\usuario` (solo dos: cada fallo cuenta para el bloqueo de cuenta de Windows). En el servidor, el evento de seguridad **4625** da el motivo exacto (`0xC000006A` password, `0xC0000064` usuario, `0xC0000234` bloqueada). Para cuentas admin no integradas, `LocalAccountTokenFilterPolicy = 1` (lo hace la opción **R** en modo local). Si no se resuelve, instala en modo local (opción A) |
| `WinRM cannot complete the operation` / timeout | WinRM sin activar o firewall | Paso 1 de la opción B; comprueba con `Test-NetConnection IP -Port 5985` |
| `el panel no esta instalado` en las opciones 2-5 | Falta la opción 1, o es una versión anterior a `manage.py` | Ejecuta la opción 1 |
| `El servidor de juego esta arrancado` | No se restaura ni actualiza un juego en marcha | Páralo en el panel y repite |
| `setup-server.ps1 termino con codigo 1` | Fallo del instalador (ver salida) | En una actualización acepta el rollback que ofrece; si no, corrige y repite |

Instalación manual sin la herramienta: [setup-production.md](setup-production.md).
