---
type: how-to
title: "Backups y restauración"
description: "Crear, descargar, subir, importar y restaurar backups de servidores de juego desde el panel, incluidas copias antiguas de otro servidor o hosting."
tags: [backups, restore, enshrouded, panel]
audience: operador
related: [deploy.md, games.md, adding-drivers.md]
---

# Backups y restauración

Todo se hace en el panel: **servidor de juego → pestaña Backups**. Cada backup es un ZIP en
`C:\gamehub\gameservers\backups` (clave `paths.backups` de [configuration.md](configuration.md)).

## Acciones

| Botón | Qué hace |
|-------|----------|
| **+ Crear backup** | ZIP con las rutas que define el driver del juego (partidas + config) |
| **⬆ Subir backup** | Sube un `.zip` desde tu navegador |
| **📁 Importar carpeta** | Convierte en backup una carpeta o ZIP que ya está en el servidor (`<backups>\import\` o una ruta absoluta) |
| **⬇ Descargar** | Descarga el ZIP |
| **↩ Restaurar** | Restaura el ZIP sobre la instalación (el servidor debe estar **parado**) |
| **✕ Eliminar** | Borra el ZIP |

## Qué ZIPs acepta la restauración

El restaurador solo escribe dentro de las rutas de backup del driver y descarta el resto
(ejecutables, logs, DLLs…). Acepta:

- La estructura del propio panel (rutas relativas a la carpeta de instalación).
- La misma estructura dentro de una carpeta raíz extra (`MiServidor/savegame/...`).
- Lo que el driver sepa recolocar. En Enshrouded: archivos de partida sueltos
  (`3ad85aea`, `3ad85aea-1`…) o una carpeta renombrada como `savegame_backup/`.

Si dos archivos del ZIP irían al mismo destino (por ejemplo una carpeta con varias copias
`savegame_<fecha>/`), la restauración se rechaza para no mezclar partidas. Si el ZIP no
contiene nada reconocible, da error: nunca informa de un falso éxito.

```mermaid
flowchart LR
    Z["ZIP"] --> P["Planificar destinos<br/>ruta directa → sin carpeta raíz → driver"]
    P --> Q{"¿Destinos<br/>duplicados o vacío?"}
    Q -- "Sí" --> X["Rechazar<br/>sin tocar nada"]
    Q -- "No" --> S["Apartar partida actual<br/>(solo si el ZIP trae partida)"]
    S --> W["Escribir archivos"]
    W --> F["Ajustes del driver<br/>p. ej. IP de bind → 0.0.0.0"]

    classDef action fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef decision fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef safeguard fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef stop fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    class Z,P,W action
    class Q decision
    class S,F safeguard
    class X stop
```

## Restaurar una copia antigua (otro PC u hosting)

Ejemplo con Enshrouded: tienes la carpeta de partida `savegame_backup` y su
`enshrouded_server.json` en tu PC.

**Con la herramienta de deploy (recomendado).** `deploy.bat` → **3. Instalar un juego** (si el
servidor aún no existe) o **4. Restaurar una copia de partida** (si ya existe y está parado):

- Carpeta o ZIP: `...\MyWorld\savegame_backup`
- Archivos extra: `...\MyWorld\enshrouded_server.json`

La herramienta empaqueta la copia, la sube, la restaura y la deja registrada en la pestaña
*Backups*. No hace falta arrancar el juego antes. Guía: [deploy.md](deploy.md#instalar-un-juego).

**Desde el panel.**

1. Crea el servidor de juego (añadir servidor → *Enshrouded* → *Install / Update*) y déjalo parado.
2. Comprime la carpeta de partida y el JSON en un ZIP y súbelo con **⬆ Subir backup**. Si ya
   está en el servidor, en `C:\gamehub\gameservers\backups\import\`, usa **📁 Importar carpeta**.
3. Pulsa **↩ Restaurar** en esa fila.
4. Lee el mensaje: archivos restaurados, dónde quedó apartada la partida anterior
   (`savegame.pre-restore-<fecha>`) y si se corrigió la IP de bind. Si algo falla a mitad, el
   error también dice dónde está la partida apartada.
5. Arranca el servidor.

No subas la carpeta que contiene **todas** tus copias (`savegame`, `savegame_03122025`, …):
elige una sola partida.

### Notas de Enshrouded

- La partida del servidor dedicado siempre se llama `3ad85aea*`. Una partida de un mundo
  **local** (no dedicado) tiene otro identificador y el servidor no la cargará sin renombrarla.
- Un `enshrouded_server.json` de un hosting suele fijar `"ip"` a la IP pública del hosting; el
  restaurador la cambia a `0.0.0.0`. El `queryPort` se conserva: si no es el `15637` por defecto,
  redirígelo en el router (el firewall de Windows lo abre el driver al arrancar).
- Los archivos `*.new` son escrituras a medio terminar y se ignoran.
- Un ZIP con solo `enshrouded_server.json` restaura la configuración sin tocar la partida.
- Más detalles del driver en [games.md](games.md).
