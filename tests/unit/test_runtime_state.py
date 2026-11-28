"""Stored server state and its transitions (spec server-lifecycle "Each server has a stored state",
design D10)."""

from __future__ import annotations

import threading

import pytest

import database
from core import messages, runtime
from core.runtime import InvalidTransition, State


@pytest.fixture
def server(db):
    return database.create_instance_sync("Ensh", "enshrouded", "C:/gamehub/gameservers/ensh")


class _Driver:
    def __init__(self, steam_app_id):
        self.steam_app_id = steam_app_id


def test_a_new_steam_server_is_not_installed(server):
    # Scenario: New server
    state = runtime.initial_state(_Driver(2278520), "C:/nowhere", installed=lambda: False)
    assert state is State.NOT_INSTALLED
    assert runtime.get_runtime(server, initial=state)["state"] == "not_installed"


def test_an_installed_steam_server_starts_as_stopped():
    assert runtime.initial_state(_Driver(2278520), "C:/g", installed=lambda: True) is State.STOPPED


def test_a_generic_server_has_no_install_and_starts_as_stopped():
    assert runtime.initial_state(_Driver(None), "C:/g", installed=lambda: False) is State.STOPPED


def test_the_stored_state_survives_reopening_the_database(server, tmp_path):
    runtime.get_runtime(server, initial=State.NOT_INSTALLED)
    runtime.transition(server, State.INSTALLING)
    database._engines.clear()  # a new engine, as after a panel restart
    assert runtime.get_runtime(server, initial=State.NOT_INSTALLED)["state"] == "installing"


ALLOWED = [
    (State.NOT_INSTALLED, State.INSTALLING),
    (State.INSTALLING, State.STOPPED),
    (State.INSTALLING, State.NOT_INSTALLED),
    (State.STOPPED, State.STARTING),
    (State.STOPPED, State.INSTALLING),
    (State.STOPPED, State.NOT_INSTALLED),
    (State.CRASHED, State.STARTING),
    (State.CRASHED, State.INSTALLING),
    (State.STARTING, State.RUNNING),
    (State.STARTING, State.CRASHED),
    (State.STARTING, State.STOPPING),
    (State.RUNNING, State.STOPPING),
    (State.RUNNING, State.CRASHED),
    (State.STOPPING, State.STOPPED),
]


@pytest.mark.parametrize("origin, target", ALLOWED, ids=lambda s: s.value)
def test_allowed_transitions(server, origin, target):
    runtime.get_runtime(server, initial=origin)
    assert runtime.transition(server, target)["state"] == target.value


@pytest.mark.parametrize("origin, target", [
    (State.NOT_INSTALLED, State.STARTING),
    (State.NOT_INSTALLED, State.RUNNING),
    (State.INSTALLING, State.STARTING),
    (State.RUNNING, State.STARTING),
    (State.RUNNING, State.INSTALLING),
    (State.STOPPING, State.RUNNING),
], ids=lambda s: s.value)
def test_forbidden_transitions_raise_and_change_nothing(server, origin, target):
    runtime.get_runtime(server, initial=origin)
    with pytest.raises(InvalidTransition) as excinfo:
        runtime.transition(server, target)
    assert excinfo.value.current is origin
    assert runtime.get_runtime(server, initial=origin)["state"] == origin.value


def test_every_pair_is_either_allowed_or_forbidden():
    allowed = set(ALLOWED)
    for origin in State:
        for target in State:
            assert ((origin, target) in allowed) == runtime.can_transition(origin, target), (origin, target)


def test_a_transition_stores_its_fields(server):
    runtime.get_runtime(server, initial=State.STARTING)
    reason = messages.message("exit.game_error")
    row = runtime.transition(server, State.CRASHED, last_exit_code=4294967295, last_reason=reason,
                             last_lines=["line 1", "Error: bind failed"], pid=None)
    assert row["last_exit_code"] == 4294967295
    assert row["last_reason"] == reason
    assert row["last_lines"] == ["line 1", "Error: bind failed"]
    assert row["updated_at"]


def test_unknown_fields_are_refused(server):
    runtime.get_runtime(server, initial=State.STOPPED)
    with pytest.raises(TypeError, match="no_such_column"):
        runtime.transition(server, State.STARTING, no_such_column=1)


def test_concurrent_transitions_from_the_same_state_let_exactly_one_win(server):
    # Two starts at the same time (scenario "Start an already running server"): one wins.
    runtime.get_runtime(server, initial=State.STOPPED)
    barrier = threading.Barrier(8)
    results: list[str] = []

    def attempt():
        barrier.wait()
        try:
            runtime.transition(server, State.STARTING)
            results.append("won")
        except InvalidTransition:
            results.append("refused")

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(results) == ["refused"] * 7 + ["won"]


def test_deleting_a_server_deletes_its_runtime_row(server):
    runtime.get_runtime(server, initial=State.STOPPED)
    database.delete_instance_sync(server)
    with database.get_engine().connect() as conn:
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM server_runtime").scalar() == 0
