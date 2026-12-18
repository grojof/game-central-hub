# Game Central Hub

A lightweight web panel to run Steam dedicated game servers on **Windows Server**, including
Server Core (no desktop). From the browser you install and update games with SteamCMD, start and
stop them, follow their console, edit their settings and create or restore backups.

Built for anyone with a Windows server (their own or a friend's) who wants to host games for a
group without opening a remote desktop every time.

> **Status: pre-release, under active redesign.** There are no releases yet; the work happens in
> small pull requests driven by [OpenSpec](https://github.com/Fission-AI/OpenSpec) changes. The
> panel is in English and Spanish; the docs quote its English labels.

```mermaid
flowchart LR
    PC["deploy.bat<br/>on the server or from your PC"] -- "install · update<br/>games · saves" --> SVC
    B["Browser"] -- "HTTP :9090<br/>+ live updates (SSE)" --> SVC
    subgraph SRV["Windows Server · C:\gamehub"]
        SVC["gamehub_service<br/>FastAPI + HTMX"] --> DRV["Drivers<br/>one file per game"]
        SVC --> DB[("data\hub.db<br/>SQLite")]
        DRV --> STEAM["SteamCMD"]
        DRV --> GAMES["gameservers\<br/>Enshrouded · Windrose · Conan · Dragonwilds · Bellwright"]
        GAMES --> BK[("gameservers\backups<br/>ZIP")]
    end
    P["Players"] -- "game UDP ports" --> GAMES

    classDef action fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef data fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef ext fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class SVC,DRV,STEAM,GAMES action
    class DB,BK data
    class PC,B,P ext
```

## Quick start

Installing and updating are the same steps: the deploy tool detects an existing installation and
updates it, keeping `config.yaml`, users, game servers and saves, and saves a copy of the previous
version (menu **9** rolls back). The panel runs with its own Python 3.14, so the server needs none.
Every third-party file the installer uses is pinned in `prerequisites.json` and checked by hash. The server downloads
it from its official source, or the deploy tool brings it from your PC when the server has no
internet ([deploy.md](docs/deploy.md#prerequisites)).

**On the server itself** (Server Core too). Log on as Administrator, type `powershell` and run:

```powershell
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
Invoke-WebRequest https://github.com/grojof/game-central-hub/archive/refs/heads/main.zip -OutFile $env:TEMP\game-central-hub.zip -UseBasicParsing
Remove-Item C:\gamehub-src -Recurse -Force -ErrorAction SilentlyContinue   # only the previous download
Expand-Archive $env:TEMP\game-central-hub.zip C:\gamehub-src
C:\gamehub-src\game-central-hub-main\deploy.bat
```

Choose **1** (this machine), then **1** (install / update the panel). On a first installation
answer yes to the questions that follow: secure the panel and install a game (also options **2**
and **3** later).

**From your Windows PC, over the network** (the server needs remote management enabled once:
menu **R** on the server, see [docs/deploy.md](docs/deploy.md)):

```powershell
git clone https://github.com/grojof/game-central-hub.git
cd game-central-hub
.\deploy.bat
```

Choose **2** (remote server), enter its IP, user and password, then **1**. To update later, run
`git pull` in that folder and `.\deploy.bat` again (without Git, download and extract the ZIP as
above). The same menu secures the panel, installs a game with SteamCMD, restores an old save and
starts it. Step-by-step guide: [docs/deploy.md](docs/deploy.md).

**Install directly on the server console** (as Administrator):

```powershell
powershell -ExecutionPolicy Bypass -File .\setup\setup-server.ps1
```

The panel then runs as the `gamehub_service` Windows service at `http://SERVER_IP:9090`. The first
login is `admin / admin`, and the panel then asks for a new password (`deploy.bat` can set it and a
new `secret_key` during the install). The interface is in English or Spanish, following the
browser, with a selector in the sidebar. The panel is meant for a local network or VPN, not the
open internet.

**Local development** (Windows 11):

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements-dev.txt
.\.venv\Scripts\python.exe run.py --reload
```

Tests (Python and PowerShell) are described in [docs/setup-dev-windows.md](docs/setup-dev-windows.md).

## Supported games

| Driver | Game | Dedicated server App ID |
|--------|------|-------------------------|
| `enshrouded` | Enshrouded | 2278520 |
| `windrose` | Windrose | 4129620 |
| `conan_exiles_enhanced` | Conan Exiles Enhanced | 443030 |
| `dragonwilds` | RuneScape: Dragonwilds | 4019830 |
| `bellwright` | Bellwright | 4664430 |
| `generic` | Any executable | — |

Game names identify compatibility only; this project is not affiliated with their publishers or
with Valve. Ports, config files and known issues: [docs/games.md](docs/games.md). Adding a game
means adding one file under `drivers/`: [docs/adding-drivers.md](docs/adding-drivers.md).

## Documentation

**Get it running**

| Page | For |
|------|-----|
| [docs/deploy.md](docs/deploy.md) | Install, update and set up games with `deploy.bat` (local or over the network) |
| [docs/setup-production.md](docs/setup-production.md) | Manual install on the server, installer options, service and paths |
| [docs/configuration.md](docs/configuration.md) | `config.yaml` reference and security |
| [docs/remote-access.md](docs/remote-access.md) | Reach the panel from outside your network: VPN, tunnel or HTTPS with Caddy |

**Operate**

| Page | For |
|------|-----|
| [docs/backups.md](docs/backups.md) | Create, import and restore backups (including old copies from another host) |
| [docs/games.md](docs/games.md) | Per-game details and troubleshooting |

**Develop**

| Page | For |
|------|-----|
| [docs/setup-dev-windows.md](docs/setup-dev-windows.md) | Development environment on Windows 11 |
| [docs/architecture.md](docs/architecture.md) | How it works inside |
| [docs/releasing.md](docs/releasing.md) | Publishing a version that every panel can update to |
| [docs/adding-drivers.md](docs/adding-drivers.md) | Writing a driver for a new game |
| [docs/translating.md](docs/translating.md) | Fixing a translation or adding a UI language |
| [docs/dependencies.md](docs/dependencies.md) | Pinned versions and compatibility notes |

AI assistants: [AGENTS.md](AGENTS.md) and the skills under `.claude/skills/`.

## Security

Please report vulnerabilities privately; see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE). Third-party components and the terms of the software the installer downloads are
listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Stack

Python · FastAPI · Jinja2 · HTMX · SQLite (SQLAlchemy Core + Alembic) · Babel · Tailwind CSS · WinSW
