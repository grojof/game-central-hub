"""
Game Central Hub - administration CLI, run ON the server with the app's venv:

    C:\\gamehub\\app\\.venv\\Scripts\\python.exe C:\\gamehub\\app\\manage.py <command> [...]

Used by setup/deploy.ps1 (locally or over WinRM) so that everything the web
panel does for a first setup can also be done from the deploy tool. It reuses
the panel's own modules (database, drivers, backup_manager, steamcmd_manager),
so behaviour is identical to the UI.

Commands
  secure          New admin password (env GAMEHUB_NEW_PASSWORD_B64, UTF-8 base64)
                  + fresh secret_key in config.yaml. Restart the service afterwards.
  steamcmd        Install SteamCMD into paths.steamcmd if missing; print its path.
  drivers         List drivers:  name|display name|steam app id
  servers         List servers:  id|name|driver|install path
  create-server   --driver D --name N [--path P]  -> prints the id (reuses same name)
  install-game    --id N   Install/update the game with SteamCMD (streams output).
  restore         --id N --zip Z   Register Z as a backup of N and restore it.
  ports           --id N   Ports players need (to forward on the router).

Output is ASCII on purpose: it travels through PowerShell remoting pipes.
Exit code 0 = success, 1 = error (message on stdout prefixed with "ERROR:").
"""

import argparse
import asyncio
import base64
import logging
import os
import secrets
import shutil
import subprocess
import sys
import threading
import unicodedata
from datetime import datetime
from functools import partial
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import database  # noqa: E402
from auth_utils import hash_password  # noqa: E402
from core import config as panel_config  # noqa: E402
from core.backup_manager import apply_restore, plan_restore, safe_name  # noqa: E402
from core.driver_loader import get_driver, list_drivers, load_drivers  # noqa: E402
from core.steamcmd_manager import detect_steamcmd, install_steamcmd  # noqa: E402


class CliError(Exception):
    pass


def out(msg: str) -> None:
    # ASCII only (accents stripped, not replaced by "?"): the text crosses
    # PowerShell remoting pipes whose code page we don't control.
    ascii_text = unicodedata.normalize("NFKD", msg).encode("ascii", "ignore").decode("ascii")
    print(ascii_text, flush=True)


def load_config() -> dict:
    """The same configuration file the panel uses (GAMEHUB_CONFIG or <app folder>/config.yaml)."""
    return panel_config.load_config(panel_config.resolve_config_path())


def save_config(cfg: dict) -> None:
    """Atomic write to the same file; ConfigError carries an operator-facing message."""
    panel_config.save_config(cfg, panel_config.resolve_config_path())


async def open_db(cfg: dict) -> None:
    await database.init_db(str(Path(cfg["paths"]["data"]) / "hub.db"))


async def get_instance(instance_id: int) -> dict:
    inst = await database.get_instance(instance_id)
    if not inst:
        raise CliError(f"No existe el servidor con id {instance_id}.")
    return inst


def game_running(install_path: str) -> bool:
    """True if any process runs an executable inside install_path. The web panel
    owns game processes, so this is how the CLI refuses to touch a live server."""
    try:
        import psutil
    except ImportError:
        return False
    root = str(Path(install_path).resolve()).lower()
    for proc in psutil.process_iter(["exe"]):
        exe = (proc.info.get("exe") or "").lower()
        if exe and exe.startswith(root):
            return True
    return False


# ── commands ─────────────────────────────────────────────────────────────────

