---
type: how-to
title: "Development environment on WSL / Linux / macOS"
description: "Develop and test the panel without Windows Server using the mock server."
tags: [development, wsl, linux]
audience: developer
related: [setup-dev-windows.md]
---

# Development environment (WSL / Linux / macOS)

Guide to developing and testing the panel without needing Windows Server.

For development on Windows 11, see [docs/setup-dev-windows.md](setup-dev-windows.md).
For production on Windows Server, see [docs/setup-production.md](setup-production.md).

## Requirements

- Windows 10/11 with WSL2, or any Linux, or macOS
- Python 3.14 (the only supported version)

## Installation on WSL (Ubuntu)

```bash
# 1. Install Python if it isn't installed
sudo apt update && sudo apt install python3 python3-pip python3-venv -y

# 2. Clone / open the project folder
cd /path/to/project

# 3. Run the setup script
bash setup/setup-dev.sh

# 4. Activate the environment
source .venv/bin/activate

# 5. Use local paths: config.yaml points paths.* to C:\gamehub, which doesn't exist on Linux.
#    Edit config.yaml and set, for example:  data: ./data   servers_base: ./gameservers
#    backups: ./gameservers/backups

# 6. Start with automatic reload (host/port from config.yaml)
python run.py --reload
```

Open `http://localhost:9090` from Windows.

## Test without real games

Windows-only servers (Windrose, etc.) don't start on WSL.  
Use the mock server to test process management and logs:

1. Add a server in the panel with the `generic` driver
2. Config:
   - **Executable**: `/path/to/project/.venv/bin/python`
   - **Arguments**: `/path/to/project/tools/mock_server.py --name TestServer`
   (absolute paths: the process starts in the server's folder; arguments don't support quotes)
3. Click Start — you will see logs in real time in the console

The mock simulates player connections, autosaves and random events.

## Development with automatic reload

uvicorn's `--reload` flag detects changes in Python files and reloads the server automatically. Changes in HTML templates show up when you refresh the browser (without reloading the server).

## Data layout in development

The database is `<paths.data>/hub.db` (with step 5, `./data/hub.db`). To start clean:
```bash
rm data/hub.db
```
It is recreated automatically on startup.

## Limitations on WSL vs Windows Server

| Feature | WSL/Linux | Windows Server |
|---------|-----------|---------------|
| Web panel | ✅ | ✅ |
| Mock server | ✅ | ✅ |
| Enshrouded / Windrose / Conan (Windows-only) | ❌ | ✅ |
| SteamCMD install | ❌ (downloads the Windows version) | ✅ |
| Windows service | ❌ | ✅ |
