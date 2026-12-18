"""Starting game processes detached from the panel (design D6).

The panel runs ``core.launcher`` with its own interpreter; the launcher starts the game and exits,
so the game is not a descendant of the panel. Only the identity (pid, creation time, executable)
and a handle valid in this process come back; the game's console goes to a file the panel follows.

If the panel runs inside a Windows job that forbids breakaway (a CI runner, or a host that wraps
services in a job), the launcher cannot take the game out of that job. The panel then asks WMI
(``Win32_Process.Create``) to start the launcher: WMI creates it as a child of its own service,
outside the panel's job, and the launcher starts the game from there.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
LAUNCH_TIMEOUT_S = 30
MODE_ENV = "GAMEHUB_LAUNCH_MODE"   # "auto" (default) or "wmi" (tests force the fallback path)


class LaunchError(Exception):
    """The game could not be started; the message says why."""


@dataclass(frozen=True)
class LaunchInfo:
    pid: int
    create_time: float | None   # None if the game had already exited when the launcher looked
    exe: str
    handle: int | None = None   # a handle valid in this process, from the game's creation
    via: str = "direct"         # "direct" or "wmi"


def _spec(command, cwd, console_log, outside_job: bool, env: dict[str, str] | None = None) -> dict:
    spec = {"command": [str(c) for c in command], "cwd": str(cwd), "console_log": str(console_log),
            "parent_pid": os.getpid(), "outside_job": outside_job}
    if env:
        spec["env"] = dict(env)
    return spec


def check_env(env: dict | None) -> dict[str, str]:
    """The environment variables a driver gives its game (change bellwright-driver D2): string names
    without "=" or NUL and string values without NUL. Raises LaunchError otherwise. The values are
    secrets (passwords): never log them, only the names."""
    if not env:
        return {}
    if not isinstance(env, dict):
        raise LaunchError("the game's environment variables are not a name-to-value mapping")
    for name, value in env.items():
        if not isinstance(name, str) or not name or "=" in name or "\x00" in name:
            raise LaunchError(f"invalid environment variable name {name!r}")
        if not isinstance(value, str) or "\x00" in value:
            raise LaunchError(f"the environment variable {name} has an invalid value")
    return dict(env)


def _info(result: dict, via: str) -> LaunchInfo:
    created = result.get("create_time")
    return LaunchInfo(int(result["pid"]), None if created is None else float(created), str(result["exe"]),
                      result.get("handle"), via)


def _direct(spec: dict) -> dict:
    try:
        done = subprocess.run([sys.executable, "-m", "core.launcher"], cwd=APP_DIR, input=json.dumps(spec),
                              capture_output=True, text=True, timeout=LAUNCH_TIMEOUT_S,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LaunchError(f"the launcher could not run ({exc})") from exc
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise LaunchError(f"the launcher failed: {(done.stderr or done.stdout).strip()[-500:]}") from None


def _ps_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _via_wmi(spec: dict, work_dir: Path) -> dict:
    token = uuid.uuid4().hex
    spec_path = work_dir / f"launch-{token}.json"
    result_path = work_dir / f"launch-{token}.result.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    command_line = subprocess.list2cmdline([sys.executable, "-m", "core.launcher", "--spec", str(spec_path),
                                            "--result", str(result_path)])
    script = ("$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
              f"@{{CommandLine={_ps_quote(command_line)}; CurrentDirectory={_ps_quote(str(APP_DIR))}}}; "
              "exit [int]$r.ReturnValue")
    try:
        created = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                 capture_output=True, text=True, timeout=LAUNCH_TIMEOUT_S,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if created.returncode != 0:
            raise LaunchError(f"Windows (WMI) could not start the launcher (code {created.returncode}): "
                              f"{(created.stderr or created.stdout).strip()[-300:]}")
        deadline = time.monotonic() + LAUNCH_TIMEOUT_S
        while not result_path.exists():
            if time.monotonic() > deadline:
                raise LaunchError("the launcher started through WMI did not report back in time")
            time.sleep(0.05)
        return json.loads(result_path.read_text(encoding="utf-8"))
    except subprocess.TimeoutExpired as exc:
        raise LaunchError(f"Windows (WMI) did not answer in time ({exc})") from exc
    finally:
        for path in (spec_path, result_path):
            try:
                path.unlink()
            except OSError:
                pass


def launch(command: list[str], cwd: str | Path, console_log: str | Path,
           env: dict[str, str] | None = None) -> LaunchInfo:
    """Start the game detached from the panel. ``env`` holds variables added to the panel's own
    environment for this game only (they may be secrets: they go in the launch request, never in
    the command line)."""
    env = check_env(env)
    console_log = Path(console_log)
    console_log.parent.mkdir(parents=True, exist_ok=True)
    if os.environ.get(MODE_ENV, "auto") != "wmi":
        result = _direct(_spec(command, cwd, console_log, outside_job=False, env=env))
        if result.get("code") != "breakaway_denied":
            if "error" in result:
                raise LaunchError(result["error"])
            return _info(result, "direct")
    result = _via_wmi(_spec(command, cwd, console_log, outside_job=True, env=env), console_log.parent)
    if "error" in result:
        raise LaunchError(result["error"])
    return _info(result, "wmi")
