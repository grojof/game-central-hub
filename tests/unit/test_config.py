"""core.config: where the configuration lives and how it is read and written (spec panel-config)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from core import config as cfgmod


# --- Requirement: Single configuration location -------------------------------------------

def test_without_environment_variable_the_app_folder_config_is_used(isolated_env):
    # Scenario: No environment variable
    path = cfgmod.resolve_config_path()
    assert path == cfgmod.APP_DIR / "config.yaml"
    assert path.is_absolute()


def test_environment_variable_selects_another_file(tmp_path, monkeypatch):
    # Scenario: Environment variable set
    target = tmp_path / "elsewhere.yaml"
    monkeypatch.setenv("GAMEHUB_CONFIG", str(target))
    assert cfgmod.resolve_config_path() == target


def test_relative_environment_variable_is_resolved_to_an_absolute_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GAMEHUB_CONFIG", "conf/my.yaml")
    path = cfgmod.resolve_config_path()
    assert path.is_absolute()
    assert path == Path.cwd() / "conf" / "my.yaml"


def test_empty_environment_variable_means_not_set(monkeypatch):
    monkeypatch.setenv("GAMEHUB_CONFIG", "  ")
    assert cfgmod.resolve_config_path() == cfgmod.APP_DIR / "config.yaml"


def test_loading_a_valid_file_returns_its_values(config_file, config_data):
    assert cfgmod.load_config(config_file) == config_data


# --- Requirement: Startup with a missing or invalid configuration -------------------------

def test_missing_file_raises_a_clear_error(tmp_path):
    # Scenario: File does not exist
    missing = tmp_path / "nope" / "config.yaml"
    with pytest.raises(cfgmod.ConfigError) as exc:
        cfgmod.load_config(missing)
    message = str(exc.value)
    assert str(missing) in message
    assert "GAMEHUB_CONFIG" in message  # what to do


def test_invalid_yaml_reports_path_and_line(tmp_path):
    # Scenario: Invalid YAML
    path = tmp_path / "config.yaml"
    path.write_text("app:\n  port: 9090\n  host: [unclosed\npaths: {}\n", encoding="utf-8")
    with pytest.raises(cfgmod.ConfigError) as exc:
        cfgmod.load_config(path)
    message = str(exc.value)
    assert str(path) in message
    assert "line" in message.lower()


@pytest.mark.parametrize("content", ["", "# only a comment\n", "- a\n- b\n", "just a string\n"])
def test_content_that_is_not_a_mapping_is_rejected(tmp_path, content):
    # Scenario: Content is not a mapping
    path = tmp_path / "config.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(cfgmod.ConfigError) as exc:
        cfgmod.load_config(path)
    assert str(path) in str(exc.value)
    assert "format" in str(exc.value).lower()


# --- Requirement: Safe configuration writes -----------------------------------------------

def test_save_writes_the_new_content(config_file, config_data):
    config_data["app"]["port"] = 9191
    cfgmod.save_config(config_data, config_file)
    assert yaml.safe_load(config_file.read_text(encoding="utf-8"))["app"]["port"] == 9191


def test_failed_write_keeps_the_previous_content_and_reports_it(config_file, config_data, monkeypatch):
    # Scenario: Write failure
    before = config_file.read_bytes()

    def broken_replace(src, dst):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(cfgmod.os, "replace", broken_replace)
    config_data["app"]["port"] = 1
    with pytest.raises(cfgmod.ConfigError) as exc:
        cfgmod.save_config(config_data, config_file)
    assert config_file.read_bytes() == before
    assert str(config_file) in str(exc.value)


@pytest.mark.parametrize("fail", [False, True])
def test_no_temporary_files_are_left_behind(config_file, config_data, monkeypatch, fail):
    # Scenario: No leftover temporary files
    if fail:
        monkeypatch.setattr(cfgmod.os, "replace", lambda s, d: (_ for _ in ()).throw(OSError("boom")))
    try:
        cfgmod.save_config(config_data, config_file)
    except cfgmod.ConfigError:
        assert fail
    assert sorted(p.name for p in config_file.parent.iterdir() if p.is_file()) == ["config.yaml"]


# --- Requirement: Unmanaged keys are preserved --------------------------------------------

def test_round_trip_keeps_unknown_keys_and_non_ascii(config_file, config_data):
    # Supports scenario "Foreign keys preserved" (the API test checks it through the settings page).
    config_data["custom_section"] = {"note": "Configuración propia", "items": [1, 2]}
    cfgmod.save_config(config_data, config_file)
    assert cfgmod.load_config(config_file) == config_data


def test_save_does_not_reorder_keys(config_file, config_data):
    cfgmod.save_config(config_data, config_file)
    assert list(yaml.safe_load(config_file.read_text(encoding="utf-8")).keys()) == list(config_data.keys())
