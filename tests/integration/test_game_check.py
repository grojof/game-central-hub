"""One game update check with the fake SteamCMD replaying the real recorded output (change
game-updates-and-disk D1, task 1.3)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from core import game_updates

pytestmark = pytest.mark.integration
FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_steamcmd.py"


@pytest.fixture
def steam(tmp_path, monkeypatch):
    scenario = tmp_path / "scenario.json"
    monkeypatch.setenv("FAKE_STEAMCMD_SCENARIO", str(scenario))
    folder = tmp_path / "steamcmd"
    folder.mkdir()

    class Steam:
        command = [sys.executable, str(FAKE)]
        dir = folder
        log = tmp_path / "data" / "jobs" / "game-check-1.log"

        def runs(self, *runs):
            scenario.write_text(json.dumps({"runs": list(runs)}), encoding="utf-8")

        def calls(self):
            path = scenario.with_suffix(".json.calls")
            return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    return Steam()


def test_the_check_runs_app_info_and_returns_the_build(steam):
    steam.runs({"fixture": "app-info-2278520.txt", "exit_code": 0})
    assert game_updates.fetch_build(steam.command, steam.dir, 2278520, steam.log) == 26430253
    assert steam.calls() == [["+@ShutdownOnFailedCommand", "1", "+@NoPromptForPassword", "1", "+login", "anonymous",
                              "+app_info_update", "1", "+app_info_print", "2278520", "+quit"]]


def test_its_lines_go_to_the_check_log_overwritten_each_time(steam):
    steam.runs({"fixture": "app-info-2278520.txt"}, {"fixture": "app-info-2278520.txt"})
    game_updates.fetch_build(steam.command, steam.dir, 2278520, steam.log)
    first = steam.log.read_text(encoding="utf-8")
    assert "Enshrouded Dedicated Server" in first and "+app_info_print 2278520" in first
    game_updates.fetch_build(steam.command, steam.dir, 2278520, steam.log)
    assert steam.log.read_text(encoding="utf-8").count("+app_info_print 2278520") == 1


def test_a_failing_steamcmd_is_a_failed_check(steam):
    steam.runs({"stdout": "Connecting anonymously to Steam Public...FAILED (No Connection)\n", "exit_code": 5})
    with pytest.raises(game_updates.CheckFailed) as excinfo:
        game_updates.fetch_build(steam.command, steam.dir, 2278520, steam.log)
    assert "No Connection" in str(excinfo.value) and "5" in str(excinfo.value)


def test_an_app_that_does_not_exist_is_a_failed_check(steam):
    steam.runs({"fixture": "app-info-unknown.txt", "exit_code": 0})
    with pytest.raises(game_updates.CheckFailed):
        game_updates.fetch_build(steam.command, steam.dir, 999999990, steam.log)


def test_a_hung_steamcmd_is_ended(steam):
    steam.runs({"hang": True})
    with pytest.raises(game_updates.CheckFailed) as excinfo:
        game_updates.fetch_build(steam.command, steam.dir, 2278520, steam.log, stall_seconds=1, sample_interval=0.1)
    assert "stopped" in str(excinfo.value)
