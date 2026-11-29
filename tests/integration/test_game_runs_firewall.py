"""Starting a game opens its ports in the firewall first, and never fails because of it (spec
game-firewall; design D3, D4). Real game processes, fake firewall (`firewall_calls`)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import database
from core import game_runs, messages, runtime
from core.runtime import State
from drivers.base import Connection, Port

pytestmark = pytest.mark.integration
SLEEP = [sys.executable, "-c", "import time; time.sleep(60)"]


class PortsDriver:
    driver_name = "fake"
    steam_app_id = None
    server_executable = None

    def __init__(self, connection: Connection):
        self.connection = connection

    def get_start_command(self, install_path, config):
        return SLEEP

    def get_log_path(self, install_path):
        return None

    def pre_start(self, install_path):
        pass

    def get_connection(self, install_path, config):
        return self.connection


CONAN_LIKE = Connection(ports=(Port("UDP", 7777, "game"), Port("UDP", 27015, "query")), known=True)


@pytest.fixture
def server(db, tmp_path):
    install = tmp_path / "game"
    install.mkdir()
    sid = database.create_instance_sync("Game", "fake", str(install))
    runtime.get_runtime(sid, initial=State.STOPPED)
    yield sid, install, tmp_path / "data"
    game_runs.stop(sid)
    game_runs.reset()


def _start(server, connection=CONAN_LIKE, enabled=True):
    sid, install, data = server
    return game_runs.start(sid, PortsDriver(connection), str(install), {}, data, firewall_enabled=enabled)


def _adds(calls):
    return [args for args in calls.commands if args[3] == "add"]


def test_the_ports_are_opened_for_the_game_before_it_is_launched(server, firewall_calls):
    # Scenario "Game with two UDP ports"
    seen = {}

    def answer(args):
        if args[3] == "add":
            seen["state"] = runtime.get_runtime(server[0], initial=State.STOPPED)["state"]
            seen["pid"] = runtime.get_runtime(server[0], initial=State.STOPPED)["pid"]
        return {"add": 0, "delete": 0, "show": 1}[args[3]]

    firewall_calls.fail_with = answer
    row = _start(server)
    assert row["state"] == "running"
    add = _adds(firewall_calls)[0]
    assert f"program={Path(sys.executable).resolve()}" in add and add[-1] == "localport=7777,27015"
    assert seen == {"state": "starting", "pid": None}, "the rule exists before the game is launched"
    assert runtime.get_runtime(server[0], initial=State.STOPPED)["notice"] is None


def test_a_firewall_failure_still_starts_the_game_and_leaves_a_notice(server, firewall_calls):
    # Scenario "Rule cannot be created"
    firewall_calls.codes["add"] = 1
    row = _start(server)
    assert row["state"] == "running" and row["pid"]
    notice = runtime.get_runtime(server[0], initial=State.STOPPED)["notice"]
    assert notice == messages.message("firewall.failed", ports="UDP 7777, 27015")
    assert "firewall" in Path(row["run_log"]).read_text(encoding="utf-8").lower()


def test_a_later_successful_start_clears_the_notice(server, firewall_calls):
    # Scenario "Later start succeeds"
    firewall_calls.codes["add"] = 1
    _start(server)
    game_runs.stop(server[0])
    firewall_calls.codes["add"] = 0
    _wait_stopped(server[0])
    _start(server)
    assert runtime.get_runtime(server[0], initial=State.STOPPED)["notice"] is None


def test_management_off_touches_nothing_and_clears_the_notice(server, firewall_calls):
    # Scenario "Turned off"
    runtime.update_fields(server[0], notice=messages.message("firewall.failed", ports="UDP 7777"))
    _start(server, enabled=False)
    assert firewall_calls.commands == []
    assert runtime.get_runtime(server[0], initial=State.STOPPED)["notice"] is None


def test_a_game_without_ports_gets_no_rule(server, firewall_calls):
    # Scenario "Game that declares no ports" (Windrose: invite code)
    _start(server, connection=Connection(invite_code="ABC123", known=True))
    assert _adds(firewall_calls) == []
    assert runtime.get_runtime(server[0], initial=State.STOPPED)["notice"] is None


def test_enshrouded_no_longer_opens_the_firewall_itself(tmp_path, monkeypatch, firewall_calls):
    from drivers import enshrouded

    ran = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: ran.append(a))
    enshrouded.DRIVER.pre_start(str(tmp_path))
    assert ran == [] and firewall_calls.commands == []


def _wait_stopped(sid):
    from tests.helpers import wait_until
    wait_until(lambda: runtime.get_runtime(sid, initial=State.STOPPED)["state"] in ("stopped", "crashed"), timeout=20, message="stopped")