async def cmd_secure(args, cfg) -> None:
    raw = os.environ.get("GAMEHUB_NEW_PASSWORD_B64", "")
    if not raw:
        raise CliError("Falta GAMEHUB_NEW_PASSWORD_B64.")
    password = base64.b64decode(raw).decode("utf-8")
    if len(password) < 8:
        raise CliError("La contrasena debe tener al menos 8 caracteres.")

    await open_db(cfg)
    username = cfg["app"].get("default_admin_username", "admin")
    user = await database.get_user_by_username(username)
    if user:
        await database.update_user_password(user["id"], hash_password(password))
    else:
        await database.create_user(username, hash_password(password))
    out(f"Contrasena de '{username}' actualizada.")

    cfg["app"]["secret_key"] = secrets.token_hex(32)
    save_config(cfg)
    out("secret_key nueva guardada en config.yaml (reinicia el servicio).")


async def cmd_steamcmd(args, cfg) -> None:
    status = detect_steamcmd(cfg, include_version=False)
    if status["detected"]:
        out(f"SteamCMD ya instalado: {status['path']}")
        return
    target = cfg.get("paths", {}).get("steamcmd") or r"C:\gamehub\steamcmd"
    out(f"Instalando SteamCMD en {target} ...")
    result = install_steamcmd(cfg, target)
    for line in result.get("logs", [])[-5:]:
        out(f"  {line}")
    if not result["ok"]:
        raise CliError(f"{result['message']} {result.get('error', '')}".strip())
    save_config(cfg)  # install_steamcmd stores paths.steamcmd in cfg
    out(f"SteamCMD instalado: {result['path']}")


async def cmd_drivers(args, cfg) -> None:
    load_drivers()
    for d in sorted(list_drivers(), key=lambda d: d.driver_name):
        out(f"{d.driver_name}|{d.display_name}|{d.steam_app_id or ''}")


async def cmd_servers(args, cfg) -> None:
    await open_db(cfg)
    for inst in await database.list_instances():
        out(f"{inst['id']}|{inst['name']}|{inst['driver_name']}|{inst['install_path']}")


async def cmd_create_server(args, cfg) -> None:
    load_drivers()
    driver = get_driver(args.driver)
    if not driver:
        raise CliError(f"Driver desconocido: {args.driver}")
    await open_db(cfg)
    for inst in await database.list_instances():
        if inst["name"].lower() == args.name.lower():
            if inst["driver_name"] != args.driver:
                raise CliError(f"Ya existe '{inst['name']}' con otro driver ({inst['driver_name']}).")
            out(f"Ya existe: id {inst['id']} en {inst['install_path']}")
            out(f"ID={inst['id']}")
            return
    path = args.path or str(Path(cfg["paths"]["servers_base"]) / safe_name(args.name))
    Path(path).mkdir(parents=True, exist_ok=True)
    new_id = await database.create_instance(args.name, args.driver, path)
    out(f"Servidor creado: id {new_id} en {path}")
    out(f"ID={new_id}")


async def cmd_install_game(args, cfg) -> None:
    load_drivers()
    await open_db(cfg)
    inst = await get_instance(args.id)
    driver = get_driver(inst["driver_name"])
    if not driver:
        raise CliError(f"Driver no encontrado: {inst['driver_name']}")
    if game_running(inst["install_path"]):
        raise CliError("El servidor de juego esta arrancado. Paralo desde el panel antes de actualizar.")
    status = detect_steamcmd(cfg, include_version=False)
    if not status["detected"]:
        raise CliError("SteamCMD no encontrado. Ejecuta primero: manage.py steamcmd")
    cmd = driver.get_install_command(status["path"], inst["install_path"])
    if not cmd:
        raise CliError("Este driver no tiene instalacion automatica.")

    Path(inst["install_path"]).mkdir(parents=True, exist_ok=True)
    driver.pre_update(inst["install_path"])
    out(f"SteamCMD: instalando/actualizando {driver.display_name} en {inst['install_path']}")
    out("(la primera vez puede tardar bastante: se descargan varios GB)")

    proc = subprocess.Popen(
        cmd, cwd=str(Path(status["path"]).parent),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )

    def _pump() -> None:
        # Same prompt handling as the panel: answer "quit" if SteamCMD drops
        # to its interactive prompt.
        for raw in proc.stdout:
            line = raw.strip()
            if not line:
                continue
            out("  " + line)
            if "type 'quit' to exit" in line.lower() or line.startswith("Steam>"):
                try:
                    proc.stdin.write("quit\n")
                    proc.stdin.flush()
                except Exception:
                    pass

    reader = threading.Thread(target=_pump, daemon=True)
    reader.start()
    rc = proc.wait(timeout=60 * 60 * 2)
    reader.join(timeout=5)
    if rc != 0:
        raise CliError(f"SteamCMD termino con codigo {rc}.")
    out("Juego instalado/actualizado correctamente.")


