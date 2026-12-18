"""Games are launched detached from the panel's process tree (spec server-lifecycle "Games keep
running when the panel restarts", design D6)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import psutil
import pytest

from core import game_process
from core.processes import kill_tree
from tests.helpers import wait_until

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
MOCK = REPO_ROOT / "tools" / "mock_server.py"


@pytest.fixture
def cleanup_pids():
    pids: list[int] = []
    yield pids
    for pid in pids:
        kill_tree(pid, timeout=5)


def test_the_launcher_reports_the_game_identity_and_its_console_goes_to_a_file(tmp_path, cleanup_pids):
    console = tmp_path / "console.log"
    info = game_process.launch([sys.executable, str(MOCK), "--name", "Detached"], cwd=tmp_path, console_log=console)
    cleanup_pids.append(info.pid)
    proc = psutil.Process(info.pid)
    assert info.create_time == pytest.approx(proc.create_time(), abs=0.01)
    assert Path(info.exe).resolve() == Path(proc.exe()).resolve()
    wait_until(lambda: console.exists() and "Detached" in console.read_text(encoding="utf-8", errors="replace"),
               timeout=15, message="the game's console output in its file")


def test_the_game_is_not_a_child_of_the_panel(tmp_path, cleanup_pids):
    info = game_process.launch([sys.executable, str(MOCK)], cwd=tmp_path, console_log=tmp_path / "c.log")
    cleanup_pids.append(info.pid)
    descendants = {p.pid for p in psutil.Process().children(recursive=True)}
    assert info.pid not in descendants


def test_the_game_survives_when_the_panel_process_tree_is_killed(tmp_path, cleanup_pids):
    # Scenario: Panel process killed (WinSW stops a service by killing it and its descendants)
    panel_code = (
        "import json, sys, time; from pathlib import Path; from core import game_process\n"
        f"info = game_process.launch([sys.executable, {str(MOCK)!r}], cwd={str(tmp_path)!r}, "
        f"console_log=Path({str(tmp_path / 'c.log')!r}))\n"
        "print(json.dumps({'pid': info.pid}), flush=True)\n"
        "time.sleep(600)\n"
    )
    panel = subprocess.Popen([sys.executable, "-c", panel_code], cwd=REPO_ROOT, stdout=subprocess.PIPE, text=True)
    try:
        game_pid = json.loads(panel.stdout.readline())["pid"]
        cleanup_pids.append(game_pid)
        assert psutil.pid_exists(game_pid)
        kill_tree(panel.pid)
        panel.wait(timeout=30)
        assert psutil.pid_exists(game_pid) and psutil.Process(game_pid).is_running()
    finally:
        panel.stdout.close()
        if panel.poll() is None:
            panel.kill()
            panel.wait(timeout=30)


@pytest.mark.parametrize("mode", ["auto", "wmi"])
def test_both_launch_paths_detach_the_game_and_keep_its_exit_code(tmp_path, monkeypatch, cleanup_pids, mode):
    # "wmi" is the fallback used when the panel's job forbids breakaway (as on GitHub's runners).
    from core import process_watch

    monkeypatch.setenv(game_process.MODE_ENV, mode)
    info = game_process.launch([sys.executable, "-c", "import sys, time; time.sleep(0.3); sys.exit(-1)"],
                               cwd=tmp_path, console_log=tmp_path / "c.log")
    cleanup_pids.append(info.pid)
    if mode == "wmi":
        assert info.via == "wmi"
    assert info.pid not in {p.pid for p in psutil.Process().children(recursive=True)}
    assert info.handle, "the launcher hands the panel a handle from the game's creation"
    handle = process_watch.ProcessHandle(info.handle, info.pid)
    try:
        assert handle.wait(timeout=30) and handle.exit_code() == 4294967295
    finally:
        handle.close()


def test_an_executable_that_does_not_exist_reports_why(tmp_path):
    # Scenario: Executable cannot be launched
    with pytest.raises(game_process.LaunchError) as excinfo:
        game_process.launch([str(tmp_path / "missing_server.exe")], cwd=tmp_path, console_log=tmp_path / "c.log")
    assert "missing_server.exe" in str(excinfo.value)


# -- Environment for the game (change bellwright-driver D2, spec server-lifecycle) --------------

DUMP_ENV = "import json, os, sys; open(sys.argv[1], 'w', encoding='utf-8').write(json.dumps(dict(os.environ)))"


def _launched_env(tmp_path, cleanup_pids, with_via=False, **launch_kwargs):
    out = tmp_path / "env.json"
    info = game_process.launch([sys.executable, "-c", DUMP_ENV, str(out)], cwd=tmp_path,
                               console_log=tmp_path / "logs" / "c.log", **launch_kwargs)
    cleanup_pids.append(info.pid)
    wait_until(lambda: out.exists() and out.stat().st_size > 0, timeout=30)
    wait_until(lambda: _complete_json(out), timeout=10)
    env = json.loads(out.read_text(encoding="utf-8"))
    return (env, info.via) if with_via else env


def _complete_json(path: Path) -> bool:
    try:
        json.loads(path.read_text(encoding="utf-8"))
        return True
    except ValueError:
        return False


@pytest.mark.parametrize("mode", ["auto", "wmi"])
def test_variables_a_driver_gives_reach_the_game_on_both_paths(tmp_path, monkeypatch, cleanup_pids, mode):
    # Scenarios "Variables reach the game", "Launched through Windows (WMI)"
    monkeypatch.setenv(game_process.MODE_ENV, mode)
    env = _launched_env(tmp_path, cleanup_pids, env={"GAME_SECRET": "abc123"})
    upper = {k.upper(): v for k, v in env.items()}
    assert upper["GAME_SECRET"] == "abc123"
    assert upper.get("SYSTEMROOT"), "the game keeps the usual Windows environment"
    assert not list((tmp_path / "logs").glob("launch-*.json")), "the WMI request file is deleted"


def test_without_variables_the_game_gets_the_launcher_environment(tmp_path, monkeypatch, cleanup_pids):
    # Scenario "Games without variables": the launcher's environment, unchanged. On the direct path
    # the launcher is the panel's child, so that is the panel's environment; on the WMI path (the
    # only one GitHub's runners allow) it is the one Windows' process service gives the launcher.
    monkeypatch.setenv(game_process.MODE_ENV, "auto")
    monkeypatch.setenv("GAMEHUB_PROBE_VALUE", "from-the-panel")
    env, via = _launched_env(tmp_path, cleanup_pids, with_via=True)
    upper = {k.upper(): v for k, v in env.items()}
    assert "GAME_SECRET" not in upper and upper.get("SYSTEMROOT")
    if via == "direct":
        assert upper.get("GAMEHUB_PROBE_VALUE") == "from-the-panel"


def test_without_variables_the_launch_request_carries_no_environment(tmp_path):
    # The launcher then passes env=None to Popen: the game inherits exactly what the launcher has.
    spec = game_process._spec(["game.exe"], tmp_path, tmp_path / "c.log", outside_job=True)
    assert "env" not in spec
    assert "env" not in game_process._spec(["game.exe"], tmp_path, tmp_path / "c.log", outside_job=True, env={})


@pytest.mark.parametrize("env", [{"BAD=NAME": "x"}, {"": "x"}, {"NAME": 5}, {"NAME": "a\x00b"}])
def test_invalid_variables_are_a_launch_error(tmp_path, env):
    with pytest.raises(game_process.LaunchError):
        game_process.launch([sys.executable, "-c", "pass"], cwd=tmp_path, console_log=tmp_path / "c.log", env=env)


def test_the_launcher_deletes_its_request_file_as_soon_as_it_has_read_it(tmp_path, cleanup_pids):
    # The WMI path hands the launcher a file that may hold secrets (change bellwright-driver D2).
    from core import launcher

    out = tmp_path / "env.json"
    spec = game_process._spec([sys.executable, "-c", DUMP_ENV, str(out)], tmp_path, tmp_path / "c.log",
                              outside_job=True, env={"GAME_SECRET": "abc123"})
    spec_path, result_path = tmp_path / "launch-x.json", tmp_path / "launch-x.result.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    assert launcher.main(["--spec", str(spec_path), "--result", str(result_path)]) == 0
    cleanup_pids.append(json.loads(result_path.read_text(encoding="utf-8"))["pid"])
    assert not spec_path.exists()
