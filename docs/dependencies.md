---
type: reference
title: "Dependencies and compatibility"
description: "How Python dependencies are declared, locked with hashes, audited and installed; current main versions and compatibility notes."
tags: [dependencies, versions, security]
audience: developer
related: [setup-dev-windows.md, setup-production.md]
---

# Dependencies and compatibility

The panel runs on **Python 3.14** on **Windows x64** only, and every dependency is installed from a
lock file with a hash for each package.

## Files

| File | What it is | Edited by hand? |
|------|------------|-----------------|
| `requirements.in` | Direct runtime dependencies, pinned with `==`, plus lower bounds for security-relevant transitive packages (`starlette`, `anyio`, `idna`) | Yes |
| `requirements.txt` | Generated lock: the whole runtime tree, pinned, with hashes. The installer uses it | **No** |
| `requirements-dev.in` | Development tools (pytest, pytest-cov, httpx2, pip-audit, uv); constrained to `requirements.txt` | Yes |
| `requirements-dev.txt` | Generated lock for development and CI | **No** |

## Changing a dependency

1. Edit `requirements.in` (or `requirements-dev.in`). Read the package's changelog for breaking
   changes first.
2. Regenerate both locks from the repository root, in this order:

   ```powershell
   .\.venv\Scripts\uv.exe pip compile requirements.in --python-platform x86_64-pc-windows-msvc --python-version 3.14 --generate-hashes -o requirements.txt
   .\.venv\Scripts\uv.exe pip compile requirements-dev.in --python-platform x86_64-pc-windows-msvc --python-version 3.14 --generate-hashes -o requirements-dev.txt
   ```

   The locks target Windows x64 and Python 3.14 whatever machine runs `uv`, so they contain no
   environment markers. Running the commands again without changes must produce identical files
   (CI checks this).
3. Check for known vulnerabilities:

   ```powershell
   .\.venv\Scripts\python.exe -m pip_audit -r requirements.txt -r requirements-dev.txt --require-hashes --disable-pip
   ```

4. Reinstall your environment and run the whole test suite
   ([setup-dev-windows.md](setup-dev-windows.md)).

## How the server installs them

`setup-server.ps1` runs, inside the application's virtual environment:

```powershell
python -m pip install --require-hashes --only-binary=:all: --disable-pip-version-check --no-input -r requirements.txt
```

- `--require-hashes`: every package must have a hash in the lock and the download must match it.
  pip turns hash checking on by itself only when *some* line has a hash; the flag also refuses a
  file without any.
- `--only-binary=:all:`: prebuilt wheels only, nothing is compiled on the server.
- `pip`, `setuptools` and `wheel` are not upgraded: the `pip` bundled with Python 3.14.10 is used.

If something does not match, the installer stops, names the package and leaves the previous
service running ([setup-production.md](setup-production.md)).

## Main versions

| Package | Version | Note |
|---------|---------|------|
| fastapi | 0.136.1 | Web framework |
| starlette | 1.10.0 | Under FastAPI; 1.10.0 fixes the static-file and Host-header advisories |
| uvicorn[standard] | 0.46.0 | ASGI server |
| python-multipart | 0.0.34 | Form and upload parsing; 0.0.34 fixes the parsing denial-of-service advisories |
| jinja2 | 3.1.6 | Templates |
| sqlalchemy | 2.1.8 | Database schema and queries (Core, synchronous engine, SQLite) |
| alembic | 1.20.1 | Database migrations, run by the panel at start; brings `mako` 1.4.3 |
| bcrypt | 5.0.0 | Password hashing (replaces passlib) |
| itsdangerous | 2.2.0 | Signed session cookie |
| psutil | 7.2.2 | Process monitoring |
| pyyaml | 6.0.3 | `config.yaml` |
| babel | 2.18.0 | Language negotiation, plural rules, date and number formatting of the UI |

Development only (`requirements-dev.txt`): `playwright` 1.65.2 drives the installed Microsoft Edge
for the browser tests; it downloads no browser and is never installed on the server.

New dependencies are pinned to the newest release that has been public for at least 14 days.

`winloop` is optional and not in the lock: `run.py` uses it automatically if it is installed.
