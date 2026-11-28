"""Drivers declare their server executable (design D12), and it is the one they start."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.driver_loader import get_driver, load_drivers

STEAM_DRIVERS = ["enshrouded", "windrose", "conan_exiles_enhanced"]


@pytest.fixture(scope="module", autouse=True)
def drivers():
    load_drivers()


@pytest.mark.parametrize("name", STEAM_DRIVERS)
def test_steam_drivers_declare_a_relative_server_executable(name):
    driver = get_driver(name)
    assert driver.steam_app_id, "a Steam driver has an app id"
    exe = driver.server_executable
    assert exe and exe.lower().endswith(".exe")
    assert not Path(exe).is_absolute() and ".." not in Path(exe).parts


@pytest.mark.parametrize("name", STEAM_DRIVERS)
def test_the_declared_executable_is_the_one_the_driver_starts(name, tmp_path):
    # Verification (install succeeded) and start (what runs) must agree on the file.
    driver = get_driver(name)
    exe = tmp_path / driver.server_executable
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ")
    command = driver.get_start_command(str(tmp_path), {})
    assert Path(command[0]).resolve() == exe.resolve()


def test_the_generic_driver_has_no_steam_app_or_executable():
    driver = get_driver("generic")
    assert driver.steam_app_id is None
    assert driver.server_executable is None
