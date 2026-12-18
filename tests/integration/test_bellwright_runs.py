"""Starting a Bellwright server through the panel's start path (spec bellwright-server).

The "server program" is a two-byte file Windows refuses to run, so no game process is ever started:
the test stops at what happens before the launch (the firewall rule).
"""

from __future__ import annotations

import pytest

import database
from core import game_runs, runtime
from core.runtime import State
from drivers.bellwright import DRIVER as BELLWRIGHT

pytestmark = pytest.mark.integration


@pytest.fixture
def server(db, tmp_path):
    install = tmp_path / "bellwright"
    exe = install / BELLWRIGHT.server_executable
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    sid = database.create_instance_sync("Bellwright", "bellwright", str(install))
    runtime.get_runtime(sid, initial=State.STOPPED)
    yield sid, install, tmp_path / "data"
    game_runs.reset()


def test_the_game_and_ping_ports_are_opened_for_the_server_program(server, firewall_calls):
    # spec "Connecting to a Bellwright server"
    sid, install, data = server
    row = game_runs.start(sid, BELLWRIGHT, str(install), {"Port": 17850}, data, firewall_enabled=True)
    adds = [args for args in firewall_calls.commands if args[3] == "add"]
    assert adds, "a rule is added before the launch"
    program = (install / BELLWRIGHT.server_executable).resolve()
    assert all(f"program={program}" in args for args in adds)
    assert set(adds[0][-1].removeprefix("localport=").split(",")) == {"17850", "27265"}
    assert "protocol=UDP" in adds[0] and len(adds) == 1, "UDP only: the admin port is never opened"
    assert row["state"] == "crashed" and row["run_env"] is None, "a failed launch keeps no secrets"
