"""A stand-in for steamcmd.exe that replays recorded output (tests/fixtures/steamcmd).

Run as ``[sys.executable, fake_steamcmd.py, <steamcmd arguments>...]`` with the working directory
set to a folder that plays the SteamCMD folder, and the environment variable
``FAKE_STEAMCMD_SCENARIO`` pointing to a JSON file::

    {"runs": [ {run}, {run}, ... ]}

Every invocation consumes the next run (a counter is kept next to the scenario file), so a
scenario can model "the first session updates SteamCMD and exits 7, the second one installs".
A run may contain:

- ``fixture``: name of a recorded output file, printed in one burst at the end, as the real
  SteamCMD does when its stdout is a pipe.
- ``stdout``: literal text printed instead of a fixture. Only for output that deliberately does
  not exist in the recordings (e.g. an unknown failure reason, to test that it is not guessed).
- ``exit_code``: process exit code (default 0).
- ``content_log``: lines appended, one every ``step_seconds``, to ``logs/content_log.txt`` under
  the working directory (SteamCMD's own live log), each with a ``[YYYY-mm-dd HH:MM:SS]`` prefix.
- ``grow_folder``: number of 64 KiB steps written, one every ``step_seconds``, into
  ``<install dir>/steamapps/downloading/<app id>/data.bin``.
- ``step_seconds``: delay between steps (default 0.05).
- ``manifest``: name of a recorded manifest copied to ``<install dir>/steamapps/appmanifest_<id>.acf``.
- ``manifest_build``: the build written into that copied manifest instead of the recorded one (a
  new build on Steam, for game update tests).
- ``manifest_at_start``: the same, before the steps (SteamCMD writes the manifest when the update
  starts, with the total size in ``BytesToStage``).
- ``files``: list of paths, relative to the install dir, created empty (e.g. the server executable).
- ``hang``: never exit (after the steps); the test kills it.
- ``spawn_child``: start a child process that sleeps, to test that the whole tree is killed. Its
  pid is written to ``<working dir>/fake-child.pid``.

The arguments are recorded, one JSON list per line, in ``<scenario>.calls``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "steamcmd"


def _arg_after(args: list[str], flag: str) -> str | None:
    if flag in args:
        index = args.index(flag)
        if index + 1 < len(args):
            return args[index + 1]
    return None


def _next_run(scenario_path: Path) -> dict:
    counter = scenario_path.with_suffix(scenario_path.suffix + ".count")
    used = int(counter.read_text()) if counter.exists() else 0
    counter.write_text(str(used + 1))
    runs = json.loads(scenario_path.read_text(encoding="utf-8"))["runs"]
    if used >= len(runs):
        raise SystemExit(f"fake_steamcmd: scenario has {len(runs)} runs, invocation {used + 1} not defined")
    return runs[used]


def main(args: list[str]) -> int:
    scenario_path = Path(os.environ["FAKE_STEAMCMD_SCENARIO"])
    with open(scenario_path.with_suffix(scenario_path.suffix + ".calls"), "a", encoding="utf-8") as calls:
        calls.write(json.dumps(args) + "\n")
    run = _next_run(scenario_path)

    cwd = Path.cwd()
    install_dir = Path(_arg_after(args, "+force_install_dir") or cwd)
    app_id = _arg_after(args, "+app_update") or "0"
    step = float(run.get("step_seconds", 0.05))

    if run.get("spawn_child"):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
        (cwd / "fake-child.pid").write_text(str(child.pid))

    if run.get("manifest_at_start"):
        target = install_dir / "steamapps" / f"appmanifest_{app_id}.acf"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURES / run["manifest_at_start"], target)

    log_lines = list(run.get("content_log", []))
    grow_steps = int(run.get("grow_folder", 0))
    log_file = cwd / "logs" / "content_log.txt"
    data_file = install_dir / "steamapps" / "downloading" / app_id / "data.bin"
    for index in range(max(len(log_lines), grow_steps)):
        if index < len(log_lines):
            log_file.parent.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(log_file, "a", encoding="utf-8") as log:
                log.write(f"[{stamp}] {log_lines[index]}\n")
        if index < grow_steps:
            data_file.parent.mkdir(parents=True, exist_ok=True)
            with open(data_file, "ab") as data:
                data.write(b"\0" * 65536)
        time.sleep(step)

    if run.get("manifest"):
        target = install_dir / "steamapps" / f"appmanifest_{app_id}.acf"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURES / run["manifest"], target)
        if run.get("manifest_build"):
            text = target.read_text(encoding="utf-8")
            target.write_text(re.sub(r'("buildid"\s+)"\d+"', lambda m: f'{m.group(1)}"{run["manifest_build"]}"', text, count=1),
                              encoding="utf-8")
    for relative in run.get("files", []):
        path = install_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    if run.get("hang"):
        while True:
            time.sleep(1)

    if run.get("stdout"):
        sys.stdout.write(run["stdout"])
        sys.stdout.flush()
    if run.get("fixture"):
        sys.stdout.buffer.write((FIXTURES / run["fixture"]).read_bytes())
        sys.stdout.flush()
    return int(run.get("exit_code", 0))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
