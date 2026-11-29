"""Every component reads and writes the injected configuration (spec panel-config)."""

from __future__ import annotations

import logging

import pytest
import yaml

from tests.conftest import REPO_CONFIG, _hash
from tests.helpers import ADMIN_PASSWORD, secure_admin


def _read(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_the_app_runs_entirely_on_the_injected_configuration(app_client, config_file, config_data, tmp_path):
    # Scenario: Environment variable set (and the /login check of task 2.4)
    response = app_client.get("/login")
    assert response.status_code == 200
    assert app_client.app.state.config_path == config_file
    assert (tmp_path / "data" / "hub.db").is_file()


def test_startup_log_names_the_configuration_file(config_file, guard_real_paths, caplog):
    # Scenario: The log names the file in use
    from fastapi.testclient import TestClient

    import main

    with caplog.at_level(logging.INFO), TestClient(main.app):
        pass
    assert any(str(config_file) in record.getMessage() for record in caplog.records)


def test_saving_settings_writes_the_injected_file_only(logged_in_client, config_file):
    # Scenario: Saving settings with an injected configuration
    repo_before = _hash(REPO_CONFIG)
    response = logged_in_client.post("/settings", data={"session_expire_hours": "5"})
    assert response.status_code == 200
    assert _read(config_file)["app"]["session_expire_hours"] == 5
    assert _hash(REPO_CONFIG) == repo_before


def test_saving_settings_keeps_keys_the_panel_does_not_know(config_data, config_file, guard_real_paths):
    # Scenario: Foreign keys preserved
    from fastapi.testclient import TestClient

    import main

    config_data["custom_section"] = {"owner_note": "keep me"}
    config_file.write_text(yaml.safe_dump(config_data, sort_keys=False), encoding="utf-8")
    with TestClient(main.app) as client:
        secure_admin()
        client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD},
                    follow_redirects=False)
        client.post("/settings", data={"session_expire_hours": "3"})
    assert _read(config_file)["custom_section"] == {"owner_note": "keep me"}


def test_failed_settings_save_reports_the_error_and_changes_nothing(logged_in_client, config_file, monkeypatch):
    # Scenario: Write failure
    from core import config as cfgmod

    before = config_file.read_bytes()

    def broken_replace(src, dst):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(cfgmod.os, "replace", broken_replace)
    response = logged_in_client.post("/settings", data={"session_expire_hours": "7"})
    assert config_file.read_bytes() == before
    assert "No space left on device" in response.text
    from core import i18n

    assert i18n.t("en", "settings.saved") not in response.text  # no false success message
    assert i18n.t("en", "settings.not_saved") in response.text
    assert logged_in_client.app.state.config["app"]["session_expire_hours"] == 1  # memory unchanged


def test_installing_steamcmd_persists_its_path_in_the_injected_file(logged_in_client, config_file, tmp_path, monkeypatch):
    # Scenario: Installing SteamCMD with an injected configuration
    import routers.dashboard as dashboard

    new_dir = str(tmp_path / "steamcmd-installed")

    def fake_install(config, install_dir=None):
        config.setdefault("paths", {})["steamcmd"] = new_dir
        return {"ok": True, "message": "ok", "path": new_dir + "\\steamcmd.exe", "logs": []}

    monkeypatch.setattr(dashboard, "install_steamcmd", fake_install)
    repo_before = _hash(REPO_CONFIG)
    response = logged_in_client.post("/api/steamcmd/install", json={"install_path": new_dir})
    assert response.status_code == 200
    assert _read(config_file)["paths"]["steamcmd"] == new_dir
    assert _hash(REPO_CONFIG) == repo_before


@pytest.mark.parametrize("content", [None, "app: [broken\n", "- not\n- a mapping\n"])
def test_the_app_refuses_to_start_with_a_missing_or_invalid_configuration(tmp_path, monkeypatch, guard_real_paths, content):
    # Scenarios: File does not exist / Invalid YAML / Content is not a mapping
    from fastapi.testclient import TestClient

    import main
    from core.config import ConfigError

    path = tmp_path / "config.yaml"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    monkeypatch.setenv("GAMEHUB_CONFIG", str(path))
    with pytest.raises(ConfigError) as exc:
        with TestClient(main.app):
            pass
    assert str(path) in str(exc.value)
