"""manage.py install-game uses the same verified job runner and lock as the panel
(spec game-install-jobs "One active job per server", task 8.3). SteamCMD is the recorded-output fake."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

import database
from core import jobs

FAKE = Path(__file__).resolve().parents[1] / "fakes" / "fake_steamcmd.py"
APP_ID = 2278520
SUCCESS = f"Loading Steam API...OK\nSuccess! App '{APP_ID}' fully installed.\n"
WARMUP_OK = {"fixture": "second-run-quit.txt", "exit_code": 0}
INSTALLED = {"stdout": SUCCESS, "exit_code": 0, "manifest": "appmanifest_1007.acf", "files": ["enshrouded_server.exe"]}


@pytest.fixture
def cli(config_file, config_data, db, tmp_path, monkeypatch, capsys):
    import manage

    steam_dir = tmp_path / "steamcmd"
    steam_dir.mkdir()
    (steam_dir / "steamcmd.exe").write_bytes(b"MZ")
    config_data["paths"]["steamcmd"] = str(steam_dir / "steamcmd.exe")
    config_file.write_text(yaml.safe_dump(config_data, sort_keys=False), encoding="utf-8")
    scenario = tmp_path / "scenario.json"
    monkeypatch.setenv("FAKE_STEAMCMD_SCENARIO", str(scenario))
    monkeypatch.setattr(manage, "steamcmd_command", lambda path: [sys.executable, str(FAKE)])
    sid = database.create_instance_sync("Ensh", "enshrouded", str(tmp_path / "ensh"))

    class Cli:
        server_id = sid

        def runs(self, runs):
            scenario.write_text(json.dumps({"runs": runs}), encoding="utf-8")

        def calls(self):
            path = scenario.with_suffix(".json.calls")
            return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []

        def __call__(self, *args):
            monkeypatch.setattr(sys, "argv", ["manage.py", *args])
            code = manage.main()
            return code, capsys.readouterr().out

    return Cli()


def test_install_game_runs_a_verified_job(cli):
    cli.runs([WARMUP_OK, INSTALLED])
    code, out = cli("install-game", "--id", str(cli.server_id))
    assert code == 0, out
    assert "installed and verified" in out
    job = jobs.last_job(cli.server_id)
    assert job["status"] == "succeeded" and job["owner_kind"] == "cli"
    assert out.isascii()


def test_install_game_while_the_panel_installs_is_refused_without_steamcmd(cli):
    # Scenario: Install from manage.py while the panel installs
    cli.runs([WARMUP_OK, INSTALLED])
    jobs.create_job(cli.server_id, "install")   # the panel's job
    code, out = cli("install-game", "--id", str(cli.server_id))
    assert code != 0
    assert out.startswith("ERROR:") and "already in progress" in out
    assert cli.calls() == []


def test_repair_validates(cli):
    cli.runs([WARMUP_OK, INSTALLED, WARMUP_OK, INSTALLED])
    cli("install-game", "--id", str(cli.server_id))
    code, _ = cli("install-game", "--id", str(cli.server_id), "--repair")
    assert code == 0
    assert jobs.last_job(cli.server_id)["kind"] == "repair"
    assert "validate" in [c for c in cli.calls() if "+app_update" in c][-1]


def test_a_failed_install_exits_non_zero_with_the_reason(cli):
    no_subscription = {"stdout": f"ERROR! Failed to install app '{APP_ID}' (No subscription)\n", "exit_code": 8}
    cli.runs([WARMUP_OK, no_subscription])
    code, out = cli("install-game", "--id", str(cli.server_id))
    assert code == 1
    last = out.strip().splitlines()[-1]   # the job lines come first; the reason is the last line
    assert last.startswith("ERROR:") and "Steam account" in last
