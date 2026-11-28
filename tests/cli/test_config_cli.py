"""The launcher (run.py) and the admin CLI (manage.py) honour the injected configuration."""

from __future__ import annotations

import base64
import os
import subprocess
import sys

import pytest
import yaml

from tests.conftest import REPO_CONFIG, _hash


def test_launcher_takes_host_and_port_from_the_injected_file(config_file, config_data):
    # Scenario: The launcher honours the injected configuration
    import run

    config_data["app"]["port"] = 9555
    config_file.write_text(yaml.safe_dump(config_data, sort_keys=False), encoding="utf-8")
    args = run.parse_args([])
    assert (args.host, args.port) == ("127.0.0.1", 9555)


def test_launcher_arguments_still_override_the_file(config_file):
    import run

    assert run.parse_args(["--port", "9777"]).port == 9777


@pytest.mark.parametrize("content", [None, "app: [broken\n"])
def test_launcher_exits_with_a_clear_message_on_a_bad_configuration(app_copy, tmp_path, content):
    # Scenario: File does not exist / Invalid YAML — through the real entry point, as the service
    # runs it. It runs a copy of the app without config.yaml, so it can never start the real panel.
    path = tmp_path / "config.yaml"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    env = {**os.environ, "GAMEHUB_CONFIG": str(path)}
    result = subprocess.run([sys.executable, "run.py"], cwd=app_copy, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert str(path) in output
    assert "Traceback" not in output


def test_manage_secure_writes_the_new_secret_to_the_injected_file(config_file, db, monkeypatch, capsys):
    # Scenario: The CLI honours the injected configuration
    import manage

    repo_before = _hash(REPO_CONFIG)
    monkeypatch.setenv("GAMEHUB_NEW_PASSWORD_B64", base64.b64encode("a-new-password".encode()).decode())
    monkeypatch.setattr(sys, "argv", ["manage.py", "secure"])
    assert manage.main() == 0
    secret = yaml.safe_load(config_file.read_text(encoding="utf-8"))["app"]["secret_key"]
    assert secret != "test-secret-key" and len(secret) >= 32
    assert _hash(REPO_CONFIG) == repo_before


def test_manage_exits_with_a_clear_message_on_invalid_yaml(tmp_path, monkeypatch, capsys):
    # Scenario: Invalid YAML (manage.py)
    import manage

    path = tmp_path / "config.yaml"
    path.write_text("app: [broken\n", encoding="utf-8")
    monkeypatch.setenv("GAMEHUB_CONFIG", str(path))
    monkeypatch.setattr(sys, "argv", ["manage.py", "servers"])
    assert manage.main() != 0
    out = capsys.readouterr().out
    assert str(path) in out and "line" in out.lower()
