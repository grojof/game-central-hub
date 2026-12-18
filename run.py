"""Launcher used by the Windows service and for development (`python run.py [--reload]`).

Host and port default to the `app` section of the configuration resolved by core.config
(GAMEHUB_CONFIG or <app folder>/config.yaml); command-line arguments override them.
"""

import argparse
import sys
from pathlib import Path

import uvicorn

import database
from core.config import ConfigError, load_config, resolve_config_path

GRACEFUL_SHUTDOWN_S = 5   # seconds open live streams may delay a stop (see main())


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    app_config = load_config(resolve_config_path()).get("app", {})
    parser = argparse.ArgumentParser(description="Game Central Hub launcher")
    parser.add_argument("--host", default=app_config.get("host", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(app_config.get("port", 8080)))
    parser.add_argument("--reload", action="store_true", help="Enable development auto-reload")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        # Upgrade (or refuse) the database before serving, so the service stops with a clear
        # message and exit code 2 instead of uvicorn's generic startup failure.
        data_dir = load_config(resolve_config_path())["paths"]["data"]
        database.migrate(Path(data_dir) / "hub.db")
    except (ConfigError, database.DatabaseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    loop = "asyncio"
    try:
        import winloop  # noqa: F401
        loop = "winloop:new_event_loop"
    except ImportError:
        pass

    # Open live pages must not hold a stopping service: after 5 s uvicorn cancels the streams
    # (WinSW kills the service after 15 s; panel-live design D5).
    # proxy_headers=False: the app trusts forwarded headers itself, from 127.0.0.1 only, so the
    # machine's FORWARDED_ALLOW_IPS cannot widen it (change secure-remote-access D1).
    uvicorn.run("main:app", host=args.host, port=args.port, reload=args.reload, loop=loop,
                timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S, proxy_headers=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
