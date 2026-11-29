"""The step guide of a new server: install, configure, open ports, start (spec panel-ui "Step guide
for a new server", design D6). A pure function of the server's real state."""

from __future__ import annotations

from types import SimpleNamespace

from core import guide
from drivers.base import Connection, Port

STEAM = SimpleNamespace(steam_app_id=1, read_config_file=lambda path: {})
NO_STEAM = SimpleNamespace(steam_app_id=None, read_config_file=lambda path: {})
PORTS = Connection(ports=(Port("UDP", 17061, "query"),), known=True)
INVITE = Connection(invite_code="AB", known=True)


def _steps(driver=STEAM, state="not_installed", config="{}", ports_confirmed=None, started=None, connection=PORTS):
    inst = {"id": 3, "install_path": "C:/x", "config_json": config, "ports_confirmed_at": ports_confirmed}
    row = {"state": state, "started_at": started}
    return guide.steps(driver, inst, row, connection)


def _summary(steps):
    return [(s["key"], s["status"]) for s in steps] if steps is not None else None


def test_a_new_steam_server_starts_with_install():
    # Scenario: New Steam server
    assert _summary(_steps()) == [("install", "next"), ("configure", "pending"), ("ports", "pending"),
                                  ("start", "pending")]


def test_an_installed_server_moves_on_to_configure():
    # Scenario: Installed server
    assert _summary(_steps(state="stopped")) == [("install", "done"), ("configure", "next"), ("ports", "pending"),
                                                 ("start", "pending")]


def test_a_saved_configuration_or_the_games_file_counts_as_configured():
    assert _summary(_steps(state="stopped", config='{"ServerName": "x"}'))[1] == ("configure", "done")
    with_file = SimpleNamespace(steam_app_id=1, read_config_file=lambda path: {"name": "from the game"})
    assert _summary(_steps(driver=with_file, state="stopped"))[1] == ("configure", "done")


def test_ports_are_done_when_the_operator_confirms_them():
    # Scenario: Ports confirmed by the operator
    steps = _steps(state="stopped", config='{"a": 1}', ports_confirmed="2026-11-29T10:00:00+01:00")
    assert _summary(steps) == [("install", "done"), ("configure", "done"), ("ports", "done"), ("start", "next")]


def test_the_guide_disappears_once_the_server_has_run():
    # Scenario: Server that has run
    assert _steps(state="stopped", started="2026-11-29T10:00:00+01:00") is None


def test_steps_that_do_not_apply_are_left_out():
    assert [s["key"] for s in _steps(driver=NO_STEAM, state="stopped")] == ["configure", "ports", "start"]
    assert [s["key"] for s in _steps(state="stopped", connection=INVITE)] == ["install", "configure", "start"]
    assert [s["key"] for s in _steps(state="stopped", connection=Connection())] == ["install", "configure", "start"]


def test_installing_keeps_install_as_the_current_step():
    assert _summary(_steps(state="installing"))[0] == ("install", "next")
