---
type: reference
title: "Dependencias y compatibilidad"
description: "Versiones fijadas en requirements.txt, dependencias transitivas fijadas por seguridad y cómo comprobar vulnerabilidades."
tags: [dependencias, versiones, seguridad]
audience: desarrollador
related: [setup-dev-windows.md]
---

# Dependencias y compatibilidad

Todas las versiones están fijadas con `==` en `requirements.txt`. La instalación de producción
(`setup-server.ps1`) y las actualizaciones (`deploy.bat` → opción 1) instalan exactamente esas.

## Directas

| Paquete | Versión | Uso |
|---------|---------|-----|
| fastapi | 0.136.1 | Rutas, dependencias, lifespan |
| uvicorn[standard] | 0.46.0 | Servidor ASGI (extras incluidos) |
| jinja2 | 3.1.6 | Plantillas |
| aiosqlite | 0.22.1 | Base de datos async (SQLite) |
| bcrypt | 5.0.0 | Hash de contraseñas (sustituye a passlib, abandonado) |
| itsdangerous | 2.2.0 | Firma de la cookie de sesión |
| psutil | 7.2.2 | Procesos y métricas |
| python-multipart | 0.0.34 | Formularios y subida de archivos |
| pyyaml | 6.0.3 | `config.yaml` |

## Transitivas fijadas por seguridad

`fastapi` solo exige `starlette>=0.46.0`, sin límite superior: sin fijarla, cada instalación
nueva obtenía una versión distinta y no probada. Se fijan las que tenían avisos de seguridad:

| Paquete | Versión | Motivo |
|---------|---------|--------|
| starlette | 1.10.0 | 1.0.0 tenía, entre otros, robo de credenciales NTLM vía `StaticFiles` en Windows (GHSA-wqp7-x3pw-xc5r) y manipulación de `request.url.path` con la cabecera Host (GHSA-86qp-5c8j-p5mr) |
| anyio | 4.16.0 | Avisos en 4.13.0 (GHSA-82r6-8w77-94w6, GHSA-5p39-cfhj-2xmp) |
| idna | 3.20 | Aviso en 3.13 (GHSA-65pc-fj4g-8rjx) |

Con estas versiones, [OSV](https://osv.dev) no registra vulnerabilidades conocidas para ningún
paquete de `requirements.txt` (consulta del 2026-11-28). Este bloque se sustituirá por un
`requirements.lock` con hashes de todo el árbol.

## Comprobar vulnerabilidades

```powershell
.\.venv\Scripts\python.exe -m pip install pip-audit
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt
```

## Notas

- `winloop` es opcional. `run.py` lo usa automáticamente si está instalado, pero no forma parte
  de `requirements.txt` para que la instalación de producción no dependa de compilar paquetes
  nativos cuando no hay wheel disponible.
- `apscheduler` se ha eliminado: estaba instalado pero ningún módulo lo usaba. Las tareas
  programadas se diseñarán aparte.
- Antes de exponer el panel, cambia la contraseña de admin y `secret_key` (`deploy.bat` →
  **2. Asegurar el panel**).
