import argparse
from pathlib import Path

import yaml
import uvicorn

BASE_DIR = Path(__file__).resolve().parent


def load_app_config() -> dict:
    config_path = BASE_DIR / "config.yaml"
    with config_path.open("r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    return config.get("app", {})


if __name__ == "__main__":
    app_config = load_app_config()
    parser = argparse.ArgumentParser(description="Game Central Hub launcher")
    parser.add_argument("--host", default=app_config.get("host", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(app_config.get("port", 8080)))
    parser.add_argument("--reload", action="store_true", help="Enable development auto-reload")
    args = parser.parse_args()

    loop = "asyncio"
    try:
        import winloop  # noqa: F401
        loop = "winloop:new_event_loop"
    except ImportError:
        pass

    uvicorn.run("main:app", host=args.host, port=args.port, reload=args.reload, loop=loop)
