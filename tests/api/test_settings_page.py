"""The settings page grouped by what each setting affects (spec panel-ui "Settings grouped by what
they affect", "The data folder is not changed by accident"; design D9)."""

from __future__ import annotations

from collections import namedtuple
from pathlib import Path

import psutil
import pytest
import yaml
from markupsafe import escape

from core import i18n
from routers import settings as settings_router

Usage = namedtuple("Usage", "total used free percent")
GB = 1024 ** 3


def _shown(text: str) -> str:
    return str(escape(text))


def _saved(client) -> dict:
    return yaml.safe_load(client.app.state.config_path.read_text(encoding="utf-8"))


@pytest.fixture
def disks(monkeypatch):
    """Fixed figures for every drive: 500 GB, 120 GB free."""
    seen = []

    def usage(path):
        seen.append(path)
        return Usage(500 * GB, 380 * GB, 120 * GB, 76.0)
    monkeypatch.setattr(psutil, "disk_usage", usage)
    return seen


def test_sections_in_order(logged_in_client, disks):
    page = logged_in_client.get("/settings").text
    positions = [page.index(f'<section id="{name}"') for name in
                 ("security", "network", "steamcmd", "paths", "session", "system")]
    assert positions == sorted(positions)


@pytest.mark.parametrize("setting", ["servers_base", "backups", "data", "session_expire_hours", "secret_key"])
def test_settings_that_need_a_restart_say_so(logged_in_client, disks, setting):
    # Scenario: Restart hint
    page = logged_in_client.get("/settings").text
    start = page.index(f'data-setting="{setting}"')
    block = page[start:page.index("</div><!-- /setting -->", start)]
    assert _shown(i18n.t("en", "ui.after_restart")) in block


def test_disk_space_of_the_games_and_data_drives(logged_in_client, disks):
    # Scenario: Disk space
    cfg = logged_in_client.app.state.config
    page = logged_in_client.get("/settings").text
    block = page[page.index('<section id="system"'):]
    assert i18n.fmt_size("en", 120 * GB) in block and i18n.fmt_size("en", 500 * GB) in block
    asked = {str(Path(p)) for p in disks}
    assert asked >= {str(settings_router.nearest_existing(cfg["paths"]["servers_base"])),
                     str(settings_router.nearest_existing(cfg["paths"]["data"]))}


def test_disk_space_in_the_readers_units(logged_in_client, disks):
    logged_in_client.cookies.set("lang", "es")
    page = logged_in_client.get("/settings").text
    assert i18n.fmt_size("es", 120 * GB) in page[page.index('<section id="system"'):]


def test_a_folder_that_does_not_exist_yet_uses_the_drive_it_will_be_on(tmp_path):
    assert settings_router.nearest_existing(str(tmp_path / "not" / "yet")) == tmp_path


def test_unreadable_disk_figures_do_not_break_the_page(logged_in_client, monkeypatch):
    def broken(path):
        raise OSError("device not ready")
    monkeypatch.setattr(psutil, "disk_usage", broken)
    assert logged_in_client.get("/settings").status_code == 200


def test_changing_the_data_folder_without_confirmation_is_refused(logged_in_client, disks, tmp_path):
    # Scenario: Data folder changed without confirmation
    before = logged_in_client.app.state.config["paths"]["data"]
    response = logged_in_client.post("/settings", data={"session_expire_hours": "5", "data": str(tmp_path / "new")})
    assert response.status_code == 422
    assert _shown(i18n.t("en", "settings.data_confirm.required")) in response.text
    assert logged_in_client.app.state.config["paths"]["data"] == before
    assert _saved(logged_in_client)["paths"]["data"] == before
    assert _saved(logged_in_client)["app"]["session_expire_hours"] != 5          # nothing saved


def test_changing_the_data_folder_with_confirmation(logged_in_client, disks, tmp_path):
    # Scenario: Data folder changed with confirmation
    new = str(tmp_path / "new")
    response = logged_in_client.post("/settings", data={"data": new, "confirm_data_move": "on"})
    assert response.status_code == 200
    assert _saved(logged_in_client)["paths"]["data"] == new
    assert _shown(i18n.t("en", "settings.data_confirm.saved")) in response.text


def test_the_same_data_folder_needs_no_confirmation(logged_in_client, disks):
    same = logged_in_client.app.state.config["paths"]["data"]
    response = logged_in_client.post("/settings", data={"data": same, "session_expire_hours": "6"})
    assert response.status_code == 200 and _saved(logged_in_client)["app"]["session_expire_hours"] == 6
