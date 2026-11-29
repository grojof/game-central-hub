"""The driver template of the game-hub-driver skill follows the same contract as the real drivers, so
a driver copied from it passes the suite (change game-firewall-and-repair, D10)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from core import prerequisites
from core.messages import MessageError, MissingPathError
from drivers.base import Connection, GameDriver

TEMPLATE = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "game-hub-driver" / "assets" / "driver_template.py"


@pytest.fixture(scope="module")
def driver() -> GameDriver:
    spec = importlib.util.spec_from_file_location("driver_template", TEMPLATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.DRIVER


def test_it_declares_a_relative_server_executable_it_also_starts(driver, tmp_path):
    exe = driver.server_executable
    assert exe and exe.lower().endswith(".exe") and not Path(exe).is_absolute() and ".." not in Path(exe).parts
    (tmp_path / exe).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / exe).write_bytes(b"MZ")
    assert Path(driver.get_start_command(str(tmp_path), {})[0]).resolve() == (tmp_path / exe).resolve()


def test_a_missing_executable_is_a_catalog_message(driver, tmp_path):
    with pytest.raises(MissingPathError):
        driver.get_start_command(str(tmp_path), {})


def test_it_needs_steamcmd_and_names_known_prerequisites(driver):
    assert driver.requires == ["steamcmd"]
    known = {entry["id"] for entry in prerequisites.load_manifest()["game_prerequisites"]}
    assert driver.prerequisites and set(driver.prerequisites) <= known


def test_it_declares_its_ports_for_how_to_connect_and_the_firewall(driver, tmp_path):
    connection = driver.get_connection(str(tmp_path), {})
    assert isinstance(connection, Connection) and connection.known and connection.ports


def test_an_unreadable_config_file_is_refused_with_a_catalog_message(driver, tmp_path):
    path = driver._config_path(str(tmp_path))
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(MessageError):
        driver.write_config_file(str(tmp_path), {"ServerName": "x"})
