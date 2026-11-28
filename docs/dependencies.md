---
type: reference
title: "Dependencies and compatibility"
description: "Versions pinned in requirements.txt and compatibility notes (bcrypt without passlib, optional winloop)."
tags: [dependencies, versions]
audience: developer
related: [setup-dev-windows.md]
---

# Dependencies and compatibility

Current versions are stable and compatible. No known incompatibilities have been detected.

## Main versions (major jumps)

| Package | Version | Major line | Note |
|---------|---------|-------------|------|
| fastapi | 0.136.1 | 0.x | Stable web base |
| uvicorn[standard] | 0.46.0 | 0.x | Extras included |
| bcrypt | 5.0.0 | 5.x | Replaces passlib |
| apscheduler | 3.11.2 | 3.x | Installed, not used for now |
| aiosqlite | 0.22.1 | 0.x | Async DB |
| psutil | 7.2.2 | 7.x | Process monitoring |

Other stable packages: jinja2, itsdangerous, python-multipart, pyyaml.



`winloop` is optional. `run.py` uses it automatically if it is installed, but it is not part of `requirements.txt` so that the production installation doesn't depend on compiling native packages when no wheel is available.

## Configuration notes

- Before exposing the panel, change `secret_key` and `default_admin_password` in `config.yaml`.
- APScheduler is installed but not used. Decide whether to remove it or implement scheduled tasks.
