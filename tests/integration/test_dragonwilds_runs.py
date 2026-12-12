"""Starting a RuneScape: Dragonwilds server through the panel's start path (spec dragonwilds-server).

The "server program" is a two-byte file Windows refuses to run, so no game process is ever started:
the tests stop at what happens before the launch (the Owner ID check, the firewall rule).
"""

from __future__ import annotations

from pathlib import Path

import pytest

import database
from core import game_runs, messages, runtime
from core.runtime import State
from drivers.dragonwilds import DRIVER as DRAGONWILDS

pytestmark = pytest.mark.integration


@pytest.fixture
def server(db, tmp_path):
    install = tmp_path / "dragonwilds"
    exe = install / DRAGONWILDS.server_executable
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    sid = database.create_instance_sync("Dragonwilds", "dragonwilds", str(install))
    runtime.get_runtime(sid, initial=State.STOPPED)
    yield sid, install, tmp_path / "data"
    game_runs.reset()


def test_a_start_without_an_owner_id_does_not_launch_and_says_why(server, firewall_calls):
    # spec "No Owner ID"
    sid, install, data = server
    row = game_runs.start(sid, DRAGONWILDS, str(install), {"ServerName": "Mine"}, data, firewall_enabled=True)
    assert row["state"] == "crashed" and row["pid"] is None
    assert row["last_reason"]["key"] == "game.dragonwilds.owner_missing"
    assert "Player ID" in messages.render(row["last_reason"])
    assert firewall_calls.commands == [], "nothing is prepared for a start that is refused"


def test_both_ports_are_opened_for_the_server_program(server, firewall_calls):
    # spec "Connecting to a Dragonwilds server": the game port and the world settings port
    sid, install, data = server
    game_runs.start(sid, DRAGONWILDS, str(install), {"OwnerId": "abc", "Port": 17777}, data, firewall_enabled=True)
    adds = [args for args in firewall_calls.commands if args[3] == "add"]
    assert adds, "a rule is added before the launch"
    program = (install / DRAGONWILDS.server_executable).resolve()
    assert all(f"program={program}" in args for args in adds)
    assert set(adds[0][-1].removeprefix("localport=").split(",")) == {"17777", "8888"}
    assert "protocol=UDP" in adds[0]
