"""Drivers declare their server executable (design D12), and it is the one they start."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.driver_loader import get_driver, load_drivers

STEAM_DRIVERS = ["enshrouded", "windrose", "conan_exiles_enhanced", "dragonwilds", "bellwright"]
# What a driver needs in its saved configuration before it can build a start command.
START_CONFIG = {"dragonwilds": {"OwnerId": "0123456789abcdef0123456789abcdef"}}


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
    command = driver.get_start_command(str(tmp_path), START_CONFIG.get(name, {}))
    assert Path(command[0]).resolve() == exe.resolve()


def test_the_generic_driver_has_no_steam_app_or_executable():
    driver = get_driver("generic")
    assert driver.steam_app_id is None
    assert driver.server_executable is None


def test_dragonwilds_is_the_steam_tool_and_its_real_server_program():
    # Recorded app_info_print 4019830 and the installed files (change dragonwilds-driver, design)
    driver = get_driver("dragonwilds")
    assert driver.steam_app_id == 4019830
    assert driver.server_executable == "RSDragonwilds/Binaries/Win64/RSDragonwildsServer-Win64-Shipping.exe"
    assert driver.requires == ["steamcmd"]


def test_dragonwilds_console_follows_the_game_log(tmp_path):
    # spec dragonwilds-server "Console shows the game's log"
    path = get_driver("dragonwilds").get_log_path(str(tmp_path))
    assert Path(path) == tmp_path / "RSDragonwilds" / "Saved" / "Logs" / "RSDragonwilds.log"


def test_dragonwilds_gets_the_standard_waiting_time_on_stop():
    # spec dragonwilds-server "Waiting time": it closed in under a second on the real server
    assert get_driver("dragonwilds").stop_grace_s == 60
