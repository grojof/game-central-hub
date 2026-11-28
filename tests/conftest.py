"""Test fixtures shared by every layer.

Isolation rules (see openspec/config.yaml): every test gets its own temporary configuration,
database and folders; the repository's config.yaml is never read or written; no network.
"""

from __future__ import annotations

import asyncio
import hashlib
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_CONFIG = REPO_ROOT / "config.yaml"

_repo_config_hash: str | None = None


def _hash(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def pytest_sessionstart(session: pytest.Session) -> None:
    global _repo_config_hash
    _repo_config_hash = _hash(REPO_CONFIG)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Fail the run if any test modified the repository's config.yaml."""
    if _hash(REPO_CONFIG) != _repo_config_hash:
        session.config.get_terminal_writer().line(
            "ERROR: the repository config.yaml was modified during the test run; "
            "tests must use the config_file fixture.",
            red=True,
        )
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never inherit a GAMEHUB_CONFIG from the developer's environment."""
    monkeypatch.delenv("GAMEHUB_CONFIG", raising=False)


@pytest.fixture
def config_data(tmp_path: Path) -> dict:
    """A complete configuration whose paths all live under the test's temporary folder."""
    return {
        "app": {
            "host": "127.0.0.1",
            "port": 9099,
            "secret_key": "test-secret-key",
            "session_expire_hours": 1,
            "default_admin_username": "admin",
            "default_admin_password": "test-admin-password",
        },
        "paths": {
            "steamcmd": str(tmp_path / "steamcmd"),
            "steamcmd_auto_detect": False,
            "servers_base": str(tmp_path / "gameservers"),
            "backups": str(tmp_path / "gameservers" / "backups"),
            "data": str(tmp_path / "data"),
        },
        "steamcmd": {"common_paths": []},
    }


@pytest.fixture
def config_file(isolated_env: None, config_data: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Write ``config_data`` to a temporary config.yaml and point GAMEHUB_CONFIG at it."""
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config_data, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("GAMEHUB_CONFIG", str(path))
    return path


@pytest.fixture
def db(config_data: dict, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Initialise the SQLite schema in the temporary data folder and return the database path."""
    import database

    monkeypatch.setattr(database, "_db_path", database._db_path)  # restored after the test
    path = Path(config_data["paths"]["data"]) / "hub.db"
    asyncio.run(database.init_db(str(path)))
    return path


@pytest.fixture(autouse=True)
def reset_runtime():
    """Leave no game/installer processes or in-memory install state behind after a test."""
    yield
    pm_module = sys.modules.get("core.process_manager")
    if pm_module is not None:
        pm = pm_module.process_manager
        for state in list(pm._processes.values()):
            pm._kill_tree(state.process)
        pm._processes.clear()
        pm._virtual_logs.clear()
        pm._virtual_subscribers.clear()
    servers_module = sys.modules.get("routers.servers")
    if servers_module is not None:
        servers_module._install_state.clear()
