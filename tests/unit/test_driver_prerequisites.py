"""What each game needs from Windows (design D7): drivers name game prerequisites of the manifest,
which the System page and the installer summary show as "needed by"."""

from __future__ import annotations

import pytest

from core import driver_loader, prerequisites


@pytest.fixture(autouse=True)
def drivers():
    driver_loader.load_drivers()


def test_every_declared_prerequisite_exists_in_the_manifest():
    known = {entry["id"] for entry in prerequisites.load_manifest()["game_prerequisites"]}
    for driver in driver_loader.list_drivers():
        assert isinstance(driver.prerequisites, tuple), driver.driver_name
        assert set(driver.prerequisites) <= known, (driver.driver_name, set(driver.prerequisites) - known)


def test_windrose_declares_what_it_was_seen_to_need():
    # docs/games.md "Windrose closes on startup with rc=3221225781"
    assert set(driver_loader.get_driver("windrose").prerequisites) == {
        "vc_runtime", "directx", "app_compat", "media_foundation", "dsound"}


def test_the_generic_driver_declares_nothing():
    assert driver_loader.get_driver("generic").prerequisites == ()


def test_the_other_games_need_the_visual_cpp_runtime():
    for name in ("enshrouded", "conan_exiles_enhanced"):
        assert driver_loader.get_driver(name).prerequisites == ("vc_runtime",)


def test_dragonwilds_declares_what_its_server_program_imports():
    # MSVCP140/VCRUNTIME140, OPENGL32 (App Compatibility on Server Core), Media Foundation (delay
    # loaded) and DSOUND; no d3dx9_43 or xinput1_3 (change dragonwilds-driver, design D7)
    assert set(driver_loader.get_driver("dragonwilds").prerequisites) == {
        "vc_runtime", "app_compat", "media_foundation", "dsound"}
