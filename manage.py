"""
Game Central Hub - administration CLI, run ON the server with the panel's own Python:

    C:\\gamehub\\python\\python.exe C:\\gamehub\\app\\manage.py <command> [...]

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
  install-game    --id N [--repair]   Install/update the game with SteamCMD (streams output);
                  --repair validates every file.
  restore         --id N --zip Z   Register Z as a backup of N and restore it.
  ports           --id N   Ports players need (to forward on the router).
  prerequisites   What games need from Windows, one line each (the installer prints it).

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
import sys
import unicodedata
from datetime import datetime
from functools import partial
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import database  # noqa: E402
from auth_utils import check_new_password, hash_password  # noqa: E402
from core import config as panel_config  # noqa: E402
from core.backup_manager import apply_restore, plan_restore, safe_name  # noqa: E402
from core.driver_loader import get_driver, list_drivers, load_drivers  # noqa: E402
from core.steamcmd_manager import detect_steamcmd, install_steamcmd  # noqa: E402
from core import i18n, jobs, logsetup, messages, server_service, steamcmd_job  # noqa: E402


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


def configure_logging() -> None:
    """Warnings and errors only, with the panel's timestamped format."""
    logsetup.configure(logging.WARNING)


def steamcmd_command(steamcmd_path: Path) -> list[str]:
    "The command that runs SteamCMD (tests replace it with the recorded-output fake)."
    return [str(steamcmd_path)]


async def get_instance(instance_id: int) -> dict:
    inst = await database.get_instance(instance_id)
    if not inst:
        raise CliError(f"There is no server with id {instance_id}.")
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
        raise CliError("GAMEHUB_NEW_PASSWORD_B64 is missing: the deploy tool passes the new password in it.")
    password = base64.b64decode(raw).decode("utf-8")
    # The panel's rules (length, not the default). Not "same as current": deploy.bat may set the
    # same password again on an update.
    problem = check_new_password(password, password, current_hash=None,
                                 default_password=cfg["app"].get("default_admin_password", "admin"))
    if problem:
        raise CliError(messages.render(problem))

    await open_db(cfg)
    username = cfg["app"].get("default_admin_username", "admin")
    user = await database.get_user_by_username(username)
    if user:
        await database.change_user_password(user["id"], hash_password(password))   # ends old sessions
    else:
        await database.create_user(username, hash_password(password))
    out(f"Password of '{username}' updated.")

    cfg["app"]["secret_key"] = secrets.token_hex(32)
    save_config(cfg)
    out("New secret_key saved in config.yaml (restart the service).")


async def cmd_steamcmd(args, cfg) -> None:
    status = detect_steamcmd(cfg, include_version=False)
    if status["detected"]:
        out(f"SteamCMD is already installed: {status['path']}")
        return
    target = cfg.get("paths", {}).get("steamcmd") or r"C:\gamehub\steamcmd"
    out(f"Installing SteamCMD in {target} ...")
    result = install_steamcmd(cfg, target)
    for line in result.get("logs", [])[-5:]:
        out(f"  {messages.render(line)}")
    if not result["ok"]:
        raise CliError(f"{messages.render(result['message'])} {result.get('error', '')}".strip())
    save_config(cfg)  # install_steamcmd stores paths.steamcmd in cfg
    out(f"SteamCMD installed: {result['path']}")


async def cmd_drivers(args, cfg) -> None:
    load_drivers()
    for d in sorted(list_drivers(), key=lambda d: d.driver_name):
        out(f"{d.driver_name}|{d.display_name}|{d.steam_app_id or ''}")


async def cmd_prerequisites(args, cfg) -> None:
    """The game prerequisites report the installer prints at the end, in English (design D6).
    Always exits 0: a missing prerequisite is reported, it does not fail an installation."""
    from core import prerequisites

    for result in prerequisites.check_all():
        shown = prerequisites.describe(result, "en")
        if shown.state == prerequisites.PRESENT:
            out(f"[ok] {shown.name}")
            continue
        parts = [f"[{shown.state}] {shown.name}:"]
        if shown.detail:
            parts.append(shown.detail)
        if shown.games:
            parts.append(i18n.t("en", "system.prereq.needed_by", games=shown.games) + ".")
        parts += [shown.impact, shown.advice]
        out(" ".join(parts))


async def cmd_servers(args, cfg) -> None:
    await open_db(cfg)
    for inst in await database.list_instances():
        out(f"{inst['id']}|{inst['name']}|{inst['driver_name']}|{inst['install_path']}")


async def cmd_create_server(args, cfg) -> None:
    load_drivers()
    driver = get_driver(args.driver)
    if not driver:
        raise CliError(f"Unknown driver: {args.driver}")
    await open_db(cfg)
    for inst in await database.list_instances():
        if inst["name"].lower() == args.name.lower():
            if inst["driver_name"] != args.driver:
                raise CliError(f"'{inst['name']}' already exists with another driver ({inst['driver_name']}).")
            out(f"Already exists: id {inst['id']} in {inst['install_path']}")
            out(f"ID={inst['id']}")
            return
    path = args.path or str(Path(cfg["paths"]["servers_base"]) / safe_name(args.name))
    Path(path).mkdir(parents=True, exist_ok=True)
    new_id = await database.create_instance(args.name, args.driver, path)
    out(f"Server created: id {new_id} in {path}")
    out(f"ID={new_id}")


