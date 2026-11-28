"""SteamCMD detection and install messages in the reader's language; SteamCMD's own output lines
unchanged (spec panel-i18n "Every panel text comes from the language catalogs", "Game and SteamCMD
output is shown as produced")."""

from __future__ import annotations

import pytest

from core import i18n, messages
from routers import dashboard


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_detection_message_is_in_the_reader_language(logged_in_client, lang):
    logged_in_client.cookies.set("lang", lang)
    body = logged_in_client.get("/api/steamcmd/status").json()
    assert body["detected"] is False
    assert body["message"] == i18n.t(lang, "steamcmd.not_detected")


def test_install_messages_are_translated_and_steamcmd_lines_kept(logged_in_client, monkeypatch, tmp_path):
    def fake_install(config, install_dir=None):
        return {"ok": False, "message": messages.message("steamcmd.install_failed"),
                "error": "timed out",
                "logs": [messages.message("steamcmd.target", path=str(tmp_path)), "Steam Console Client (c) Valve"]}

    monkeypatch.setattr(dashboard, "install_steamcmd", fake_install)
    logged_in_client.cookies.set("lang", "es")
    response = logged_in_client.post("/api/steamcmd/install", json={"install_path": str(tmp_path)})
    assert response.status_code == 400
    body = response.json()
    assert body["message"] == i18n.t("es", "steamcmd.install_failed")
    assert body["logs"] == [i18n.t("es", "steamcmd.target", path=str(tmp_path)), "Steam Console Client (c) Valve"]