async def cmd_restore(args, cfg) -> None:
    load_drivers()
    await open_db(cfg)
    inst = await get_instance(args.id)
    driver = get_driver(inst["driver_name"])
    src = Path(args.zip)
    if not src.is_file():
        raise CliError(f"No existe el ZIP: {src}")
    if game_running(inst["install_path"]):
        raise CliError("El servidor de juego esta arrancado. Paralo desde el panel antes de restaurar.")

    # 1. Keep it as a regular backup (visible and re-restorable from the panel).
    backup_dir = Path(cfg["paths"]["backups"])
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_name(inst['name'])}_import_{safe_name(src.stem)}_{stamp}.zip"
    dest = backup_dir / filename
    shutil.copy2(src, dest)
    await database.create_backup_record(inst["id"], filename, str(dest), dest.stat().st_size)
    out(f"Backup registrado en el panel: {filename}")

    # 2. Same restore logic as the panel's Restaurar button.
    install_path = inst["install_path"]
    allowed = driver.get_backup_paths(install_path) if driver else None
    fallback = partial(driver.restore_fallback_path, install_path) if driver else None
    plan = plan_restore(dest, Path(install_path), allowed, fallback)
    if not plan:
        raise CliError("El ZIP no contiene ningun archivo reconocible para este juego.")
    notes = []
    if driver and (note := driver.pre_restore(install_path, [d for _, d in plan])):
        notes.append(note)
    try:
        count = apply_restore(dest, plan)
    except Exception as e:
        raise CliError(f"Fallo restaurando: {e}. " + " ".join(notes))
    if driver and (note := driver.post_restore(install_path)):
        notes.append(note)
    out(f"Restaurados {count} archivos.")
    for n in notes:
        out("  " + n)


async def cmd_ports(args, cfg) -> None:
    load_drivers()
    await open_db(cfg)
    inst = await get_instance(args.id)
    driver = get_driver(inst["driver_name"])
    for p in (driver.get_ports(inst["install_path"]) if driver else []):
        out(p)


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(description="Game Central Hub admin CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("secure")
    sub.add_parser("steamcmd")
    sub.add_parser("drivers")
    sub.add_parser("servers")
    p = sub.add_parser("create-server")
    p.add_argument("--driver", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--path")
    p = sub.add_parser("install-game")
    p.add_argument("--id", type=int, required=True)
    p = sub.add_parser("restore")
    p.add_argument("--id", type=int, required=True)
    p.add_argument("--zip", required=True)
    p = sub.add_parser("ports")
    p.add_argument("--id", type=int, required=True)
    args = parser.parse_args()

    handlers = {
        "secure": cmd_secure, "steamcmd": cmd_steamcmd, "drivers": cmd_drivers,
        "servers": cmd_servers, "create-server": cmd_create_server,
        "install-game": cmd_install_game, "restore": cmd_restore, "ports": cmd_ports,
    }
    try:
        asyncio.run(handlers[args.command](args, load_config()))
        return 0
    except (panel_config.ConfigError, database.DatabaseError) as e:
        out(f"ERROR: {e}")
        return 2
    except CliError as e:
        out(f"ERROR: {e}")
        return 1
    except Exception as e:  # unexpected: still a clean one-line error for the tool
        out(f"ERROR: {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