async def cmd_install_game(args, cfg) -> None:
    load_drivers()
    await open_db(cfg)
    inst = await get_instance(args.id)
    driver = get_driver(inst["driver_name"])
    if not driver:
        raise CliError(f"Driver not found: {inst['driver_name']}")
    if game_running(inst["install_path"]):
        raise CliError("The game server is running. Stop it from the panel before updating it.")
    status = detect_steamcmd(cfg, include_version=False)
    if not status["detected"]:
        raise CliError("SteamCMD was not found. Install it first: manage.py steamcmd")
    steamcmd = Path(status["path"])

    # The same rules and verified runner as the panel; the job is the lock between both.
    kind = "repair" if args.repair else None
    try:
        job, request = await asyncio.to_thread(
            server_service.prepare_install, inst, driver, kind, steamcmd_command(steamcmd), steamcmd.parent,
            cfg["paths"]["data"], "cli")
    except server_service.Refused as exc:
        raise CliError(messages.render(exc.message)) from None
    out(f"Job {job['id']} ({job['kind']}): {driver.display_name} in {inst['install_path']}")
    out(f"Job log: {Path(cfg['paths']['data']) / 'jobs' / (str(job['id']) + '.log')}")
    out("(the first time can take a while: several GB are downloaded)")

    task = asyncio.create_task(asyncio.to_thread(steamcmd_job.run_install_job, job["id"], request))
    shown = None
    while not task.done():
        await asyncio.sleep(2)
        current = await asyncio.to_thread(jobs.get_job, job["id"])
        progress = (current or {}).get("phase"), (current or {}).get("progress")
        if progress != shown and progress[0]:
            shown = progress
            pct = f" {progress[1]:.0f}%" if progress[1] is not None else ""
            out(f"  {progress[0]}{pct}")
    final = task.result()
    text = messages.render(final["result"])
    if final["status"] != "succeeded":
        raise CliError(text)
    out(text)


async def cmd_restore(args, cfg) -> None:
    load_drivers()
    await open_db(cfg)
    inst = await get_instance(args.id)
    driver = get_driver(inst["driver_name"])
    src = Path(args.zip)
    if not src.is_file():
        raise CliError(f"The ZIP does not exist: {src}")
    if game_running(inst["install_path"]):
        raise CliError("The game server is running. Stop it from the panel before restoring.")

    # 1. Keep it as a regular backup (visible and re-restorable from the panel).
    backup_dir = Path(cfg["paths"]["backups"])
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_name(inst['name'])}_import_{safe_name(src.stem)}_{stamp}.zip"
    dest = backup_dir / filename
    shutil.copy2(src, dest)
    await database.create_backup_record(inst["id"], filename, str(dest), dest.stat().st_size)
    out(f"Backup registered in the panel: {filename}")

    # 2. Same restore logic as the panel's Restaurar button.
    install_path = inst["install_path"]
    allowed = driver.get_backup_paths(install_path) if driver else None
    fallback = partial(driver.restore_fallback_path, install_path) if driver else None
    plan = plan_restore(dest, Path(install_path), allowed, fallback)
    if not plan:
        raise CliError("The ZIP holds no file this game recognises.")
    notes = []
    if driver and (note := driver.pre_restore(install_path, [d for _, d in plan])):
        notes.append(note)
    try:
        count = apply_restore(dest, plan)
    except Exception as e:
        raise CliError(f"The restore failed: {e}. " + " ".join(messages.render(n) for n in notes))
    if driver and (note := driver.post_restore(install_path)):
        notes.append(note)
    out(f"Restored {count} files.")
    for n in notes:
        out("  " + messages.render(n))


async def cmd_ports(args, cfg) -> None:
    load_drivers()
    await open_db(cfg)
    inst = await get_instance(args.id)
    driver = get_driver(inst["driver_name"])
    for p in (driver.get_ports(inst["install_path"]) if driver else []):
        out(p)


def main() -> int:
    configure_logging()
    parser = argparse.ArgumentParser(description="Game Central Hub admin CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("secure")
    sub.add_parser("steamcmd")
    sub.add_parser("drivers")
    sub.add_parser("servers")
    sub.add_parser("prerequisites")
    p = sub.add_parser("create-server")
    p.add_argument("--driver", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--path")
    p = sub.add_parser("install-game")
    p.add_argument("--id", type=int, required=True)
    p.add_argument("--repair", action="store_true", help="validate every file (slower)")
    p = sub.add_parser("restore")
    p.add_argument("--id", type=int, required=True)
    p.add_argument("--zip", required=True)
    p = sub.add_parser("ports")
    p.add_argument("--id", type=int, required=True)
    args = parser.parse_args()

    handlers = {
        "secure": cmd_secure, "steamcmd": cmd_steamcmd, "drivers": cmd_drivers,
        "servers": cmd_servers, "prerequisites": cmd_prerequisites, "create-server": cmd_create_server,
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
