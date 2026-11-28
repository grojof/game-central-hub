---
type: reference
title: "Dependencias y compatibilidad"
description: "Versiones fijadas en requirements.txt y notas de compatibilidad (bcrypt sin passlib, winloop opcional)."
tags: [dependencias, versiones]
audience: desarrollador
related: [setup-dev-windows.md]
---

# Dependencias y compatibilidad

Versiones actuales estables y compatibles. No se detectan incompatibilidades conocidas.

## Versiones principales (saltos grandes)

| Paquete | Version | Linea mayor | Nota |
|---------|---------|-------------|------|
| fastapi | 0.136.1 | 0.x | Base web estable |
| uvicorn[standard] | 0.46.0 | 0.x | Extras incluidos |
| bcrypt | 5.0.0 | 5.x | Reemplaza passlib |
| apscheduler | 3.11.2 | 3.x | Instalado, sin uso por ahora |
| aiosqlite | 0.22.1 | 0.x | DB async |
| psutil | 7.2.2 | 7.x | Monitoreo de procesos |

Otros paquetes estables: jinja2, itsdangerous, python-multipart, pyyaml.



`winloop` es opcional. `run.py` lo usa automaticamente si esta instalado, pero no forma parte de `requirements.txt` para que la instalacion de produccion no dependa de compilar paquetes nativos cuando no hay wheel disponible.

## Notas de configuracion

- Antes de exponer el panel, cambia `secret_key` y `default_admin_password` en `config.yaml`.
- APScheduler esta instalado pero no se usa. Decide si se elimina o se implementan tareas programadas.
