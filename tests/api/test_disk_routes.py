"""Low disk space on the dashboard and the System page, and the room SteamCMD jobs need (spec
disk-space; change game-updates-and-disk D6, task 4.2)."""

from __future__ import annotations

from pathlib import Path

import pytest
from markupsafe import escape

import database
from core import disk, i18n, jobs, messages

GB = 1024 ** 3


@pytest.fixture
def space(monkeypatch):
    """Every drive reports the same sizes, set by the test (total, free)."""
    sizes = {"total": 500 * GB, "free": 300 * GB}
    monkeypatch.setattr(disk, "USAGE", lambda path: disk.Usage(total=sizes["total"], free=sizes["free"]))
    return sizes


def _shown(lang, key, **params) -> str:
    return str(escape(i18n.t(lang, key, **params)))


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("page", ["/", "/system"])
def test_a_low_drive_is_announced_once_with_its_uses_and_free_space(logged_in_client, space, lang, page):
    # Scenario: Backups drive almost full
    space["free"] = 8 * GB
    logged_in_client.cookies.set("lang", lang)
    html = logged_in_client.get(page).text
    assert html.count('data-disk-low="') == 1, "the test config keeps every folder on one drive"
    assert i18n.fmt_size(lang, 8 * GB) in html
    for use in ("games", "backups", "data"):
        assert _shown(lang, f"disk.use.{use}") in html


@pytest.mark.parametrize("page", ["/", "/system"])
def test_no_warning_with_enough_space(logged_in_client, space, page):
    # Scenario: Enough space
    assert "data-disk-low" not in logged_in_client.get(page).text


@pytest.mark.parametrize("lang", ["en", "es"])
def test_install_is_refused_below_2_gb_free_and_starts_no_job(logged_in_client, space, tmp_path, monkeypatch, lang):
    # Scenario: Games drive full
    from routers import servers as servers_router
    space["free"] = 1 * GB
    folder = tmp_path / "Ensh"
    folder.mkdir()
    sid = database.create_instance_sync("Ensh", "enshrouded", str(folder))
    exe = tmp_path / "steamcmd" / "steamcmd.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(servers_router, "detect_steamcmd", lambda cfg, include_version=False: {"detected": True, "path": str(exe)})
    logged_in_client.cookies.set("lang", lang)
    response = logged_in_client.post(f"/servers/{sid}/install", data={"kind": "install"}, headers={"HX-Request": "true"})
    assert response.status_code == 409
    expected = messages.render(messages.message("steamcmd.no_space", path=str(folder), free_bytes=1 * GB,
                                                needed_bytes=2 * GB), lang)
    assert str(escape(expected)) in response.text
    assert i18n.fmt_size(lang, 1 * GB) in response.text and i18n.fmt_size(lang, 2 * GB) in response.text
    assert jobs.active_job(sid) is None and jobs.last_job(sid) is None


def test_byte_parameters_are_shown_as_sizes_in_the_readers_language():
    text = messages.render(messages.message("steamcmd.no_space", path="D:/games", free_bytes=1536 * 1024 ** 2,
                                            needed_bytes=2 * GB), "es")
    assert i18n.fmt_size("es", 1536 * 1024 ** 2) in text and "1610612736" not in text
