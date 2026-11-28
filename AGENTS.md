# Agent Skills — Game Central Hub

Skills disponibles para asistir el desarrollo de este proyecto. Viven en `.claude/skills/`, donde Claude Code las descubre automáticamente.

| Skill | Descripción | Archivo |
|-------|-------------|---------|
| `hub-core` | Modificar infraestructura base: rutas FastAPI, process manager, auth, WebSockets, asyncio, uvicorn, DB | [SKILL.md](.claude/skills/hub-core/SKILL.md) |
| `game-hub-driver` | Crear o modificar un driver de servidor de juego | [SKILL.md](.claude/skills/game-hub-driver/SKILL.md) |

## Context7 — Library IDs del proyecto

Consulta siempre la documentación actualizada antes de implementar cambios.
Usa `mcp__context7__resolve-library-id` si necesitas una librería no listada aquí.

| Librería | Context7 ID | Uso en el proyecto |
|----------|-------------|-------------------|
| FastAPI | `/websites/fastapi_tiangolo` | Rutas, middleware, dependencias, lifespan |
| Uvicorn | `/websites/uvicorn_dev` | Event loop, deployment, configuración Windows |
| Starlette | `/encode/starlette` | WebSockets, Request/Response, middleware base |
| aiosqlite | `/omnilib/aiosqlite` | Base de datos async (SQLite) |
| HTMX | `/bigskysoftware/htmx` | UI reactiva sin framework JS |

## Regla de uso

Requiere el servidor MCP `context7` activo (está en `.mcp.json`; actívalo si aparece en `disabledMcpjsonServers` de `.claude/settings.local.json`). Si no está disponible, básate en el código existente y dilo explícitamente.


Antes de escribir o modificar código que toque alguna de estas librerías:
1. Llama `mcp__context7__query-docs` con el ID y una query específica
2. Implementa basándote en la respuesta, no en training data
3. Si la respuesta es insuficiente, reintenta con `researchMode: true`
