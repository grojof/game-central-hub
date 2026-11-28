# Third-party notices

Game Central Hub is licensed under the [MIT License](LICENSE). It includes, installs or downloads
the third-party software listed below, each under its own terms.

## Included in this repository

| Component | Where | License |
|-----------|-------|---------|
| [htmx](https://htmx.org) 4.0.1 | `static/js/htmx.min.js` (pinned with its SHA-256 in `static/js/vendor.json`) | 0BSD (BSD Zero Clause) |
| [Tailwind CSS](https://tailwindcss.com) 4.x generated stylesheet | `static/css/tailwind.css` | MIT (notice kept in the file header) |
| [OpenSpec](https://github.com/Fission-AI/OpenSpec) agent skills, where present | `.agents/skills/openspec*`, `.claude/skills/openspec*` | MIT, © Fission-AI (declared in each `SKILL.md`) |

## Python packages installed from PyPI

These are not redistributed by this repository: the installer downloads them from PyPI, pinned
in `requirements.txt`.

| Package | License |
|---------|---------|
| fastapi, pydantic, pydantic-core, annotated-types, annotated-doc, typing-inspection, anyio, h11, sqlalchemy, alembic, mako, pyyaml, httptools, watchfiles | MIT |
| starlette, uvicorn, click, jinja2, markupsafe, itsdangerous, psutil, idna, python-dotenv, websockets, colorama, babel (includes Unicode CLDR locale data, Unicode License v3) | BSD-3-Clause / BSD |
| bcrypt, python-multipart | Apache-2.0 |
| typing-extensions | PSF-2.0 |

Development and CI only, never installed on the server: playwright (Apache-2.0) and greenlet
(MIT and PSF-2.0); the browser tests drive the Microsoft Edge already installed on the machine.

If a future distribution bundles these packages (for example an embedded Python with its wheels),
it must ship their license files and, for Apache-2.0 packages, their NOTICE files.

## Downloaded by the installer from their official sources

Never committed to this repository and never included in its releases.

| Software | Source | Terms |
|----------|--------|-------|
| Python for Windows | python.org | PSF License 2.0 |
| Microsoft Visual C++ Redistributable (x64) | Microsoft | Microsoft Software License Terms |
| DirectX End-User Runtime | Microsoft | Microsoft Software License Terms |
| [WinSW](https://github.com/winsw/winsw) (Windows service wrapper) | GitHub releases | MIT |
| SteamCMD | Valve | Steam Subscriber Agreement |
| Game dedicated servers | Downloaded by the operator through SteamCMD | Each publisher's terms |

## Trademarks

Game titles (Enshrouded, Windrose, Conan Exiles), Steam and SteamCMD are trademarks of their
respective owners. They are named only to describe compatibility; this project is not affiliated
with or endorsed by them.
