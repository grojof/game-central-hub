"""The fake SteamCMD (tests/fakes/fake_steamcmd.py) behaves like the recordings say SteamCMD does."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from tests.helpers import wait_until

pytestmark = pytest.mark.integration

FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_steamcmd.py"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "steamcmd"


@pytest.fixture
def steam(tmp_path):
    folder = tmp_path / "steamcmd"
    folder.mkdir()
    scenario = tmp_path / "scenario.json"

    def run(runs, *args, wait=True):
        scenario.write_text(json.dumps({"runs": runs}), encoding="utf-8")
        proc = subprocess.Popen([sys.executable, str(FAKE), *args], cwd=folder, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, env={**os.environ, "FAKE_STEAMCMD_SCENARIO": str(scenario)})
        if not wait:
            return proc
        out, _ = proc.communicate(timeout=30)
        return proc.returncode, out.decode("utf-8")

    run.folder = folder
    run.scenario = scenario
    return run


def _install_args(install_dir, app_id):
    return ["+force_install_dir", str(install_dir), "+login", "anonymous", "+app_update", str(app_id), "+quit"]


def test_replays_a_fixture_with_its_exit_code(steam):
    rc, out = steam([{"fixture": "install-70-no-subscription.txt", "exit_code": 8}])
    assert rc == 8
    assert out == (FIXTURES / "install-70-no-subscription.txt").read_text(encoding="utf-8")


def test_consecutive_invocations_consume_consecutive_runs(steam):
    steam.scenario.write_text(json.dumps({"runs": [
        {"fixture": "first-run-self-update.txt", "exit_code": 7},
        {"fixture": "second-run-quit.txt", "exit_code": 0},
    ]}), encoding="utf-8")
    env = {**os.environ, "FAKE_STEAMCMD_SCENARIO": str(steam.scenario)}
    first = subprocess.run([sys.executable, str(FAKE), "+quit"], cwd=steam.folder, capture_output=True, env=env, timeout=30)
    second = subprocess.run([sys.executable, str(FAKE), "+quit"], cwd=steam.folder, capture_output=True, env=env, timeout=30)
    assert (first.returncode, second.returncode) == (7, 0)
    calls = [json.loads(line) for line in steam.scenario.with_suffix(".json.calls").read_text().splitlines()]
    assert calls == [["+quit"], ["+quit"]]


def test_writes_live_log_and_grows_the_folder_before_printing(steam, tmp_path):
    install = tmp_path / "game"
    proc = steam([{"fixture": "install-1007-validate.txt", "content_log": ["AppID 1007 state changed : Update Required,"],
                   "grow_folder": 20, "step_seconds": 0.05, "manifest": "appmanifest_1007.acf",
                   "files": ["server.exe"]}], *_install_args(install, 1007), wait=False)
    data = install / "steamapps" / "downloading" / "1007" / "data.bin"
    wait_until(lambda: data.exists() and data.stat().st_size > 0, timeout=10, message="the folder to grow")
    log = steam.folder / "logs" / "content_log.txt"
    assert "AppID 1007 state changed" in log.read_text(encoding="utf-8")
    out, _ = proc.communicate(timeout=30)
    assert b"Success! App '1007' fully installed." in out
    assert data.stat().st_size == 20 * 65536
    assert (install / "steamapps" / "appmanifest_1007.acf").read_bytes() == (FIXTURES / "appmanifest_1007.acf").read_bytes()
    assert (install / "server.exe").exists()


def test_can_hang_with_a_child_process(steam):
    proc = steam([{"hang": True, "spawn_child": True}], "+quit", wait=False)
    pid_file = steam.folder / "fake-child.pid"
    try:
        wait_until(lambda: pid_file.exists() and pid_file.read_text(), timeout=10, message="the child pid")
        child = int(pid_file.read_text())
        assert psutil.pid_exists(child)
        time.sleep(0.3)
        assert proc.poll() is None, "a hanging run must not exit"
    finally:
        for p in psutil.Process(proc.pid).children(recursive=True) + [psutil.Process(proc.pid)]:
            p.kill()
        proc.wait(timeout=10)
        proc.stdout.close()


def test_an_undefined_invocation_fails_loudly(steam):
    steam.scenario.write_text(json.dumps({"runs": []}), encoding="utf-8")
    env = {**os.environ, "FAKE_STEAMCMD_SCENARIO": str(steam.scenario)}
    result = subprocess.run([sys.executable, str(FAKE), "+quit"], cwd=steam.folder, capture_output=True, env=env, timeout=30)
    assert result.returncode != 0 and b"not defined" in result.stderr


def test_can_write_the_manifest_when_the_update_starts(steam, tmp_path):
    install = tmp_path / "game"
    proc = steam([{"manifest_at_start": "appmanifest_1963720.during-1.acf", "grow_folder": 40, "step_seconds": 0.05,
                   "manifest": "appmanifest_1963720.acf", "fixture": "download-1963720.txt"}],
                 *_install_args(install, 1963720), wait=False)
    manifest = install / "steamapps" / "appmanifest_1963720.acf"
    wait_until(lambda: manifest.exists(), timeout=10, message="the manifest written at the start")
    assert '"StateFlags"\t\t"1026"' in manifest.read_text(encoding="utf-8")
    proc.communicate(timeout=30)
    assert '"StateFlags"\t\t"4"' in manifest.read_text(encoding="utf-8")